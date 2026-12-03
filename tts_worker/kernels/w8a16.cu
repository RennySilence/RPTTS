// int8 weights x bf16 activations -> bf16, for the few-row matrix products of token-by-token decoding
// (Qwen3-TTS's talker and code predictor: one or two rows per step).
//
// y[m, n] = sum_k x[m, k] * q[n, k] * s[n, k / G]      q: int8 [N, K] row-major, s: fp32 [N, K / G], x: bf16 [M, K]
//
// PyTorch has no fast kernel for this on CUDA (measured on an RTX 4060 Ti, the talker's 28 layers of linears:
// bf16 11.0 ms; dequantize + linear 21.6 ms; torch._weight_int8pack_mm 30.2 ms). Decoding reads every weight once
// per step, so it is bound by memory bandwidth: int8 weights halve the bytes read. One warp per output row; each
// lane reads 16 weights (one 16-byte load) per step along K, the warp's loads are contiguous; up to MAXM rows of x
// share each weight load; partial sums in fp32, one scale per group of G weights (G a multiple of 16).
#include <torch/extension.h>
#include <ATen/cuda/CUDAContext.h>
#include <cuda_bf16.h>
#include <c10/cuda/CUDAGuard.h>

namespace {

constexpr int MAXM = 4;
constexpr int WARPS_PER_BLOCK = 8;

__global__ void w8a16_kernel(const __nv_bfloat16* __restrict__ x, const int8_t* __restrict__ q,
                             const float* __restrict__ s, __nv_bfloat16* __restrict__ y,
                             int M, int N, int K, int G) {
    const int n = blockIdx.x * WARPS_PER_BLOCK + (threadIdx.x >> 5);
    const int lane = threadIdx.x & 31;
    if (n >= N) return;
    const int8_t* qrow = q + (size_t)n * K;
    const float* srow = s + (size_t)n * (K / G);
    float acc[MAXM];
#pragma unroll
    for (int m = 0; m < MAXM; ++m) acc[m] = 0.f;

    for (int k = lane * 16; k < K; k += 32 * 16) {
        const uint4 packed = *reinterpret_cast<const uint4*>(qrow + k);
        const int8_t* w = reinterpret_cast<const int8_t*>(&packed);
        float wf[16];
#pragma unroll
        for (int i = 0; i < 16; ++i) wf[i] = static_cast<float>(w[i]);
        const float scale = srow[k / G];
#pragma unroll
        for (int m = 0; m < MAXM; ++m) {
            if (m < M) {
                const __nv_bfloat16* xr = x + (size_t)m * K + k;
                const uint4 xa = *reinterpret_cast<const uint4*>(xr);
                const uint4 xb = *reinterpret_cast<const uint4*>(xr + 8);
                const __nv_bfloat162* a2 = reinterpret_cast<const __nv_bfloat162*>(&xa);
                const __nv_bfloat162* b2 = reinterpret_cast<const __nv_bfloat162*>(&xb);
                float part = 0.f;
#pragma unroll
                for (int i = 0; i < 4; ++i) {
                    const float2 fa = __bfloat1622float2(a2[i]);
                    const float2 fb = __bfloat1622float2(b2[i]);
                    part += fa.x * wf[2 * i] + fa.y * wf[2 * i + 1];
                    part += fb.x * wf[8 + 2 * i] + fb.y * wf[8 + 2 * i + 1];
                }
                acc[m] += part * scale;
            }
        }
    }
#pragma unroll
    for (int m = 0; m < MAXM; ++m) {
        float v = acc[m];
#pragma unroll
        for (int off = 16; off > 0; off >>= 1) v += __shfl_xor_sync(0xffffffffu, v, off);
        if (lane == 0 && m < M) y[(size_t)m * N + n] = __float2bfloat16(v);
    }
}

// q * s -> bf16 weight, 16 weights per thread: the long inputs (the prompt) are multiplied with this, so a fused
// pass (1 byte read, 2 written per weight) replaces PyTorch's float32 round trip. Same arithmetic as
// (q.float() * s).to(bfloat16): an exact int8 x fp32 product, rounded to nearest-even bf16.
__global__ void w8_dequant_kernel(const int8_t* __restrict__ q, const float* __restrict__ s,
                                  __nv_bfloat16* __restrict__ out, long long total, int K, int G) {
    const long long idx = (static_cast<long long>(blockIdx.x) * blockDim.x + threadIdx.x) * 16;
    if (idx >= total) return;
    const long long n = idx / K;
    const int k = static_cast<int>(idx - n * K);
    const float scale = s[n * (K / G) + k / G];
    const uint4 packed = *reinterpret_cast<const uint4*>(q + idx);
    const int8_t* w = reinterpret_cast<const int8_t*>(&packed);
    __nv_bfloat162 o[8];
#pragma unroll
    for (int i = 0; i < 8; ++i)
        o[i] = __floats2bfloat162_rn(static_cast<float>(w[2 * i]) * scale, static_cast<float>(w[2 * i + 1]) * scale);
    *reinterpret_cast<uint4*>(out + idx) = *reinterpret_cast<const uint4*>(&o[0]);
    *reinterpret_cast<uint4*>(out + idx + 8) = *reinterpret_cast<const uint4*>(&o[4]);
}

}  // namespace

torch::Tensor w8_dequant(torch::Tensor q, torch::Tensor s, int64_t group) {
    TORCH_CHECK(q.is_cuda() && s.is_cuda() && q.scalar_type() == torch::kInt8 && s.scalar_type() == torch::kFloat32,
                "w8_dequant: int8 q and float32 s on the GPU");
    TORCH_CHECK(q.dim() == 2 && q.is_contiguous() && s.is_contiguous(), "w8_dequant: contiguous 2-D q expected");
    const int K = static_cast<int>(q.size(1));
    const int G = static_cast<int>(group);
    TORCH_CHECK(K % 16 == 0 && G % 16 == 0 && K % G == 0 && s.size(1) == K / G, "w8_dequant: bad shapes");
    const c10::cuda::CUDAGuard guard(q.device());
    auto out = torch::empty({q.size(0), K}, q.options().dtype(torch::kBFloat16));
    const long long total = q.numel();
    const int threads = 256;
    const long long blocks = (total / 16 + threads - 1) / threads;
    w8_dequant_kernel<<<static_cast<unsigned>(blocks), threads, 0, at::cuda::getCurrentCUDAStream()>>>(
        q.data_ptr<int8_t>(), s.data_ptr<float>(), reinterpret_cast<__nv_bfloat16*>(out.data_ptr()), total, K, G);
    C10_CUDA_KERNEL_LAUNCH_CHECK();
    return out;
}

torch::Tensor w8a16_mm(torch::Tensor x, torch::Tensor q, torch::Tensor s, int64_t group) {
    TORCH_CHECK(x.is_cuda() && q.is_cuda() && s.is_cuda(), "w8a16_mm: tensors must be on the GPU");
    TORCH_CHECK(x.scalar_type() == torch::kBFloat16, "w8a16_mm: x must be bfloat16");
    TORCH_CHECK(q.scalar_type() == torch::kInt8, "w8a16_mm: q must be int8");
    TORCH_CHECK(s.scalar_type() == torch::kFloat32, "w8a16_mm: s must be float32");
    TORCH_CHECK(x.dim() == 2 && q.dim() == 2 && s.dim() == 2, "w8a16_mm: 2-D tensors expected");
    TORCH_CHECK(x.is_contiguous() && q.is_contiguous() && s.is_contiguous(), "w8a16_mm: contiguous tensors expected");
    const int M = static_cast<int>(x.size(0));
    const int K = static_cast<int>(x.size(1));
    const int N = static_cast<int>(q.size(0));
    const int G = static_cast<int>(group);
    TORCH_CHECK(M >= 1 && M <= MAXM, "w8a16_mm: 1 to 4 rows of x");
    TORCH_CHECK(q.size(1) == K && K % 16 == 0, "w8a16_mm: K must match and be a multiple of 16");
    TORCH_CHECK(G % 16 == 0 && K % G == 0 && s.size(0) == N && s.size(1) == K / G, "w8a16_mm: bad group / scales");
    TORCH_CHECK(reinterpret_cast<uintptr_t>(x.data_ptr()) % 16 == 0 &&
                reinterpret_cast<uintptr_t>(q.data_ptr()) % 16 == 0, "w8a16_mm: 16-byte aligned data expected");
    const c10::cuda::CUDAGuard guard(x.device());
    auto y = torch::empty({M, N}, x.options());
    const dim3 block(32 * WARPS_PER_BLOCK);
    const dim3 grid((N + WARPS_PER_BLOCK - 1) / WARPS_PER_BLOCK);
    w8a16_kernel<<<grid, block, 0, at::cuda::getCurrentCUDAStream()>>>(
        reinterpret_cast<const __nv_bfloat16*>(x.data_ptr()), q.data_ptr<int8_t>(), s.data_ptr<float>(),
        reinterpret_cast<__nv_bfloat16*>(y.data_ptr()), M, N, K, G);
    C10_CUDA_KERNEL_LAUNCH_CHECK();
    return y;
}

PYBIND11_MODULE(TORCH_EXTENSION_NAME, m) {
    m.def("w8a16_mm", &w8a16_mm, "int8-weight x bf16 matrix product for 1-4 rows (decode)");
    m.def("w8_dequant", &w8_dequant, "int8 weight x group scales -> bf16 weight (for long inputs)");
}

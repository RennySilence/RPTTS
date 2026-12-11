"""Builds the worker's optional CUDA kernels (now: w8a16.cu, int8 weights for Qwen3-TTS) next to this file.

    .venv-qwen3tts\\Scripts\\python.exe tts_worker\\kernels\\build_kernels.py

Needs the NVIDIA CUDA toolkit (nvcc; CUDA_PATH / CUDA_HOME) and the Visual Studio C++ build tools. Uses setuptools
only (no ninja). The engines work without the result: an option that needs a kernel which isn't built falls back
to the full-precision weights and says so in the worker log. The built .pyd is tied to this environment's Python
and PyTorch versions; rebuild after changing them.

RPTTS session 39 (experimental AMD): run with the AMD environment's Python (.venv-qwen3tts-rocm, PyTorch built for
ROCm) and it builds rtts_w8a16_hip.pyd instead: PyTorch translates the .cu file to HIP itself. Needs AMD's ROCm SDK
compilers for Windows (pip install "rocm[devel]" into that environment, or the HIP SDK) and the Visual Studio C++
build tools; the architectures come from PYTORCH_ROCM_ARCH (default: RDNA 3 and 4). Not built or run yet on an AMD
card (none at the development PC): the worker checks a HIP build against PyTorch's own arithmetic before using it
(int8.self_test) and otherwise keeps the int8 weights on PyTorch's dequantize + matmul path.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    import torch
    from setuptools import setup
    from torch.utils.cpp_extension import BuildExtension, CUDAExtension
    if getattr(torch.version, "hip", None):
        os.environ.setdefault("PYTORCH_ROCM_ARCH", "gfx1100;gfx1101;gfx1102;gfx1200;gfx1201")
        sys.argv = [sys.argv[0], "build_ext", "--build-lib", HERE, "--build-temp", os.path.join(HERE, "build-hip")]
        setup(name="rtts_kernels_hip", script_args=sys.argv[1:],
              ext_modules=[CUDAExtension("rtts_w8a16_hip", [os.path.join(HERE, "w8a16.cu")],
                                         extra_compile_args={"cxx": ["/O2", "/std:c++17"], "nvcc": ["-O3"]})],
              cmdclass={"build_ext": BuildExtension.with_options(use_ninja=False)})
        return
    # Turing uses the toolkit's software BF16 conversions. Keep native Ampere/Ada images and forward PTX.
    os.environ.setdefault("TORCH_CUDA_ARCH_LIST", "7.5;8.0;8.6;8.9+PTX")
    os.environ.setdefault("CUDA_HOME", os.environ.get("CUDA_PATH", ""))
    nvcc = ["-O3", "-std=c++17", "-allow-unsupported-compiler", "-Xcompiler", "/Zc:__cplusplus"]
    sys.argv = [sys.argv[0], "build_ext", "--build-lib", HERE, "--build-temp", os.path.join(HERE, "build")]
    setup(name="rtts_kernels", script_args=sys.argv[1:],
          ext_modules=[CUDAExtension("rtts_w8a16", [os.path.join(HERE, "w8a16.cu")],
                                     extra_compile_args={"cxx": ["/O2", "/std:c++17"], "nvcc": nvcc})],
          cmdclass={"build_ext": BuildExtension.with_options(use_ninja=False)})


if __name__ == "__main__":
    main()

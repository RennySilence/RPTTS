"""RPTTS session 39 (experimental AMD support): the graphics cards this PC has, which of them RPTTS's voice engines can
use, and Windows' own memory counters for a card (what Task Manager shows). No heavy imports: RTTS imports it at start,
Resource Protection's thread and diagnostics read its counters, and the checks run it without a window.

Where a card comes from: DXGI (the list DirectX itself uses: name, PCI vendor / device id, the card's own memory,
the LUID Windows' counters are keyed by). Its memory figure is not capped at 4 GB like WMI's.

Which engines can use an AMD card (from AMD's ROCm Core SDK 10.2.0 notes):
- PyTorch on ROCm for Windows (Chatterbox, Qwen3-TTS 1.7B int8, character voices): the GPU architectures AMD lists
  for Windows PyTorch: RDNA 4 (gfx1200 RX 9060 XT / 9060, gfx1201 RX 9070 / 9070 XT / AI PRO R9700) and RDNA 3
  (gfx1100-1102; the APUs gfx1103 / gfx1150-1153 are integrated graphics). Each needs its own device package, so
  setup_amd.ps1 asks for the architecture found here.
- DirectML (Kokoro, through onnxruntime-directml): any DirectX 12 card, older Radeons included.

Test hook: RPTTS_TEST_GPU="amd:AMD Radeon RX 9060 XT:8" (vendor:name:GB, several separated by ";", or "none")
replaces the real list everywhere (detection, the backend choice, the installer's own test uses its name table).
"""
import os
import re
import sys

IS_WIN = sys.platform == "win32"
VENDORS = {0x10DE: "nvidia", 0x1002: "amd", 0x1022: "amd", 0x8086: "intel", 0x1414: "microsoft"}
REFERENCE_ARCH = "gfx1200"                    # the RX 9060 XT 8 GB this work was planned for
# AMD's Windows PyTorch architectures (ROCm 10.2.0): "reference" = planned and simulated against, "listed" = AMD lists
# it (RPTTS untested), "integrated" = listed, but integrated graphics sharing the PC's RAM with the game
ROCM_ARCHS = {"gfx1200": "reference", "gfx1201": "listed", "gfx1100": "listed", "gfx1101": "listed",
              "gfx1102": "listed", "gfx1103": "integrated", "gfx1150": "integrated", "gfx1151": "integrated",
              "gfx1152": "integrated", "gfx1153": "integrated"}
# Radeon product names -> architecture, first match wins (mobile Navi 33 before the desktop RX 7700 XT's Navi 32).
# Names as AMD's driver reports them ("AMD Radeon RX 9060 XT"); RPTTS.iss AmdRocmName and setup_amd.ps1 keep the same table.
AMD_NAMES = (
    (r"\bRX\s*9070|\bR9700\b", "gfx1201"),
    (r"\bRX\s*9060|\bRX\s*9050|\bR9600", "gfx1200"),
    (r"\bRX\s*7[67]00S\b|\bRX\s*7600M|\bRX\s*7600\b|\bRX\s*7600\s*XT|\bRX\s*7650|\bPRO\s*W7[56]00\b", "gfx1102"),
    (r"\bRX\s*7900|\bPRO\s*W7900|\bPRO\s*W7800", "gfx1100"),
    (r"\bRX\s*7800|\bRX\s*7700|\bPRO\s*W7700|\bPRO\s*V710", "gfx1101"),
    (r"\b(780M|760M|740M)\b", "gfx1103"),
    (r"\b(890M|880M)\b", "gfx1150"),
    (r"\b80[56]0S\b", "gfx1151"),
    (r"\b(860M|840M|820M)\b", "gfx1152"),
)
# PCI device ids, used only when the name says nothing (a generic driver name)
AMD_DEVICE_IDS = {0x7550: "gfx1201", 0x7551: "gfx1201", 0x7590: "gfx1200", 0x744C: "gfx1100", 0x747E: "gfx1101",
                  0x7480: "gfx1102"}
GIB = 1024 ** 3


class Adapter:
    """One graphics adapter. vram: its own memory in bytes (0 = integrated / unknown); luid: (high, low) for Windows'
    counters; index: DXGI's order (DirectML's device_id); software: Microsoft's Basic Render Driver and the like."""

    def __init__(self, name, vendor_id=0, device_id=0, vram=0, shared=0, luid=(0, 0), index=0, software=False):
        self.name, self.vendor_id, self.device_id = name or "", int(vendor_id), int(device_id)
        self.vram, self.shared, self.luid, self.index = int(vram), int(shared), tuple(luid), int(index)
        self.software = bool(software)

    @property
    def vendor(self):
        v = VENDORS.get(self.vendor_id)
        if v:
            return v
        low = self.name.lower()
        for word, v in (("nvidia", "nvidia"), ("geforce", "nvidia"), ("radeon", "amd"), ("amd", "amd"),
                        ("intel", "intel"), ("microsoft", "microsoft")):
            if word in low:
                return v
        return "other"

    @property
    def arch(self):
        return amd_arch(self.name, self.device_id) if self.vendor == "amd" else ""

    @property
    def rocm(self):
        """"reference" / "listed" / "integrated" (AMD's Windows PyTorch has this card's architecture) or ""."""
        return ROCM_ARCHS.get(self.arch, "")

    @property
    def luid_text(self):
        return "luid_0x%08X_0x%08X" % (self.luid[0] & 0xFFFFFFFF, self.luid[1] & 0xFFFFFFFF)

    def as_dict(self):
        return {"name": self.name, "vendor": self.vendor, "vram": self.vram, "arch": self.arch, "rocm": self.rocm,
                "index": self.index}

    def __repr__(self):
        return "Adapter(%r, %s, %.1f GB%s)" % (self.name, self.vendor, self.vram / GIB,
                                               ", " + self.arch if self.arch else "")


def amd_arch(name, device_id=0):
    """The GPU architecture (gfx target) of an AMD card from its name, else its PCI device id; "" if unknown."""
    for pattern, arch in AMD_NAMES:
        if re.search(pattern, name or "", re.I):
            return arch
    return AMD_DEVICE_IDS.get(int(device_id or 0), "")


# --------------------------------------------------------------------------------------------- the adapter list
def test_adapters():
    """RPTTS_TEST_GPU's adapters, or None when it isn't set."""
    spec = (os.environ.get("RPTTS_TEST_GPU") or "").strip()
    if not spec:
        return None
    if spec.lower() == "none":
        return []
    out = []
    for i, part in enumerate(p for p in spec.split(";") if p.strip()):
        bits = part.split(":")
        vendor = bits[0].strip().lower()
        name = bits[1].strip() if len(bits) > 1 else vendor
        try:
            gb = float(bits[2]) if len(bits) > 2 else 8.0
        except ValueError:
            gb = 8.0
        vid = {"nvidia": 0x10DE, "amd": 0x1002, "intel": 0x8086}.get(vendor, 0)
        out.append(Adapter(name, vid, 0, int(gb * GIB), 0, (0, i + 1), i))
    return out


_CACHE = []


def adapters(refresh=False):
    """Every graphics adapter Windows has (software renderers included, marked), DXGI's order. Cached per run."""
    fake = test_adapters()
    if fake is not None:
        return fake
    if refresh or not _CACHE:
        found = []
        try:
            found = _dxgi_adapters()
        except Exception:
            found = []
        _CACHE[:] = [found]
    return list(_CACHE[0])


def hardware(found=None):
    """The real cards (no software / remote renderer, no Microsoft adapter)."""
    found = adapters() if found is None else found
    return [a for a in found if not a.software and a.vendor != "microsoft"]


def best(found=None):
    """The card a voice engine would run on: the one with the most memory of its own (an integrated chip has little or
    none), NVIDIA / AMD before others when equal. None without a real card."""
    cards = hardware(found)
    if not cards:
        return None
    rank = {"nvidia": 2, "amd": 2, "intel": 1}
    return max(cards, key=lambda a: (a.vram, rank.get(a.vendor, 0), -a.index))


def best_amd(found=None):
    """The AMD card with the most memory of its own (a Radeon card beside a Ryzen's integrated graphics), or None."""
    cards = [a for a in hardware(found) if a.vendor == "amd"]
    return max(cards, key=lambda a: (bool(a.rocm and a.rocm != "integrated"), a.vram, -a.index)) if cards else None


def summary(found=None):
    """{"cards": [...], "best": {...}} for diagnostics and the AMD check: names of graphics cards only."""
    found = adapters() if found is None else found
    b = best(found)
    return {"cards": [a.as_dict() for a in hardware(found)], "best": b.as_dict() if b else None}


if IS_WIN:
    import ctypes
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                    ("Data4", ctypes.c_ubyte * 8)]

    class _LUID(ctypes.Structure):
        _fields_ = [("LowPart", ctypes.c_uint32), ("HighPart", ctypes.c_int32)]

    class _DESC1(ctypes.Structure):           # DXGI_ADAPTER_DESC1
        _fields_ = [("Description", ctypes.c_wchar * 128), ("VendorId", ctypes.c_uint), ("DeviceId", ctypes.c_uint),
                    ("SubSysId", ctypes.c_uint), ("Revision", ctypes.c_uint),
                    ("DedicatedVideoMemory", ctypes.c_size_t), ("DedicatedSystemMemory", ctypes.c_size_t),
                    ("SharedSystemMemory", ctypes.c_size_t), ("AdapterLuid", _LUID), ("Flags", ctypes.c_uint)]

    def _guid(text):
        import uuid
        u = uuid.UUID(text)
        return _GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))

    def _vcall(obj, index, argtypes, *args):
        """Call method `index` of a COM interface pointer (HRESULT result)."""
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtbl[index])
        return fn(obj, *args)

    def _dxgi_adapters():
        dxgi = ctypes.WinDLL("dxgi")
        factory = ctypes.c_void_p()
        iid = _guid("770aae78-f26f-4dba-a829-253c83d1b387")          # IDXGIFactory1
        if dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)) != 0 or not factory.value:
            return []
        found = []
        try:
            for i in range(16):
                ad = ctypes.c_void_p()
                hr = _vcall(factory, 12, (ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)), i, ctypes.byref(ad))
                if hr != 0 or not ad.value:           # DXGI_ERROR_NOT_FOUND: no more adapters
                    break
                try:
                    d = _DESC1()
                    if _vcall(ad, 10, (ctypes.POINTER(_DESC1),), ctypes.byref(d)) == 0:
                        found.append(Adapter(d.Description, d.VendorId, d.DeviceId, d.DedicatedVideoMemory,
                                             d.SharedSystemMemory, (d.AdapterLuid.HighPart, d.AdapterLuid.LowPart),
                                             i, bool(d.Flags & 3)))      # 1 remote, 2 software
                finally:
                    _vcall(ad, 2, ())                 # Release
        finally:
            _vcall(factory, 2, ())
        return found

    def driver_info(name):
        """{"driver": Windows' driver version, "adrenalin": AMD's software version} of the adapter with this name, from
        the display class registry key (read only); {} if not found."""
        import winreg
        path = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as cls:
                i = 0
                while True:
                    try:
                        sub = winreg.EnumKey(cls, i)
                    except OSError:
                        return {}
                    i += 1
                    if not sub.isdigit():
                        continue
                    try:
                        with winreg.OpenKey(cls, sub) as k:
                            if str(winreg.QueryValueEx(k, "DriverDesc")[0]) != name:
                                continue
                            out = {}
                            for value, key in (("DriverVersion", "driver"), ("RadeonSoftwareVersion", "adrenalin")):
                                try:
                                    out[key] = str(winreg.QueryValueEx(k, value)[0])
                                except OSError:
                                    pass
                            return out
                    except OSError:
                        continue
        except OSError:
            return {}

    class _PdhItem(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double)]

    class AdapterMemory:
        """Windows' \\GPU Adapter Memory(*) counters: memory in use on a card by every program together (dedicated =
        the card's own memory, shared = system RAM it borrowed), what Task Manager's GPU page shows. Vendor-neutral:
        Resource Protection and diagnostics read it where NVIDIA's driver (NVML) isn't there, e.g. on AMD cards."""
        MORE = 0x800007D2

        def __init__(self):
            self.pdh = ctypes.WinDLL("pdh")
            self.q = wintypes.HANDLE()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.q)):
                raise OSError("PdhOpenQuery failed")
            self.c = {}
            for key, path in (("ded", r"\GPU Adapter Memory(*)\Dedicated Usage"),
                              ("shr", r"\GPU Adapter Memory(*)\Shared Usage")):
                h = wintypes.HANDLE()
                if self.pdh.PdhAddEnglishCounterW(self.q, path, None, ctypes.byref(h)) == 0:
                    self.c[key] = h
            if "ded" not in self.c:
                self.close()
                raise OSError("no GPU adapter memory counters")

        def _array(self, h):
            size, count = wintypes.DWORD(0), wintypes.DWORD(0)
            rc = self.pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(count), None)
            if (rc & 0xFFFFFFFF) != self.MORE:
                return
            buf = (ctypes.c_byte * size.value)()
            if self.pdh.PdhGetFormattedCounterArrayW(h, 0x200, ctypes.byref(size), ctypes.byref(count), buf):
                return
            items = ctypes.cast(buf, ctypes.POINTER(_PdhItem))
            for i in range(count.value):
                yield items[i].name or "", items[i].value

        def read(self, luid_text):
            """{"ded": MB, "shr": MB} in use on the adapter with this LUID (its physical parts summed)."""
            self.pdh.PdhCollectQueryData(self.q)
            out = {"ded": 0.0, "shr": 0.0}
            want = luid_text.lower()
            for key, h in self.c.items():
                for name, value in self._array(h):
                    if name.lower().startswith(want):
                        out[key] += value / 2 ** 20
            return out

        def close(self):
            try:
                self.pdh.PdhCloseQuery(self.q)
            except Exception:
                pass
else:
    def _dxgi_adapters():
        return []

    def driver_info(name):
        return {}

    class AdapterMemory:
        def __init__(self):
            raise OSError("Windows only")


class CardMemory:
    """One card's memory from Windows' counters: (total, used, free) in MB like NVML's, total from DXGI. For the AMD
    card (or any card NVML can't read). RPTTS_TEST_GPU's cards have no counters: OSError."""

    def __init__(self, adapter=None):
        self.adapter = adapter or best()
        if self.adapter is None or not self.adapter.vram or test_adapters() is not None:
            raise OSError("no card to read")
        self.counters = AdapterMemory()
        self.total = int(self.adapter.vram / 2 ** 20)

    def memory(self):
        d = self.counters.read(self.adapter.luid_text)
        used = int(round(d["ded"]))
        return self.total, used, max(0, self.total - used), int(round(d["shr"]))

    def close(self):
        self.counters.close()


def watched_card():
    """The card Resource Protection and diagnostics read through Windows where NVML can't: the AMD card with at least
    2 GB of its own memory (a Ryzen's integrated graphics has no card memory to run out of, and an Intel chip's
    numbers would only raise false alarms), or with RPTTS_GUARD_SAMPLER=dxgi the best card of any brand (to compare
    Windows' numbers with NVML's on an NVIDIA card). None otherwise."""
    if (os.environ.get("RPTTS_GUARD_SAMPLER") or "").strip().lower() == "dxgi":
        return best()
    a = best_amd()
    return a if a is not None and a.vram >= 2 * GIB else None


class DxgiCard:
    """NVML's interface as rtts_diag and rtts_guard use it (memory(), sample(), brief(), static(), throttle), from
    Windows' numbers: the card's memory from DXGI, what is in use from \\GPU Adapter Memory. Memory only: Windows
    has no counters for clocks, temperature or slowdown reasons, so Resource Protection's "hw" sign never shows."""
    throttle = None

    def __init__(self, adapter):
        self.card = CardMemory(adapter)
        self.adapter = self.card.adapter

    @classmethod
    def open(cls):
        """A reader for watched_card(), or None (no such card, no counters)."""
        a = watched_card()
        if a is None:
            return None
        try:
            return cls(a)
        except Exception:
            return None

    def memory(self):
        """(total, used, free, reserved) in MB like Nvml.memory(); reserved is None (not known)."""
        total, used, free, _shr = self.card.memory()
        return total, used, free, None

    def sample(self):
        total, used, free, shr = self.card.memory()
        return {"used": used, "free": free, "total": total, "shared": shr, "src": "dxgi"}

    def brief(self):
        return {"used": self.card.memory()[1]}

    def static(self):
        a = self.adapter
        out = {"name": a.name, "vendor": a.vendor, "total_mb": self.card.total, "src": "dxgi"}
        if a.arch:
            out["arch"] = a.arch
        try:
            out.update(driver_info(a.name))
        except Exception:
            pass
        return out

    def close(self):
        self.card.close()


if __name__ == "__main__":             # python rptts_gpu.py: what this PC has
    import json
    print(json.dumps(summary(), indent=1))
    for a in adapters():
        print(a, a.luid_text, "software" if a.software else "")
    try:
        m = CardMemory()
        print("card memory (total, used, free, shared MB):", m.memory())
        m.close()
    except OSError as e:
        print("no card memory counters:", e)

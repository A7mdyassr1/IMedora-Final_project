"""Resource measurement (elapsed time, process RSS), kept apart from relevance metrics.

Measurement never affects retrieval: every probe failure is caught and recorded in `errors`, and the caller keeps
its results. RSS sources, in order: psutil (if importable), the Windows API (GetProcessMemoryInfo via ctypes), or
POSIX getrusage (peak only). `peak_rss_mb` is the larger of the sampled RSS values and the OS-reported peak when
available. No budget is defined here: operational latency/memory budgets are a pending human decision.
"""
import ctypes
import platform
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field

_MB = 1024.0 * 1024.0


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ResourceSample(_Strict):
    label: str
    elapsed_s: float = Field(ge=0)
    rss_mb: Optional[float] = None


class ResourceReport(_Strict):
    """Volatile by nature: never part of any reproducibility hash."""
    rss_source: str
    elapsed_s: float = Field(ge=0)
    samples: Tuple[ResourceSample, ...]
    peak_rss_mb: Optional[float] = None
    errors: Tuple[str, ...] = ()


def _psutil_rss() -> Tuple[Optional[float], Optional[float]]:
    import psutil  # optional, imported lazily
    info = psutil.Process().memory_info()
    peak = getattr(info, "peak_wset", None)
    return info.rss / _MB, (peak / _MB if peak else None)


def _windows_rss() -> Tuple[Optional[float], Optional[float]]:
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    get_info = ctypes.windll.psapi.GetProcessMemoryInfo
    get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    get_info.restype = wintypes.BOOL
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    if not get_info(wintypes.HANDLE(handle), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return counters.WorkingSetSize / _MB, counters.PeakWorkingSetSize / _MB


def _posix_rss() -> Tuple[Optional[float], Optional[float]]:
    import resource  # POSIX only
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / _MB if sys.platform == "darwin" else peak / 1024.0  # bytes on macOS, KiB on Linux
    return None, peak_mb


def default_rss_reader() -> Tuple[str, Callable[[], Tuple[Optional[float], Optional[float]]]]:
    try:
        import psutil  # noqa: F401  (availability check only)
        return "psutil", _psutil_rss
    except Exception:  # noqa: BLE001
        pass
    if platform.system() == "Windows":
        return "windows-api", _windows_rss
    return "posix-getrusage", _posix_rss


@dataclass
class ResourceMonitor:
    """`sample(label)` never raises; failures are recorded and the measurement degrades to None."""
    reader: Optional[Callable[[], Tuple[Optional[float], Optional[float]]]] = None
    source: str = ""
    _start: float = field(default_factory=time.perf_counter)
    _samples: List[ResourceSample] = field(default_factory=list)
    _errors: List[str] = field(default_factory=list)
    _os_peak: Optional[float] = None

    def __post_init__(self) -> None:
        if self.reader is None:
            try:
                self.source, self.reader = default_rss_reader()
            except Exception as exc:  # noqa: BLE001
                self.source, self.reader = "unavailable", None
                self._errors.append(f"no RSS source: {type(exc).__name__}: {exc}")

    def sample(self, label: str) -> None:
        rss = None
        if self.reader is not None:
            try:
                rss, peak = self.reader()
                if peak is not None:
                    self._os_peak = max(self._os_peak or 0.0, peak)
            except Exception as exc:  # noqa: BLE001 - measurement must never break the run
                self._errors.append(f"{label}: RSS unavailable ({type(exc).__name__}: {exc})")
        self._samples.append(ResourceSample(label=label, elapsed_s=time.perf_counter() - self._start, rss_mb=rss))

    def report(self) -> ResourceReport:
        values = [s.rss_mb for s in self._samples if s.rss_mb is not None]
        if self._os_peak is not None:
            values.append(self._os_peak)
        return ResourceReport(
            rss_source=self.source or "unavailable", elapsed_s=time.perf_counter() - self._start,
            samples=tuple(self._samples), peak_rss_mb=max(values) if values else None, errors=tuple(self._errors),
        )

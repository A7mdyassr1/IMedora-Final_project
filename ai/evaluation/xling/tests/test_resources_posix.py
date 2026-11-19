"""Stage 8.1: SIMULATED coverage of the POSIX memory-measurement path (a stand-in `resource` module). This checks the
unit conversion and reader selection on any OS; it is NOT Linux validation (see setup/LINUX_VALIDATION.md)."""
import builtins
import sys
import types

import pytest

from ai.evaluation.xling import resources


def _fake_resource(maxrss):
    mod = types.ModuleType("resource")
    mod.RUSAGE_SELF = 0
    mod.getrusage = lambda who: types.SimpleNamespace(ru_maxrss=maxrss)
    return mod


@pytest.mark.parametrize("platform_name,maxrss,expected_mb", [
    ("linux", 512 * 1024, 512.0),                  # Linux reports KiB
    ("darwin", 256 * 1024 * 1024, 256.0),          # macOS reports bytes
])
def test_posix_peak_rss_units(monkeypatch, platform_name, maxrss, expected_mb):
    monkeypatch.setitem(sys.modules, "resource", _fake_resource(maxrss))
    monkeypatch.setattr(resources.sys, "platform", platform_name)
    current, peak = resources._posix_rss()
    assert current is None and peak == pytest.approx(expected_mb)


def test_posix_reader_is_selected_without_psutil_on_non_windows(monkeypatch):
    real_import = builtins.__import__

    def no_psutil(name, *args, **kwargs):
        if name == "psutil":
            raise ImportError("psutil unavailable (simulated)")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_psutil)
    monkeypatch.setattr(resources.platform, "system", lambda: "Linux")
    source, reader = resources.default_rss_reader()
    assert (source, reader) == ("posix-getrusage", resources._posix_rss)


def test_monitor_degrades_to_none_when_the_posix_reader_fails():
    def broken():
        raise OSError("getrusage unavailable (simulated)")

    monitor = resources.ResourceMonitor(reader=broken, source="posix-getrusage")
    monitor.sample("load")                          # never raises
    assert monitor._errors

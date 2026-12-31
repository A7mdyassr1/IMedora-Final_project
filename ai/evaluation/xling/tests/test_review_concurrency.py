"""Stage 8.3.1: cross-process verification of the atomic successor claim of the review workspace.

Scope of this evidence, and nothing more: independent spawned Python processes on Windows, each running the real
`review-import` CLI code path (race_worker.py), against one workspace in a local temporary NTFS directory. Linux,
network shares and synced folders (OneDrive etc.) are NOT covered and are not claimed. Reviewer aliases are TST-xx
fixtures; nothing here is a real review, and nothing is written outside the pytest temporary directory.

    XLING_RACE_ROUNDS=<n>   rounds per race mode (default 20)
"""
import ctypes
import hashlib
import multiprocessing
import os
import queue
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ai.evaluation.xling import review_ops
from ai.evaluation.xling.review_ops import head, init_workspace, workspace_status
from ai.evaluation.xling.tests import race_worker
from ai.evaluation.xling.review_workflow import export_packet, write_packet
from ai.evaluation.xling.tests.test_review_ops import P104, assert_prior_files_untouched, snapshot
from ai.evaluation.xling.tests.test_review_workflow import PROVENANCE, V1, gold_row, v1  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(sys.platform != "win32",
                                reason="cross-process claim evidence is collected for Windows / local NTFS only")

ROUNDS = int(os.environ.get("XLING_RACE_ROUNDS", "20"))
CTX = multiprocessing.get_context("spawn")                               # fresh interpreters, nothing inherited
CLAIM_CONFLICT = ("a successor of this version was already recorded", "NOT applied")
STALE_PARENT = "packet was exported from a different dataset version"
TIMEOUT = 300
# The CLI stamps an import with the REAL clock and requires exported_at <= decided_at <= imported_at, so these
# packets are exported and decided in the recent past (the other tests' fixed future dates would be refused).
NOW = datetime.now(timezone.utc).replace(microsecond=0)
T0, EXPORTED, DECIDED = NOW - timedelta(hours=3), NOW - timedelta(hours=2), NOW - timedelta(hours=1)


def _filesystem(path: Path) -> str:
    """'NTFS' etc. for a local fixed drive; otherwise why the location is out of scope."""
    resolved = str(Path(path).resolve())
    if resolved.startswith("\\\\"):
        return "network (UNC) path"
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        synced = os.environ.get(var)
        if synced and os.path.normcase(resolved).startswith(os.path.normcase(os.path.abspath(synced))):
            return "synced folder"
    root = os.path.splitdrive(resolved)[0] + "\\"
    kernel32 = ctypes.windll.kernel32
    if kernel32.GetDriveTypeW(root) != 3:                                 # DRIVE_FIXED
        return "not a local fixed drive"
    name = ctypes.create_unicode_buffer(64)
    if not kernel32.GetVolumeInformationW(root, None, 0, None, None, None, name, 64):
        return "unknown file system"
    return name.value


@pytest.fixture
def isolated(tmp_path):
    fs = _filesystem(tmp_path)
    if fs != "NTFS":
        pytest.skip(f"temporary directory is not on a local NTFS drive ({fs}): out of the verified scope")
    return tmp_path


@pytest.fixture(scope="module")
def packets(v1, tmp_path_factory):
    """Two different valid packets exported from the SAME parent (the base), each with one synthetic gold decision."""
    root = tmp_path_factory.mktemp("race-packets")
    out = []
    for tag, alias in (("A", "TST-21"), ("B", "TST-22")):
        packet = write_packet(export_packet(v1, PROVENANCE, "validation", f"PKT-RACE-{tag}", EXPORTED),
                              root / f"packet-{tag}")
        gold_row(packet, *P104, alias, at=DECIDED.strftime("%Y-%m-%dT%H:%M:%SZ"))
        out.append(packet)
    return out


def _manifest_sha(packet: Path) -> str:
    import json
    return json.loads((packet / "export_manifest.json").read_bytes())["manifest_sha256"]


def _consumers(ws: Path) -> Counter:
    return Counter(e["packet_manifest_sha256"] for e in review_ops._chain(ws)[1:])


def _run(processes, results):
    for p in processes:
        p.start()
    reports, deadline = [], time.monotonic() + TIMEOUT
    try:
        while len(reports) < len(processes):
            try:
                reports.append(results.get(timeout=1))
            except queue.Empty:
                exited = [p.exitcode for p in processes if not p.is_alive()]
                if len(exited) > len(reports):                            # a child died without reporting
                    try:
                        reports.append(results.get(timeout=5))            # (unless its report is still in flight)
                        continue
                    except queue.Empty:
                        pytest.fail(f"a child process exited without a report (exit codes {exited})")
                if time.monotonic() > deadline:
                    pytest.fail("child processes timed out")
        for p in processes:
            p.join(TIMEOUT)
    finally:
        for p in processes:
            if p.is_alive():
                p.kill()
    assert [p.exitcode for p in processes] == [0] * len(processes)
    pids = {r["pid"] for r in reports}
    assert len(pids) == len(processes) and os.getpid() not in pids         # separate OS processes
    return {r["version_id"]: r for r in reports}


def _race(ws: Path, pair, vids, sync_point):
    barrier, results = CTX.Barrier(2), CTX.Queue()
    procs = [CTX.Process(target=race_worker.race_import, args=(str(ws), str(p), v, sync_point, barrier, results))
             for p, v in zip(pair, vids)]
    return _run(procs, results)


def _plain_import(ws: Path, packet: Path, vid: str):
    results = CTX.Queue()
    return _run([CTX.Process(target=race_worker.plain_import, args=(str(ws), str(packet), vid, results))],
                results)[vid]


def _check_race_round(ws, corpus, v1, pair, vids, reports, ws_before, packets_before) -> str:
    """The invariants of one race; returns how the loser was refused ('claim_conflict' or 'stale_parent')."""
    assert sorted(str(r["code"]) for r in reports.values()) == ["0", "2"], reports
    winner = next(v for v, r in reports.items() if r["code"] == 0)
    loser = next(v for v in vids if v != winner)
    assert reports[winner]["stdout"].startswith(f"OK version {winner} = "), reports[winner]
    err = reports[loser]["stderr"]
    assert err.startswith("FAILED: ") and reports[loser]["stdout"] == "", reports[loser]
    if all(s in err for s in CLAIM_CONFLICT):
        refused = "claim_conflict"
    elif STALE_PARENT in err:
        refused = "stale_parent"
    else:
        pytest.fail(f"loser {loser} failed for an unexpected reason: {err}")

    status = workspace_status(ws)
    assert [e["version_id"] for e in status["chain"]] == ["BASE", winner]   # exactly one authoritative successor
    assert [p.name for p in (ws / "ledger" / "children").iterdir()] == [f"{v1.sha256}.json"]
    assert status["integrity_problems"] == [] and status["incomplete_versions"] == []
    assert status["orphan_versions"] == ([loser] if refused == "claim_conflict" else [])
    assert head(ws, corpus).sha256 == status["head_sha256"] == status["chain"][-1]["sha256"]
    if refused == "stale_parent":
        assert not (ws / "versions" / loser).exists()                    # refused before anything was written

    winner_packet = pair[vids.index(winner)]
    consumed = _consumers(ws)
    assert consumed == Counter({_manifest_sha(winner_packet): 1})        # consumed once, by the winner only
    assert_prior_files_untouched(ws_before, snapshot(ws))                # BASE and the ledger root unchanged
    assert {str(p): snapshot(p) for p in set(pair)} == packets_before    # the packets themselves unchanged
    return refused


@pytest.mark.parametrize("sync_point,same_packet", [("claim", False), ("start", False), ("claim", True)],
                         ids=["barrier-at-claim", "barrier-at-start", "same-packet-barrier-at-claim"])
def test_two_processes_importing_against_one_parent_never_fork(sync_point, same_packet, v1, corpus, packets,
                                                                 isolated, capsys):
    source = hashlib.sha256((V1 / "dataset.json").read_bytes()).hexdigest()
    pair = [packets[0], packets[0]] if same_packet else list(packets)
    packets_before = {str(p): snapshot(p) for p in set(pair)}
    tally = Counter()
    for n in range(ROUNDS):
        ws = init_workspace(isolated / f"ws-{n:03d}", v1, T0)
        vids = [f"V-{n:03d}-A", f"V-{n:03d}-B"]
        ws_before = snapshot(ws)
        reports = _race(ws, pair, vids, sync_point)
        tally[_check_race_round(ws, corpus, v1, pair, vids, reports, ws_before, packets_before)] += 1
        tally["successful_imports"] += 1
    assert hashlib.sha256((V1 / "dataset.json").read_bytes()).hexdigest() == source
    with capsys.disabled():
        print(f"\n[8.3.1] {sync_point}{' same-packet' if same_packet else ''}: rounds={ROUNDS} "
              f"successful_imports={tally['successful_imports']} claim_conflicts={tally['claim_conflict']} "
              f"stale_parent_refusals={tally['stale_parent']}")
    assert tally["successful_imports"] == ROUNDS
    assert tally["claim_conflict"] + tally["stale_parent"] == ROUNDS
    if sync_point == "claim":
        assert tally["claim_conflict"] == ROUNDS                          # both sealed, both claimed: one slot


@pytest.mark.parametrize("point,left_as", [
    ("mid-version-write", "incomplete"),
    ("before-claim", "orphan"),
    ("mid-claim-write", "orphan"),
    ("after-claim", "applied"),
])
def test_a_process_terminated_during_import_leaves_a_recoverable_workspace(point, left_as, v1, corpus, packets,
                                                                            isolated):
    ws = init_workspace(isolated / "ws", v1, T0)
    packet = packets[0]
    ws_before, packet_before = snapshot(ws), snapshot(packet)
    reached = CTX.Event()
    proc = CTX.Process(target=race_worker.crash_import, args=(str(ws), str(packet), "V-1", point, reached))
    proc.start()
    try:
        deadline = time.monotonic() + TIMEOUT
        while not reached.wait(timeout=1):
            assert proc.is_alive(), f"the child exited (code {proc.exitcode}) before reaching {point}"
            assert time.monotonic() < deadline, f"the child never reached {point}"
    finally:
        proc.kill()                                                       # TerminateProcess: no cleanup runs
        proc.join(TIMEOUT)
    assert proc.exitcode not in (0, None)

    status = workspace_status(ws)                                         # the workspace stays readable
    assert status["integrity_problems"] == []
    assert_prior_files_untouched(ws_before, snapshot(ws))
    if left_as == "applied":
        assert [e["version_id"] for e in status["chain"]] == ["BASE", "V-1"]
        retry = _plain_import(ws, packet, "V-2")                          # replay in a new process is refused
        assert retry["code"] == 2 and "already consumed by version V-1" in retry["stderr"], retry
        assert _consumers(ws) == Counter({_manifest_sha(packet): 1})
    else:
        assert status["head_version"] == "BASE"
        listed = status["incomplete_versions"] if left_as == "incomplete" else status["orphan_versions"]
        assert listed == ["V-1"], status
        before_retry = snapshot(ws)
        retry = _plain_import(ws, packet, "V-2")                          # recovery: retry with a NEW version id
        assert retry["code"] == 0, retry
        status = workspace_status(ws)
        assert [e["version_id"] for e in status["chain"]] == ["BASE", "V-2"]
        listed = status["incomplete_versions"] if left_as == "incomplete" else status["orphan_versions"]
        assert listed == ["V-1"] and status["integrity_problems"] == []   # the interrupted attempt stays visible
        assert_prior_files_untouched(before_retry, snapshot(ws))
        assert _consumers(ws) == Counter({_manifest_sha(packet): 1})
    assert head(ws, corpus).sha256 == status["head_sha256"]
    assert snapshot(packet) == packet_before

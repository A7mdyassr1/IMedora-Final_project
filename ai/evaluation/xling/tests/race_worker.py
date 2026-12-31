"""Child-process entry points for the Stage 8.3.1 cross-process tests (not a test module: never collected).

Every function here runs in its OWN spawned Python interpreter (a separate Windows process). It drives the REAL CLI
entry point, `__main__.main(["review-import", ...])`, exactly as `python -m ai.evaluation.xling review-import` does.
The only addition is one hook installed in that child: a cross-process barrier (so two claims race) or a pause at a
chosen point of the import (so the parent can terminate the process there with TerminateProcess).
"""
import contextlib
import io
import os
import time
import traceback
from pathlib import Path


def _cli_import(workspace: str, packet: str, version_id: str) -> dict:
    from ai.evaluation.xling import __main__ as cli
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["review-import", workspace, "--packet", packet, "--version-id", version_id])
    return {"code": code, "stdout": out.getvalue(), "stderr": err.getvalue()}


def race_import(workspace: str, packet: str, version_id: str, sync_point: str, barrier, results) -> None:
    """sync_point: 'claim'  - both processes wait at the barrier immediately before claiming the successor slot
                              (both have read the same head and sealed their version: the claims collide);
                   'start'  - both wait at the barrier before reading the head (an unconstrained CLI race)."""
    report = {"version_id": version_id, "pid": os.getpid()}
    try:
        from ai.evaluation.xling import __main__ as cli, review_ops
        if sync_point == "claim":
            real_claim = review_ops._claim

            def synchronised_claim(*args, **kwargs):
                barrier.wait(timeout=120)
                return real_claim(*args, **kwargs)
            review_ops._claim = synchronised_claim
        elif sync_point == "start":
            real_import = cli.import_into_workspace

            def synchronised_import(*args, **kwargs):
                barrier.wait(timeout=120)
                return real_import(*args, **kwargs)
            cli.import_into_workspace = synchronised_import
        else:
            raise ValueError(sync_point)
        report.update(_cli_import(workspace, packet, version_id))
    except BaseException:                                                  # reported to the parent, never swallowed
        report.update(code="exception", stdout="", stderr=traceback.format_exc())
    results.put(report)


def plain_import(workspace: str, packet: str, version_id: str, results) -> None:
    """The CLI import with no hook at all (used for recovery after a terminated process)."""
    report = {"version_id": version_id, "pid": os.getpid()}
    try:
        report.update(_cli_import(workspace, packet, version_id))
    except BaseException:
        report.update(code="exception", stdout="", stderr=traceback.format_exc())
    results.put(report)


def _halt(reached) -> None:
    reached.set()
    while True:                                                           # the parent terminates this process here
        time.sleep(1)


def _half_write_then_halt(path, data: bytes, reached) -> None:
    with open(path, "xb") as handle:
        handle.write(data[: len(data) // 2])
        handle.flush()
        os.fsync(handle.fileno())
        _halt(reached)


def crash_import(workspace: str, packet: str, version_id: str, point: str, reached) -> None:
    """Run the CLI import and stop at `point` until the parent terminates this process:
       'mid-version-write' - half of the new version's dataset.json is on disk (before the seal);
       'before-claim'      - the new version is written and sealed, the successor slot is not yet claimed;
       'mid-claim-write'   - a ledger file of the claim has been created and is half written;
       'after-claim'       - the claim has completed (the process dies before reporting success)."""
    from ai.evaluation.xling import review_ops, review_workflow
    if point == "mid-version-write":
        real = review_workflow.write_new_bytes

        def hook(path, data):
            if Path(path).name == "dataset.json" and Path(path).parent.name == version_id:
                _half_write_then_halt(path, data, reached)
            return real(path, data)
        review_workflow.write_new_bytes = hook
    elif point == "before-claim":
        review_ops._claim = lambda *a, **k: _halt(reached)
    elif point == "mid-claim-write":
        real = review_ops.write_new_bytes

        def hook(path, data):
            if "ledger" in Path(path).parts:
                _half_write_then_halt(path, data, reached)
            return real(path, data)
        review_ops.write_new_bytes = hook
    elif point == "after-claim":
        real_claim = review_ops._claim

        def hook(*args, **kwargs):
            real_claim(*args, **kwargs)
            _halt(reached)
        review_ops._claim = hook
    else:
        raise ValueError(point)
    _cli_import(workspace, packet, version_id)

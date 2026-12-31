"""Stage 8.4: a write failure at ANY step of an import (disk full mid-file, or a file system without hard links) never
advances the workspace, never changes an existing file, leaves the attempt visible as incomplete / orphan, and is
recoverable by a retry with a new version id. In-process fault injection, so it runs on every platform; the real
process-termination and cross-process evidence (Windows / NTFS) is test_review_concurrency.py."""
import errno
from collections import Counter
from pathlib import Path

import pytest

from ai.evaluation.xling import artifacts, review_ops, review_workflow
from ai.evaluation.xling.review_ops import head, import_into_workspace, workspace_status
from ai.evaluation.xling.tests.test_review_ops import P104, assert_prior_files_untouched, snapshot, ws  # noqa: F401
from ai.evaluation.xling.tests.test_review_workflow import IMPORTED, export, gold_row, v1  # noqa: F401


def _disk_full_on(module, predicate, monkeypatch):
    """The matching write creates its file, writes half of the bytes and then fails as on a full disk."""
    real = module.write_new_bytes

    def write(path, data):
        if predicate(Path(path)):
            with open(path, "xb") as handle:
                handle.write(data[: len(data) // 2])
            raise OSError(errno.ENOSPC, "No space left on device (simulated)")
        return real(path, data)
    monkeypatch.setattr(module, "write_new_bytes", write)


def _no_hard_links(monkeypatch):
    def link(src, dst):
        raise OSError(errno.EOPNOTSUPP, "hard links are not supported on this volume (simulated)")
    monkeypatch.setattr(artifacts.os, "link", link)


FAULTS = {
    "dataset.json": lambda mp: _disk_full_on(review_workflow, lambda p: p.name == "dataset.json", mp),
    "import_record.json": lambda mp: _disk_full_on(review_workflow, lambda p: p.name == "import_record.json", mp),
    "returned packet file": lambda mp: _disk_full_on(review_workflow, lambda p: p.parent.name == "packet", mp),
    "COMPLETE.json seal": lambda mp: _disk_full_on(review_ops, lambda p: p.name == "COMPLETE.json", mp),
    "claim record": lambda mp: _disk_full_on(review_ops, lambda p: p.parent.name == "claims", mp),
    "hard-link publication": _no_hard_links,
}
LEFT_AS = {"claim record": "orphan", "hard-link publication": "orphan"}          # sealed before the claim


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_a_write_failure_at_any_step_never_advances_the_workspace(fault, v1, corpus, ws, tmp_path, monkeypatch):
    packet = export(v1, tmp_path, name="p1")
    gold_row(packet, *P104, "TST-04")
    before, packet_before = snapshot(ws), snapshot(packet)
    with monkeypatch.context() as mp:
        FAULTS[fault](mp)
        with pytest.raises(OSError):
            import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    status = workspace_status(ws)
    assert status["head_version"] == "BASE" and status["integrity_problems"] == []
    assert list((ws / "ledger" / "children").iterdir()) == []              # no successor, partial or complete
    expected = LEFT_AS.get(fault, "incomplete")
    assert status[f"{expected}_versions"] == ["V-1"], status
    assert_prior_files_untouched(before, snapshot(ws))
    assert head(ws, corpus).sha256 == v1.sha256

    retry_before = snapshot(ws)
    import_into_workspace(ws, corpus, packet, "V-2", IMPORTED)             # recovery: same packet, NEW version id
    status = workspace_status(ws)
    assert [e["version_id"] for e in status["chain"]] == ["BASE", "V-2"] and status["integrity_problems"] == []
    assert status[f"{expected}_versions"] == ["V-1"]                       # the failed attempt stays visible
    assert_prior_files_untouched(retry_before, snapshot(ws))
    assert Counter(e["packet_manifest_sha256"] for e in review_ops._chain(ws)[1:]).most_common(1)[0][1] == 1
    assert snapshot(packet) == packet_before

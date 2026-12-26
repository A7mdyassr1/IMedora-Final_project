"""Stage 8.4: what reviewers' spreadsheets can do to a returned packet - encodings, separators, invisible direction
marks, line breaks, length limits, unusual whitespace and Arabic-Indic digits. Every refusal must say how to fix it
and leave the workspace byte-identical; valid Arabic text must survive exactly. TST-xx aliases, temp dirs only."""
import csv
import io
import json
import re

import pytest

from ai.evaluation.xling.review_ops import WorkspaceError, head, import_into_workspace, merge_packets
from ai.evaluation.xling.review_workflow import ReviewWorkflowError
from ai.evaluation.xling.tests.test_review_ops import snapshot, ws  # noqa: F401  (ws is a fixture)
from ai.evaluation.xling.tests.test_review_workflow import IMPORTED, export, v1, validate_row  # noqa: F401

P18_EVIDENCE = "sops-medical-equipment-maintenance-programme-overview p36"
P18_AR = "كم النسبة المستهدفة لإنجاز الصيانة الوقائية المجدولة؟ وهل لازم تكون أعلى للأجهزة اللي أولويتها عالية؟"


def _p18_packet(v1, tmp_path, name, final_text=None):
    packet = export(v1, tmp_path, name=name)
    validate_row(packet, "P18-AR", "TST-02", evidence=P18_EVIDENCE, final_text=final_text)
    return packet


def _refused(ws, corpus, packet, match, error=ReviewWorkflowError):
    before = snapshot(ws)
    with pytest.raises(error, match=match):
        import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    assert snapshot(ws) == before                                           # nothing written, nothing advanced


def _resave(packet, encoding="utf-8", delimiter=","):
    path = packet / "query_validation.csv"
    rows = list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8-sig"))))
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\r\n").writerows(rows)
    path.write_bytes(buf.getvalue().encode(encoding, errors="replace"))


def test_an_ansi_windows_1256_save_is_refused_with_guidance(v1, corpus, ws, tmp_path):
    packet = _p18_packet(v1, tmp_path, "ansi")
    _resave(packet, encoding="cp1256")                  # what "CSV (Comma delimited)" produces on Arabic Windows
    _refused(ws, corpus, packet, r"query_validation.csv: not UTF-8 text .* save it again as 'CSV UTF-8'")
    copy = _p18_packet(v1, tmp_path, "utf8-copy")
    with pytest.raises(WorkspaceError, match="not UTF-8 text"):
        merge_packets([packet, copy], tmp_path / "merged")
    assert not (tmp_path / "merged").exists()


def test_a_semicolon_separated_save_is_refused_with_guidance(v1, corpus, ws, tmp_path):
    packet = _p18_packet(v1, tmp_path, "semi")
    _resave(packet, delimiter=";")                                          # regional list separator
    _refused(ws, corpus, packet, "saved with ';' as the separator; save it again as 'CSV UTF-8")


@pytest.mark.parametrize("hidden,code", [("\u202e", "U+202E"),           # RIGHT-TO-LEFT OVERRIDE (display reordering)
                                         ("\u200f", "U+200F"),           # RIGHT-TO-LEFT MARK
                                         ("\u200b", "U+200B"),           # ZERO WIDTH SPACE
                                         ("\n", "U+000A")])              # line break inside the cell
def test_invisible_direction_and_control_characters_are_refused(v1, corpus, ws, tmp_path, hidden, code):
    text = P18_AR[:20] + hidden + P18_AR[20:]
    _refused(ws, corpus, _p18_packet(v1, tmp_path, "hidden", text),
             re.escape(f"invisible control or direction characters ({code}); retype"))


def test_text_over_the_schema_limit_is_refused(v1, corpus, ws, tmp_path):
    _refused(ws, corpus, _p18_packet(v1, tmp_path, "long", (P18_AR + " ") * 40), "at most 4000 characters")


def test_whitespace_only_text_is_refused(v1, corpus, ws, tmp_path):
    _refused(ws, corpus, _p18_packet(v1, tmp_path, "blank", " \u00a0\t "), "final_query_text is empty")


def test_arabic_text_with_arabic_indic_digits_survives_exactly(v1, corpus, ws, tmp_path):
    text = ("ما النسبة المستهدفة لإنجاز الصيانة الوقائية المجدولة: هل تكفي ٩٠٪ "
            "أم يلزم أكثر من ٩٥٪ للأجهزة الأعلى أولوية؟")
    packet = _p18_packet(v1, tmp_path, "digits", "\u00a0 " + text + "  ")   # surrounding whitespace only is trimmed
    _resave(packet)                                                         # spreadsheet re-save, UTF-8 without BOM
    import_into_workspace(ws, corpus, packet, "V-1", IMPORTED)
    p18 = next(t for t in head(ws, corpus).dataset.topics if t.topic_id == "P18")
    assert p18.queries.AR.text == text and "٩٠٪" in p18.queries.AR.text
    assert p18.queries.AR.ai_draft.text == P18_AR                           # the AI draft is preserved verbatim
    stored = json.loads((ws / "versions" / "V-1" / "dataset.json").read_bytes())
    assert next(t for t in stored["topics"] if t["topic_id"] == "P18")["queries"]["AR"]["text"] == text

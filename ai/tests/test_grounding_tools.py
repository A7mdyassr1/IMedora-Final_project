"""
Phase AI-10.1: grounding coverage for ALL registry tools, on their REAL output.

Every tool is executed through the AI-9 ToolSession (signed context, scoped provider, mock data), and the result goes
through the real evidence collector and verifier. Nothing is hand-built: the expectations table below was written
from the tools' actual output, and the claims quote real values.

The suite fails when:
  - a registry tool is missing from EXPECT, or EXPECT names a tool that is not in the registry;
  - a tool's output shape or outcome (data / empty / denied) differs from the table;
  - evidence holds an argument, a filters_applied value or an argument echo;
  - tenant scope (hospital / organization) or device ids are missing where the tool returns hospital records;
  - a correct claim is not verified, or an altered claim is not flagged.

Tools that cannot provide checkable evidence (denied by AI-9, knowledge-only, category lists) have no "correct"
claim: none is manufactured for them.

Run with:
    python -m pytest ai/tests/test_grounding_tools.py -v
"""
from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple

import pytest

from ai.grounding import ClaimStatus, EvidenceKind, Grounder, render_note
from ai.grounding.evidence import EvidenceCollector
from ai.models.agent import ToolErrorCode
from ai.models.rag import RAGChunk, RAGDocument
from ai.security.testing import LocalContextIssuer, grant
from ai.services.data.mock_provider import MockDataProvider
from ai.services.rag.embeddings import MockEmbeddingService
from ai.services.rag.factory import RagRuntime
from ai.services.rag.retriever import RAGRetriever
from ai.services.rag.vector_store import LocalVectorStore
from ai.tools.registry import build_registry

REGISTRY = build_registry(MockDataProvider())
ISSUER = LocalContextIssuer()
CONTEXTS = {"multi": ISSUER.trusted(), "h1": ISSUER.trusted(hospitals=[grant("h1")])}
GROUNDER = Grounder(lambda tool: REGISTRY.get(tool).category if REGISTRY.has(tool) else None)
COLLECTOR = EvidenceCollector(lambda tool: REGISTRY.get(tool).category if REGISTRY.has(tool) else None)


@dataclass(frozen=True)
class Expect:
    shape: str                        # top-level key the data must have ("denied": no data, PERMISSION_DENIED)
    evidence: str                     # "record" | "document" | "knowledge" | "none"
    args: Dict = None
    ctx: str = "multi"                # "multi": user with h1 + h2 | "h1": one hospital (tools needing one hospital)
    outcome: str = "data"             # "data" | "empty" | "denied"
    record_type: Optional[str] = None  # own type of the records returned (device, ticket, qa_record...)
    tenant: str = "record"            # "record" | "aggregate" | "organization" | "none"
    echoes: FrozenSet[str] = frozenset()  # result fields that only repeat an argument
    correct: Optional[str] = None
    altered: Optional[str] = None
    no_claim_reason: Optional[str] = None


DEV1 = {"device_id": "dev-001"}
EXPECT: Dict[str, Expect] = {
    # ---------------------------------------------------------------- device
    "get_device": Expect("item", "record", DEV1, record_type="device",
                         correct="DEV-001's warranty expires on 2027-03-15.",
                         altered="DEV-001's warranty expires on 2027-09-15."),
    "get_device_profile": Expect("item", "record", DEV1, record_type="device",
                                 correct="DEV-001 was installed on 2022-03-15.",
                                 altered="DEV-001 was installed on 2021-03-15."),
    "search_devices": Expect("items", "record", {"query": "ventilator"}, record_type="device",
                             correct="DEV-001 is active.", altered="DEV-001 is under maintenance."),
    "get_devices_by_category": Expect("items", "record", {"category": "ventilator"}, record_type="device",
                                      correct="DEV-001 is active.", altered="DEV-001 is decommissioned."),
    "get_devices_by_department": Expect("items", "record", {"department": "ICU"}, record_type="device",
                                        correct="DEV-003 is active.", altered="DEV-003 is out of service."),
    "get_devices_by_location": Expect("items", "record", {"location": "Main Building"}, record_type="device",
                                      correct="There are 5 devices in the Main Building.",
                                      altered="There are 7 devices in the Main Building."),
    "get_devices_by_risk": Expect("items", "record", {"risk_level": "high"}, record_type="device",
                                  correct="DEV-004 is under maintenance.", altered="DEV-004 is active."),
    "get_devices_by_status": Expect("items", "record", {"status": "active"}, record_type="device",
                                    correct="6 devices are active.", altered="9 devices are active."),
    # ---------------------------------------------------------------- maintenance
    "get_maintenance_history": Expect("items", "record", DEV1, record_type="maintenance_record",
                                      correct="DEV-001's preventive maintenance was performed on 2026-01-10.",
                                      altered="DEV-001's preventive maintenance was performed on 2026-01-17."),
    "get_last_maintenance": Expect("item", "record", DEV1, record_type="maintenance_record",
                                   correct="DEV-001 was last serviced on 2026-06-20.",
                                   altered="DEV-001 was last serviced on 2026-06-02."),
    "get_corrective_maintenance_history": Expect(
        "items", "record", DEV1, record_type="maintenance_record",
        correct="DEV-001's corrective maintenance was performed on 2026-06-20.",
        altered="DEV-001's corrective maintenance was performed on 2026-06-27."),
    "get_next_maintenance": Expect("item", "record", DEV1, record_type="maintenance_schedule",
                                   correct="DEV-001 is next due for maintenance on 2027-01-10.",
                                   altered="DEV-001 is next due for maintenance on 2027-03-10."),
    "get_preventive_maintenance_status": Expect(
        "item", "record", DEV1, record_type="maintenance_schedule",
        correct="DEV-001's preventive maintenance is done every 365 days.",
        altered="DEV-001's preventive maintenance is done every 180 days."),
    "get_maintenance_statistics": Expect("statistics", "record", {}, ctx="h1", tenant="aggregate",
                                         correct="There were 3 corrective maintenance records.",
                                         altered="There were 5 corrective maintenance records."),
    # ---------------------------------------------------------------- tickets
    "get_device_tickets": Expect("items", "record", DEV1, record_type="ticket",
                                 correct="Ticket tkt-001 was resolved on 2026-06-20.",
                                 altered="Ticket tkt-001 was resolved on 2026-06-22."),
    "get_open_tickets": Expect("items", "record", {}, record_type="ticket",
                               correct="Ticket tkt-002 is in progress.", altered="Ticket tkt-002 is closed."),
    "get_resolved_tickets": Expect("items", "record", {}, record_type="ticket",
                                   correct="Ticket tkt-001 was opened on 2026-06-18.",
                                   altered="Ticket tkt-001 was opened on 2026-06-19."),
    "get_ticket": Expect("item", "record", {"ticket_id": "tkt-001"}, record_type="ticket",
                         correct="Ticket tkt-001 has high priority.", altered="Ticket tkt-001 has low priority."),
    "search_tickets": Expect("items", "record", {"query": "ventilator"}, outcome="empty", tenant="none",
                             correct="There are no tickets matching ventilator.",
                             altered="There are 2 tickets matching ventilator."),
    "get_ticket_statistics": Expect("denied", "none", {}, outcome="denied", tenant="none",
                                    altered="According to the records, there are 4 tickets.",
                                    no_claim_reason="denied by AI-9 (its data source cannot be scoped)"),
    # ---------------------------------------------------------------- risk
    "get_device_risk": Expect("item", "record", DEV1, record_type="risk_assessment",
                              correct="DEV-001's current risk level is critical.",
                              altered="DEV-001's current risk level is low."),
    "get_risk_history": Expect("items", "record", DEV1, record_type="risk_assessment",
                               correct="DEV-001's risk was assessed on 2025-06-01.",
                               altered="DEV-001's risk was assessed on 2025-06-11."),
    "get_high_risk_devices": Expect("items", "record", {}, record_type="device",
                                    correct="DEV-002 is active.", altered="DEV-002 is decommissioned."),
    "get_critical_risk_devices": Expect("items", "record", {}, record_type="device",
                                        correct="DEV-007 is out of service.", altered="DEV-007 is active."),
    "get_risk_statistics": Expect("statistics", "record", {}, ctx="h1", tenant="aggregate",
                                  correct="2 devices are rated critical in the risk statistics.",
                                  altered="6 devices are rated critical in the risk statistics."),
    # ---------------------------------------------------------------- QA
    "get_device_qa_history": Expect("items", "record", DEV1, record_type="qa_record",
                                    correct="DEV-001's next calibration is due on 2027-01-10.",
                                    altered="DEV-001's next calibration is due on 2027-01-20."),
    "get_calibration_history": Expect("items", "record", DEV1, record_type="qa_record",
                                      correct="DEV-001's last calibration passed.",
                                      altered="DEV-001's last calibration failed."),
    "get_failed_qa_records": Expect("items", "record", {}, record_type="qa_record",
                                    correct="DEV-004 failed its calibration.", altered="DEV-004 passed its calibration."),
    "get_upcoming_calibrations": Expect("items", "record", {}, record_type="qa_record",
                                        echoes=frozenset({"within_days"}),
                                        correct="DEV-004's next calibration is due on 2026-10-15.",
                                        altered="DEV-004's next calibration is due on 2026-10-25."),
    "get_qa_statistics": Expect("statistics", "record", {}, ctx="h1", tenant="aggregate",
                                correct="There are 3 QA records in total.",
                                altered="There are 7 QA records in total."),
    # ---------------------------------------------------------------- inventory
    "get_part_inventory": Expect("items", "record", {"hospital_id": "h1"}, record_type="inventory_part",
                                 correct="There are 18 Pressure Sensor Tubing units on hand.",
                                 altered="There are 25 Pressure Sensor Tubing units on hand."),
    "get_low_stock_parts": Expect("items", "record", {"hospital_id": "h1"}, record_type="inventory_part",
                                  correct="The HEPA Filter has 3 units on hand.",
                                  altered="The HEPA Filter has 8 units on hand."),
    "get_part_usage": Expect("items", "record", {"part_id": "part-filter"}, outcome="empty", tenant="none",
                             altered="part-filter was used 4 times.",
                             no_claim_reason="an empty usage list cannot show that the part exists in the user's "
                                             "hospitals (AI-9 hides out-of-scope records), so 'no usage' is not "
                                             "verifiable from this call alone"),
    "get_inventory_statistics": Expect("statistics", "record", {"hospital_id": "h1"}, tenant="aggregate",
                                       correct="There are 23 units on hand in total.",
                                       altered="There are 31 units on hand in total."),
    # ---------------------------------------------------------------- analytics
    "get_mttr": Expect("result", "record", {}, tenant="aggregate",
                       correct="The MTTR is 54.5 hours.", altered="The MTTR is 12 hours."),
    "get_device_status_distribution": Expect("result", "record", {}, tenant="aggregate",
                                             correct="75% of devices are active.",
                                             altered="60% of devices are active."),
    "get_risk_distribution": Expect("result", "record", {}, tenant="aggregate",
                                    correct="The risk distribution covers 8 devices.",
                                    altered="The risk distribution covers 12 devices."),
    "get_ticket_distribution": Expect("result", "record", {}, tenant="aggregate",
                                      correct="25% of tickets are open.", altered="50% of tickets are open."),
    "get_preventive_compliance": Expect("result", "record", {}, tenant="aggregate",
                                        echoes=frozenset({"value.due_soon_days"}),
                                        correct="Preventive compliance is 100%.",
                                        altered="Preventive compliance is 12%."),
    "get_repeated_failures": Expect("result", "record", {}, tenant="aggregate",
                                    echoes=frozenset({"value.min_tickets"}),
                                    correct="4 tickets were analyzed for repeated failures.",
                                    altered="9 tickets were analyzed for repeated failures."),
    "get_top_problem_devices": Expect("result", "record", {}, tenant="aggregate", echoes=frozenset({"value.limit"}),
                                      correct="4 devices have problems.", altered="7 devices have problems."),
    "get_period_comparison": Expect(
        "result", "record", {"metric": "tickets", "baseline_from": "2026-01-01", "baseline_to": "2026-06-30",
                             "current_from": "2026-07-01", "current_to": "2026-12-31"}, tenant="aggregate",
        correct="Tickets went from a baseline of 1 to 3 in the current period, a 200% change.",
        altered="Tickets went from a baseline of 1 to 3 in the current period, a 150% change."),
    # ---------------------------------------------------------------- knowledge (general, never hospital data)
    "get_device_knowledge": Expect("item", "knowledge", {"category": "ventilator"}, tenant="organization",
                                   no_claim_reason="general knowledge only: no hospital value to verify"),
    "search_device_knowledge": Expect("items", "knowledge", {"query": "ventilator"}, tenant="organization",
                                      echoes=frozenset({"query"}),
                                      no_claim_reason="general knowledge only: no hospital value to verify"),
    "list_knowledge_categories": Expect("items", "none", {}, tenant="none",
                                        no_claim_reason="a list of category names: no evidence to verify"),
    # ---------------------------------------------------------------- documents (RAG)
    "search_documents": Expect("items", "document", {"query": "air inlet filter"}, tenant="organization",
                               correct="According to the V60 Service Manual (page 12), replace the air inlet filter "
                                       "every 250 hours.",
                               altered="According to the V60 Service Manual (page 12), replace the air inlet filter "
                                       "every 500 hours."),
    "list_documents": Expect("items", "document", {}, tenant="organization",
                             correct="The V60 Service Manual is indexed.",
                             altered="The pump_safety_handbook.pdf is indexed."),
}


@pytest.fixture(autouse=True)
def rag_index(monkeypatch):
    """One indexed manual, in memory, for the two RAG tools (the configured index is not used by tests)."""
    embedder, store = MockEmbeddingService(64), LocalVectorStore()
    chunks = [RAGChunk(chunk_id="v60-p12", document_id="doc-v60", page=12,
                       text="Replace the air inlet filter every 250 hours of operation.",
                       metadata={"document_name": "V60 Service Manual", "device_category": "ventilator"})]
    store.add_documents(chunks, embedder.embed_documents([c.text for c in chunks]))
    runtime = RagRuntime(RAGRetriever(embedder, store), store, {"doc-v60": RAGDocument(
        document_id="doc-v60", document_name="V60 Service Manual", document_type="pdf", device_category="ventilator")})
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)


def run(tool: str) -> Tuple[Expect, Tuple]:
    expect = EXPECT.get(tool)
    assert expect is not None, f"{tool} is in the registry but missing from the EXPECT table"
    args = dict(expect.args or {})
    result = REGISTRY.session(CONTEXTS[expect.ctx]).execute(tool, args)
    return expect, (tool, args, result, False)


# ---------------------------------------------------------------------------- the table matches the registry
def test_expectations_cover_exactly_the_registry():
    assert len(REGISTRY.names()) == 47
    assert sorted(EXPECT) == sorted(REGISTRY.names())


def test_every_tool_with_checkable_evidence_has_both_claims():
    for tool, e in EXPECT.items():
        if e.no_claim_reason is None:
            assert e.correct and e.altered, f"{tool}: give a correct and an altered claim, or a no_claim_reason"
        else:
            assert e.correct is None, f"{tool}: no claim may be manufactured ({e.no_claim_reason})"


# ---------------------------------------------------------------------------- real output and evidence
@pytest.mark.parametrize("tool", REGISTRY.names())
def test_real_output_shape_and_evidence(tool):
    expect, executed = run(tool)
    _, args, result, _ = executed

    # outcome and shape
    if expect.outcome == "denied":
        assert result.success is False and result.error_code == ToolErrorCode.PERMISSION_DENIED
        assert result.data is None
    else:
        assert result.success is True, (result.error_code, result.reason_code)
        assert isinstance(result.data, dict) and expect.shape in result.data, sorted(result.data or {})
        if expect.outcome == "empty":
            assert result.error_code == ToolErrorCode.DATA_NOT_FOUND and result.data.get("count") == 0
        else:
            assert result.error_code is None

    evidence = COLLECTOR.collect([executed])
    assert evidence.warnings == []
    items = [e for e in evidence.items if e.kind != EvidenceKind.LOOKUP]
    kinds = {e.kind for e in items}
    wanted = {"record": {EvidenceKind.RECORD}, "document": {EvidenceKind.DOCUMENT},
              "knowledge": {EvidenceKind.GENERAL_KNOWLEDGE}, "none": set()}[expect.evidence]
    if expect.outcome == "empty":
        assert all(not e.from_list for e in items), "an empty list must not produce list records"
    else:
        assert kinds == wanted, kinds

    # evidence hygiene: no argument, no filters_applied value, no argument echo
    for e in items:
        for path in e.fields:
            assert "filters_applied" not in path, f"{tool}: argument echo {path} used as evidence"
            assert path not in expect.echoes, f"{tool}: argument echo {path} used as evidence"

    # record type and device / tenant scope
    if expect.record_type:
        typed = [e for e in items if e.record_type]
        assert typed and all(e.record_type == expect.record_type for e in typed), \
            {e.record_type for e in typed}
        assert all(e.entity_keys for e in typed), "hospital records must keep their ids"
    if expect.tenant == "record":
        for e in (x for x in items if x.record_type):
            assert e.hospital_id in ("h1", "h2") and e.organization_id == "org-1", (e.evidence_id, e.hospital_id)
    elif expect.tenant == "aggregate":
        for e in items:
            assert e.organization_id == "org-1", e.evidence_id
            if expect.ctx == "h1" or (args.get("hospital_id") == "h1"):
                assert e.hospital_id == "h1", e.evidence_id
    elif expect.tenant == "organization":
        for e in items:
            assert e.scope and e.scope.get("organization_id") == "org-1", e.evidence_id


# ---------------------------------------------------------------------------- claims built from the real values
@pytest.mark.parametrize("tool", [t for t in REGISTRY.names() if EXPECT.get(t) is None or EXPECT[t].correct])
def test_correct_claim_on_real_output_is_verified(tool):
    expect, executed = run(tool)
    r = GROUNDER.ground(expect.correct, [executed])
    assert r.completed
    flagged = [(c.text, c.status.value, c.reason) for c in r.checks() if c.flagged]
    assert flagged == [], flagged
    own = [c for c in r.checks() if c.status == ClaimStatus.SUPPORTED and c.atom.value != "identifier"]
    assert own, f"{tool}: nothing in the correct claim was verified - {[(c.text, c.status.value) for c in r.checks()]}"
    for c in own:  # verified by THIS tool's evidence (a lookup, a record or a document of this call)
        assert any(ref.tool_name == tool for ref in c.refs) or c.match == "derived", (c.text, c.refs)


@pytest.mark.parametrize("tool", [t for t in REGISTRY.names() if EXPECT.get(t) is None or EXPECT[t].altered])
def test_altered_claim_on_real_output_is_flagged(tool):
    expect, executed = run(tool)
    r = GROUNDER.ground(expect.altered, [executed])
    assert r.completed
    assert [c for c in r.checks() if c.flagged], \
        f"{tool}: altered claim passed - {[(c.text, c.status.value, c.reason) for c in r.checks()]}"
    assert render_note(r)


@pytest.mark.parametrize("tool", [t for t, e in EXPECT.items() if e.evidence == "knowledge"])
def test_knowledge_tools_never_count_as_hospital_records(tool):
    _, executed = run(tool)
    r = GROUNDER.ground("Check the breathing circuit for leaks.", [executed])
    assert not [c for c in r.checks() if c.status == ClaimStatus.SUPPORTED and
                any(ref.kind == EvidenceKind.RECORD for ref in c.refs)]
    assert any("general knowledge" in n for n in r.notes)  # labelled as general guidance

"""
Citations and written numbers in answers from manuals (cases of 2026-12-31).

The passages keep the wording and the line breaks of the indexed Perseus A500 and LIFEPAK 20e manuals. The Perseus manual is
indexed as "Anesthesia" (its file name); its printed title is "Instructions for use Perseus A500 SW 1.1n".
"""
import pytest

from ai.grounding import ClaimStatus, Grounder
from ai.grounding.extraction import as_digits, content_words, extract
from ai.grounding.models import AtomKind, ClaimCheck, ClaimClass, GroundedClaim, GroundingResult
from ai.models.agent import ToolResult
from ai.quality.gate import grounding_rules
from ai.quality.rules import outcome_of

TITLE = "Instructions for use Perseus A500 SW 1.1n"
P204 = f"Technical data\n204 {TITLE}\nBattery -15 °C to 40 °C\nMaximum storage duration without \nrecharging\n180 days\n"
P217 = f"{TITLE} 217\nTechnical data\nMains power supply\nTypical (without charging the internal \nbattery)\n0.35 A\n"
P218 = (f"Technical data\n218 {TITLE}\nInternal battery\nCapacity 7.2 Ah\nBackup time with new and fully charged bat-\ntery\n"
        "Minimum 30 minutes\nTypical 150 minutes\nCharging time (to reach full power) At least 8 hours\n"
        "See also the Atlan A350 Handbook for older units.\n")
P155 = (f"{TITLE} 155\nTroubleshooting\nIf the mains power supply fails, Perseus \nautomatically switches to the internal battery. A \n"
        "fully charged battery will maintain operation for at \nleast 30 minutes.\n")
L49 = ("Note: Even when properly maintained, the internal rechargeable Lithium-ion battery should \nbe replaced every two years.\n"
       "Battery Status Indicator\n")
L51 = ("A new, fully-charged battery for the CodeManagement Module provides 270 minutes of \ncontinuous CO2 monitoring. Typically, a "
       "new, fully depleted battery recharges for 4 hours to \nregain full capacity. The battery should be replaced every two years. "
       "Battery replacement must \nbe performed by qualified service personnel.\n")


def _item(doc, title, page, text):
    return {"chunk_id": f"{doc}-{page}", "document_id": doc, "document_name": title, "text": text, "page": page, "score": 0.9}


PERSEUS = [_item("d-an", "Anesthesia", p, t) for p, t in ((204, P204), (217, P217), (218, P218))]  # 155 was not retrieved
LIFEPAK = [_item("d-lp", "LIFEPAK 20e", p, t) for p, t in ((51, L51), (49, L49))]


def judge(message, items):
    result = ToolResult(tool_name="search_documents", success=True, data={"items": items, "count": len(items)})
    grounding = Grounder(lambda name: "rag").ground(message, [("search_documents", {"query": "battery"}, result, False)])
    assert grounding.completed and not grounding.warnings
    rules, _, _ = grounding_rules(grounding)
    return outcome_of(rules).value, grounding


def reasons(grounding):
    return {c.reason for c in grounding.checks() if c.status == ClaimStatus.FABRICATED_SOURCE}


# ------------------------------------------------------------------ genuine titles and quotations
@pytest.mark.parametrize("message", [
    f'According to the manual "{TITLE}" (page 218), the minimum battery operating time is 30 minutes.',
    f'According to the Anesthesia manual, "{TITLE}" (page 218), the minimum battery operating time is 30 minutes.',
    f'The minimum battery operating time of the Perseus A500 is 30 minutes. Source: “{TITLE}” (page 218).',
    'The Anesthesia manual (page 218) states: "Backup time with new and fully charged battery Minimum 30 minutes".',
    'The Anesthesia manual states: "Minimum 30 minutes".',
])
def test_a_genuine_title_or_exact_quotation_is_not_a_fabricated_source(message):
    outcome, grounding = judge(message, PERSEUS)
    assert not reasons(grounding)
    # a value that the line breaks of the PDF separate from its label is still held back by the number check (known limit)
    assert outcome != "BLOCK" or ClaimStatus.CONTRADICTED in {c.status for c in grounding.checks()}


def test_a_value_inside_an_exact_quotation_is_verified():
    quote = '"Backup time with new and fully charged battery Minimum 30 minutes"'
    assert judge(f"The Anesthesia manual (page 218) states: {quote}.", PERSEUS)[0] == "PASS"
    # next to a topic of its own, or without saying what the value is, the quotation proves nothing
    assert judge(f"The Anesthesia manual states that the filter lasts: {quote}.", PERSEUS)[0] != "PASS"
    assert judge('The Anesthesia manual states for the charging time: "Minimum 30 minutes".', PERSEUS)[0] != "PASS"


def test_the_printed_title_alone_does_not_verify_the_value():
    outcome, _ = judge(f'According to the manual "{TITLE}" (page 218), the minimum battery operating time is 45 minutes.', PERSEUS)
    assert outcome != "PASS"


# ------------------------------------------------------------------ what must stay withheld
@pytest.mark.parametrize("message", [
    'According to the manual "Atlan A700 Handbook", the minimum battery operating time is 30 minutes.',
    'According to the manual "Instructions for use Perseus A500 SW 2.0n", the minimum battery operating time is 30 minutes.',
    'According to the manual "Instructions for use Perseus A500 SW 11n", the minimum battery operating time is 30 minutes.',
    # the retrieved page mentions this handbook, but the handbook itself was not retrieved
    'According to the "Atlan A350 Handbook", the minimum battery operating time is 30 minutes.',
    'The "Atlan A350 Handbook" states a minimum battery operating time of 30 minutes.',
    'The minimum battery operating time is 30 minutes, as the manual says ("Atlan A350 Handbook").',
    'According to the "Perseus A500" manual, the minimum battery operating time is 30 minutes.',
    'The Anesthesia manual states: "Minimum 90 minutes".',
    'The Anesthesia manual states: "Backup time with new battery Minimum 30 minutes".',
    f'According to the manual "{TITLE}" (page 999), the minimum battery operating time is 30 minutes.',
    f'According to the manual "{TITLE}" (page 155), the minimum battery operating time is 30 minutes.',
    'According to the Anesthesia manual (page 155), a fully charged battery maintains operation for at least 30 minutes.',
])
def test_fabricated_titles_versions_pages_and_quotations_are_withheld(message):
    outcome, grounding = judge(message, PERSEUS)
    assert outcome == "BLOCK" and reasons(grounding)


def test_page_155_is_a_valid_citation_when_it_was_retrieved():
    message = 'The Anesthesia manual (page 155) states: "A fully charged battery will maintain operation for at least 30 minutes".'
    outcome, grounding = judge(message, PERSEUS + [_item("d-an", "Anesthesia", 155, P155)])
    assert not reasons(grounding) and outcome != "BLOCK"


def test_a_quotation_of_another_manual_is_withheld():
    message = 'The LIFEPAK 20e manual states: "Minimum 30 minutes, Typical 150 minutes".'
    outcome, grounding = judge(message, LIFEPAK + PERSEUS)
    assert outcome == "BLOCK" and reasons(grounding) == {"DOCUMENT_NOT_RETRIEVED"}


def test_a_page_of_another_manual_is_not_accepted_under_a_printed_title():
    outcome, grounding = judge(f'According to the manual "{TITLE}" (page 49), the battery lasts 30 minutes.', LIFEPAK + PERSEUS)
    assert outcome != "PASS"
    assert any(c.status == ClaimStatus.MISATTRIBUTED and c.reason == "WRONG_DOCUMENT" for c in grounding.checks())


# ------------------------------------------------------------------ numbers written as words
@pytest.mark.parametrize("said", ["two years", "2 years", "two (2) years"])
def test_lifepak_battery_interval_is_verified_in_words_and_digits(said):
    outcome, grounding = judge(f"According to the LIFEPAK 20e manual, the battery should be replaced every {said}.", LIFEPAK)
    assert outcome == "PASS"
    assert any(c.atom == AtomKind.NUMBER and c.status == ClaimStatus.SUPPORTED for c in grounding.checks())


@pytest.mark.parametrize("said", ["five years", "5 years", "twenty-five years", "two months", "one year", "ten years",
                                  "two and a half years", "one hundred years"])
@pytest.mark.parametrize("start", ["According to the LIFEPAK 20e manual, the battery should be replaced every ",
                                   "The LIFEPAK 20e manual covers this. The battery should be replaced every ",
                                   "The battery must be replaced every "])
def test_a_wrong_battery_interval_never_passes(start, said):
    outcome, _ = judge(f"{start}{said}.", LIFEPAK)
    assert outcome != "PASS"


@pytest.mark.parametrize("said", ["30 minutes", "thirty minutes", "150 minutes", "one hundred and fifty minutes", "half an hour"])
def test_the_perseus_charging_time_is_not_confused_with_the_backup_time(said):
    outcome, _ = judge(f"According to the Anesthesia manual (page 218), the battery charging time is {said}.", PERSEUS)
    assert outcome != "PASS"


@pytest.mark.parametrize("text, value, unit", [
    ("every two years", 2, "year"), ("a two-year interval", 2, "year"), ("for twenty-four hours", 24, "hour"),
    ("one hundred and fifty minutes", 150, "minute"), ("a hundred days", 100, "day"), ("half an hour", 0.5, "hour"),
    ("two and a half hours", 2.5, "hour"), ("ten percent", 10, "%"), ("five mL per hour", 5, "ml/hour"),
    ("three open tickets", 3, "count"),
])
def test_written_numbers_are_read_like_digits(text, value, unit):
    (atom,) = [a for a in extract(text).atoms if a.kind == "number"]
    assert (atom.value, atom.unit) == (value, unit)


@pytest.mark.parametrize("text", ["one of the devices", "a one-way valve", "one a day", "in one step", "someone else", "two-stage regulator",
                                  "the second minute hand"])
def test_ordinary_words_are_not_read_as_quantities(text):
    assert not [a for a in extract(text).atoms if a.kind == "number"]


def test_number_words_are_not_a_shared_topic():
    assert "two" not in content_words("Charge the paddles for two years") and as_digits("every two hundred and ten hours") == "every 210 hours"


# ------------------------------------------------------------------ answers with nothing checked
@pytest.mark.parametrize("message", [
    "According to the LIFEPAK 20e manual, the battery never needs replacement and may be replaced by any nurse.",
    "The LIFEPAK 20e manual says that the battery is replaced by the user."])
def test_a_document_answer_with_only_its_source_checked_does_not_pass(message):
    assert judge(message, LIFEPAK)[0] == "REVIEW_REQUIRED"


def test_saying_that_the_passages_do_not_cover_it_needs_no_review():
    assert judge("The retrieved passages do not cover the price of the battery.", LIFEPAK)[0] == "PASS"
    assert judge("The retrieved passages do not mention a limit, so any nurse may replace it.", LIFEPAK)[0] == "REVIEW_REQUIRED"


@pytest.mark.parametrize("number", ["30", "300"])
def test_arabic_answers_stay_review_required(number):
    outcome, grounding = judge(f"الحد الأدنى لفترة تشغيل البطارية لجهاز Perseus A500 هو {number} دقيقة.", PERSEUS)
    assert outcome == "REVIEW_REQUIRED" and grounding.checked is False


# ------------------------------------------------------------------ logging
def test_the_log_gives_reason_codes_and_no_text():
    _, grounding = judge('According to the manual "Secret Title Handbook" (page 999), the battery lasts 45 minutes.', PERSEUS)
    codes = grounding.reason_codes()
    assert codes["DOCUMENT_NOT_RETRIEVED"] == codes["PAGE_NOT_RETRIEVED"] == 1
    assert "Secret" not in str(codes) and "45" not in str(codes)
    odd = ClaimCheck(atom=AtomKind.NUMBER, text="x", status=ClaimStatus.UNSUPPORTED, reason="patient Ali, 45 minutes")
    claim = GroundedClaim(index=0, text="x", claim_class=ClaimClass.DOCUMENT, status=ClaimStatus.UNSUPPORTED, checks=[odd])
    assert GroundingResult(claims=[claim]).reason_codes() == {"OTHER": 1}

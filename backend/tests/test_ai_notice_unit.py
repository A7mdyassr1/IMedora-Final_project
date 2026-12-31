"""The one notice of an AI answer (app/services/ai_notice.py), for apps that show only `text`. The web and mobile apps
follow the same rule: frontend/tests/answerNotice.test.mjs and mobile/test/ai_presentation_test.dart."""
import itertools

import pytest

from app.schemas.ai import VERIFICATION_MISSING, AiVerification
from app.services.ai_client import AiServiceReply
from app.services.ai_notice import NOTICES, notice_of, with_notice

AR, EN = "ما حالة الجهاز؟", "What is the status?"


def _reply(outcome="PASS", checked=True, answer_type="hospital_records", source="structured_data", reason=None):
    return AiServiceReply(message="TEXT", source_type=source, data_available=True, follow_ups=[], answer_type=answer_type,
                          verification=AiVerification(outcome=outcome, checked=checked, rule_ids=(), checks_evaluated=1,
                                                      policy_version="qvl-1.1", reason_code=reason))


@pytest.mark.parametrize("reply, key", [
    (_reply(), "verified"),
    (_reply("REVIEW_REQUIRED"), "review"),
    (_reply(checked=False), "review"),                                  # a PASS nobody checked
    (_reply(reason="NO_CHECKABLE_CLAIMS"), "review"),                   # nothing in it could be checked
    (_reply(source="mixed"), "review"),                                 # general knowledge beside the records
    (_reply(answer_type="documents", source="rag_document"), "documents"),
    (_reply("REVIEW_REQUIRED", answer_type="documents"), "documents_review"),
    (_reply(answer_type="general_knowledge"), "general"),
    (_reply("REVIEW_REQUIRED", answer_type="general_knowledge"), "general"),
    (_reply("BLOCK"), ""), (_reply("BLOCK", answer_type="general_knowledge"), ""),
])
def test_which_notice_an_answer_gets(reply, key):
    assert notice_of(reply) == key


def test_only_a_checked_pass_from_records_is_ever_called_verified():
    combinations = itertools.product(("PASS", "REVIEW_REQUIRED", "BLOCK"), (True, False),
                                     ("hospital_records", "documents", "general_knowledge"),
                                     ("structured_data", "general_knowledge", "rag_document", "mixed", "unavailable"),
                                     (None, "NO_CHECKABLE_CLAIMS"))
    for outcome, checked, kind, source, reason in combinations:
        if notice_of(_reply(outcome, checked, kind, source, reason)) == "verified":
            assert (outcome, checked, kind, reason) == ("PASS", True, "hospital_records", None) and source != "mixed"


def test_a_missing_verification_is_marked_as_not_verified():
    assert notice_of(_reply().model_copy(update={"verification": VERIFICATION_MISSING})) == "review"


@pytest.mark.parametrize("question, language", [(AR, 0), (EN, 1)])
def test_exactly_one_notice_in_the_language_of_the_question(question, language):
    text = with_notice(_reply("REVIEW_REQUIRED"), question)
    assert text == f"TEXT\n\n{NOTICES['review'][language]}"
    assert sum(words in text for pair in NOTICES.values() for words in pair) == 1
    assert with_notice(_reply("BLOCK"), question) == "TEXT"             # the fixed text is the notice

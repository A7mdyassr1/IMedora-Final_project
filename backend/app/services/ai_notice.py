"""The one notice of an AI answer, for an app that does not show it itself (no `structured_notice` in its request).

The same rule and words as the web app (frontend/src/features/ai-assistant/answerNotice.ts) and the mobile app: only an
answer from hospital records that passed the claim-by-claim check is called verified. Everything else is not."""
import re

from app.services.ai_client import AiServiceReply

_ARABIC = re.compile("[\u0600-\u06FF]")
NOTICES = {
    "verified": ("تم التحقق من سجلات IMedora", "Verified against IMedora records"),
    "review": ("لم يتم التحقق من هذا الرد، راجع السجل قبل الاعتماد عليه",
               "This answer has not been verified. Check the record before relying on it"),
    "documents": ("من الوثائق المرجعية", "From the reference documents"),
    "documents_review": ("لم يتم التحقق من هذا الرد، راجع الوثيقة قبل الاعتماد عليه",
                         "This answer has not been verified. Check the document before relying on it"),
    "general": ("معلومات عامة، وليست من سجلات المستشفى", "General information, not from the hospital's records"),
}


def notice_of(reply: AiServiceReply) -> str:
    """A key of NOTICES, or "" for a withheld answer: its text is the notice."""
    v = reply.verification
    if v.outcome == "BLOCK":
        return ""
    if reply.answer_type == "general_knowledge":
        return "general"
    # NO_CHECKABLE_CLAIMS: it passed because there was nothing to check, so nothing was verified.
    passed = v.outcome == "PASS" and v.checked and v.reason_code != "NO_CHECKABLE_CLAIMS" and reply.source_type != "mixed"
    if reply.answer_type == "documents":
        return "documents" if passed else "documents_review"
    return "verified" if passed else "review"


def with_notice(reply: AiServiceReply, question: str) -> str:
    key = notice_of(reply)
    return f"{reply.message}\n\n{NOTICES[key][0 if _ARABIC.search(question) else 1]}" if key else reply.message

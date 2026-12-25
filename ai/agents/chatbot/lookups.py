"""
Two record lookups that are decided in code, not by the model.

1. Device codes. The tools that read one device take its internal id. When the model passes the code people use
   (DEMO-MON-02), the agent first finds the device with the ordinary `search_devices` tool, under the user's own
   permissions, and uses the id of the ONE device in scope with exactly that code. No match, several matches or a search
   that may have been cut short: the lookup is not made, and the reply says that it could not be completed.

2. Tickets. "There are no open tickets" needs a ticket lookup that covers it. `ticket_question` recognises a question
   about ticket records, so that the lookup is made even when the model does not choose it. `denies_tickets` recognises a
   reply that says there are none, in English and Arabic: the fact check (ai/grounding/) reads English only.

This module only decides and words the fixed messages; every lookup goes through the ToolSession (permission, scope,
validation, logging). The patterns are conservative wording checks, not language understanding.
"""
import re
from typing import Any, Mapping, Optional, Sequence

from ai.agents.chatbot.routing import _ar, normalise_arabic
from ai.grounding.grounder import detect_language
from ai.models.agent import ToolErrorCode, ToolResult

# ---- device codes ------------------------------------------------------------------------------------------
DEVICE_NOT_RESOLVED = "DEVICE_NOT_RESOLVED"  # ToolResult.reason_code
DEVICE_SEARCH_LIMIT = 100                    # the most `search_devices` accepts
_CODE_LIKE = re.compile(r"(?=\S*\d)\S+")

_NOT_ONE = ("I could not complete the lookup for device code {code}: {why}. This does not show whether the device or its "
            "records exist. Please check the code in IMedora and ask again.")
_NOT_ONE_AR = ("تعذر إكمال البحث عن الجهاز ذي الرمز {code}: {why}. لا يوضح ذلك ما إذا كان الجهاز أو سجلاته موجودة. "
               "يرجى التحقق من الرمز في IMedora ثم إعادة السؤال.")
_WHY = {
    "none": ("no device you can access was found with exactly this code",
             "لم يعثر على جهاز بهذا الرمز بالضبط ضمن الأجهزة المتاحة لك"),
    "several": ("more than one device you can access has this code", "يوجد أكثر من جهاز متاح لك بهذا الرمز"),
    "cut": ("the device search returned too many results to be certain", "أعاد البحث عن الأجهزة نتائج كثيرة لا تسمح بالتأكد"),
}


def match_device_code(code: str, search: ToolResult) -> tuple:
    """(device id, None) for the one device with exactly this code (letter case ignored), else (None, why not)."""
    items = [i for i in (search.data or {}).get("items") or [] if isinstance(i, Mapping)]
    wanted = code.strip().casefold()
    ids = {i["device_id"] for i in items
           if str(i.get("device_code") or "").strip().casefold() == wanted and i.get("device_id")}
    if len(ids) > 1:
        return None, "several"
    if len(items) >= DEVICE_SEARCH_LIMIT:
        return None, "cut"  # another device with this code may be among those that were not returned
    return (ids.pop(), None) if ids else (None, "none")


def with_device_code(result: ToolResult, device_id: str, search: ToolResult) -> ToolResult:
    """The result with the recorded device code on each record of that device that has only its id, so that the answer
    and the fact check can name the device the way people do."""
    data = result.data
    if not result.success or not isinstance(data, Mapping):
        return result
    code = next(i["device_code"] for i in search.data["items"] if i.get("device_id") == device_id)

    def named(record: Any) -> Any:
        if isinstance(record, Mapping) and record.get("device_id") == device_id and not record.get("device_code"):
            return {**record, "device_code": code}
        return record

    update = {**data}
    if isinstance(data.get("items"), list):
        update["items"] = [named(i) for i in data["items"]]
    if data.get("item"):
        update["item"] = named(data["item"])
    return result.model_copy(update={"data": update})


def unresolved_device(tool: str, code: str, why: str) -> ToolResult:
    """A failure, never an empty result: nothing was looked up for this device."""
    return ToolResult(tool_name=tool, success=False, error=_NOT_ONE.format(code=code, why=_WHY[why][0]),
                      error_code=ToolErrorCode.INVALID_INPUT, reason_code=DEVICE_NOT_RESOLVED, data={"why": why})


def unresolved_message(unresolved: Mapping[str, str], question: str) -> str:
    """`unresolved`: device code -> why. In the language of the question."""
    arabic = detect_language(question) != "en"
    text = _NOT_ONE_AR if arabic else _NOT_ONE
    return "\n".join(text.format(code=code, why=_WHY[why][arabic]) for code, why in unresolved.items())


def looks_like_code(value: Any) -> bool:
    return isinstance(value, str) and _CODE_LIKE.fullmatch(value.strip()) is not None


# ---- tickets -----------------------------------------------------------------------------------------------
TICKET_TOOLS = frozenset({"search_tickets", "get_ticket", "get_device_tickets", "get_open_tickets",
                          "get_resolved_tickets", "get_ticket_statistics", "get_ticket_distribution"})
OPEN_TICKETS, RESOLVED_TICKETS = "get_open_tickets", "get_resolved_tickets"

TICKETS_NOT_PERMITTED = (
    "I can't look up maintenance tickets for your account, so I can't say whether there are any. Please check the "
    "Maintenance tickets page in IMedora.")
TICKETS_NOT_PERMITTED_AR = (
    "لا يمكنني البحث في بلاغات الصيانة من خلال حسابك، لذلك لا أستطيع تأكيد وجود بلاغات أو عدم وجودها. "
    "يرجى مراجعة صفحة «طلبات الصيانة» في IMedora.")
TICKETS_NOT_COMPLETE = (
    "I could not complete a ticket lookup that covers this question, so I can't say whether there are any such tickets. "
    "Please check the Maintenance tickets page in IMedora.")
TICKETS_NOT_COMPLETE_AR = (
    "تعذر إكمال بحث في بلاغات الصيانة يغطي هذا السؤال، لذلك لا أستطيع تأكيد وجود مثل هذه البلاغات أو عدم وجودها. "
    "يرجى مراجعة صفحة «طلبات الصيانة» في IMedora.")
TICKETS_FOUND = "Open maintenance tickets: {count}."
TICKETS_FOUND_AR = "عدد بلاغات الصيانة المفتوحة: {count}."
TICKETS_MORE = "The rest are on the Maintenance tickets page in IMedora."
TICKETS_MORE_AR = "بقية البلاغات في صفحة «طلبات الصيانة» في IMedora."
MAX_LISTED_TICKETS = 10
_PRIORITY_AR = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية", "critical": "حرجة"}

_EN_TICKETS = r"(?:tickets?|work orders?|(?:service|maintenance|repair) requests?|fault reports?)"
_EN_NOUN = re.compile(rf"\b{_EN_TICKETS}\b")
_EN_RECORDS = re.compile(
    r"\b(?:open|opened|unresolved|pending|outstanding|unassigned|active|current|currently|resolved|closed|recent|latest|"
    r"are there|is there|any|how many|number of|count|list|show|give me|do we have|do i have|have we|which|"
    r"what (?:are|is) the|what)\b")
_EN_HOW_TO = re.compile(
    r"\bhow (?:do|can|could|should|would|to|is|are)\b|\bshould\b|\b(?:create|raise|submit|file|log|write)\b"
    rf"|\bopen an?\b|\bwhat (?:is|are) (?:an? )?{_EN_TICKETS}\s*\??$|\bwhat does\b|\bmeans?\b")
_EN_RESOLVED = re.compile(r"\b(?:resolved|closed|completed)\b")
_EN_OPEN = re.compile(r"\b(?:open|unresolved|pending|outstanding|active)\b")

_AR_TICKETS = (_ar("بلاغ|بلاغات|تذكره|تذاكر", suffix="(?:ات|ان|ين|ه|ها|هم)?") + "|"
               + _ar("طلب|طلبات", suffix="") + r"\s+(?:ال)?(?:صيانه|اصلاح)(?!\w)")
_AR_NOUN = re.compile(_AR_TICKETS)
_AR_RECORDS = re.compile(
    r"(?<!\w)(?:و|ف)?(?:هل|كم|عدد|ما|ماهي|اي|ايه|اعرض|اعطني|اذكر|قائمه|اظهر|وريني|فيه|في|هناك|عندنا|لدينا)(?!\w)"
    "|(?:مفتوح|معلق|حالي|محلول|مغلق|جاري|اخر|احدث)")
_AR_HOW_TO = re.compile(r"(?<!\w)(?:و|ف)?(?:كيف|كيفيه|ازاي|طريقه|خطوات|يجب|ينبغي)(?!\w)"
                        r"|(?<!\w)(?:انشاء|انشئ|تقديم|ارفع|رفع|تسجيل|معني)(?!\w)|(?<!\w)ما\s+(?:هو|هي)\s+(?:ال)?(?:بلاغ|تذكره)(?!\w)")
_AR_RESOLVED = re.compile("(?:مغلق|مكتمل|(?<!غير )(?<!غير ال)محلول)")
_AR_OPEN = re.compile("مفتوح|معلق|غير (?:ال)?محلول")


def ticket_question(question: str) -> Optional[str]:
    """The lookup a question about ticket RECORDS needs (OPEN_TICKETS / RESOLVED_TICKETS), or None: not about tickets,
    or about how to use them ("How do I raise a ticket?")."""
    text = question.casefold()
    if _EN_NOUN.search(text) and _EN_RECORDS.search(text) and not _EN_HOW_TO.search(text):
        return RESOLVED_TICKETS if _EN_RESOLVED.search(text) and not _EN_OPEN.search(text) else OPEN_TICKETS
    text = normalise_arabic(question)
    if _AR_NOUN.search(text) and _AR_RECORDS.search(text) and not _AR_HOW_TO.search(text):
        return RESOLVED_TICKETS if _AR_RESOLVED.search(text) and not _AR_OPEN.search(text) else OPEN_TICKETS
    return None


# ---- other records a role may not read ---------------------------------------------------------------------
# Without a lookup the model writes "no such part was found", which is not what happened. Words only: which tools a user
# may use is decided by the registry.
STOCK_TOOLS = frozenset({"get_part_inventory", "get_low_stock_parts", "get_part_usage"})
DEVICE_RECORD_TOOLS = frozenset({"search_devices", "get_device", "get_next_maintenance", "get_maintenance_history"})
RECORDS_NOT_PERMITTED = {
    STOCK_TOOLS: (
        "I can't look up spare parts or stock for your account, so I can't say what is available. Please check "
        "the Inventory page in IMedora or ask the biomedical engineering team.",
        "لا يمكنني البحث في قطع الغيار والمخزون من خلال حسابك، لذلك لا أستطيع تأكيد المتاح منها. "
        "يرجى مراجعة صفحة المخزون في IMedora أو الرجوع إلى فريق الهندسة الطبية."),
    DEVICE_RECORD_TOOLS: (
        "I can't look up device or maintenance records for your account, so I can't answer from them. Please open the "
        "device in IMedora or ask the biomedical engineering team.",
        "لا يمكنني البحث في سجلات الأجهزة والصيانة من خلال حسابك، لذلك لا أستطيع الإجابة منها. "
        "يرجى فتح صفحة الجهاز في IMedora أو الرجوع إلى فريق الهندسة الطبية."),
}
_EN_STOCK = re.compile(r"\b(?:in stock|out of stock|low stock|stock (?:level|quantity)|inventory|spare parts?)\b")
_AR_STOCK = re.compile(_ar("مخزون|مخزن", suffix="") + r"|(?<!\w)(?:و|ف|ب|ل)?(?:ال)?قطع(?:ه)?\s+(?:ال)?غيار(?!\w)")
_DEVICE_CODE = re.compile(r"(?<![\w-])[a-z][a-z0-9]*(?:-[a-z0-9]+)*-\d+(?![\w-])", re.I)
_EN_DEVICE_RECORD = re.compile(r"\b(?:maintenance|serviced?|calibrat\w+|warranty|status|location|located|due)\b")
_AR_DEVICE_RECORD = re.compile(_ar("صيانه|صيانات|معايره|ضمان|حاله|موقع|مكان", suffix=""))


def records_question(question: str) -> Optional[frozenset]:
    """The kind of records a question asks for (a key of RECORDS_NOT_PERMITTED), or None. Tickets: ticket_question."""
    english, arabic = question.casefold(), normalise_arabic(question)
    if _EN_HOW_TO.search(english) or _AR_HOW_TO.search(arabic):
        return None
    if (_EN_STOCK.search(english) and _EN_RECORDS.search(english)) or (_AR_STOCK.search(arabic) and _AR_RECORDS.search(arabic)):
        return STOCK_TOOLS
    if _DEVICE_CODE.search(question) and (_EN_DEVICE_RECORD.search(english) or _AR_DEVICE_RECORD.search(arabic)):
        return DEVICE_RECORD_TOOLS
    return None


_ONE_DEVICE = re.compile(r"\bdevice\b|\b[a-z]\w*-\w*\d|جهاز", re.I)


def names_one_device(question: str) -> bool:
    return _ONE_DEVICE.search(question) is not None


_SENTENCE = re.compile(r"[.!?؟؛;\n]+(?=\s|$)|\n+")
_EN_DENIAL = re.compile(
    rf"(?:\b(?:no|zero|0|without(?: any)?|not (?:have |see |find |show |contain )?any)|n['’]t (?:\w+ ){{0,2}}any)\b"
    rf"(?!\s+(?:information|data|access|permission|details|longer|way))[^,:]{{0,60}}?\b{_EN_TICKETS}\b"
    rf"|\bnone of (?:the |your |our )?(?:\w+ )?{_EN_TICKETS}\b"
    rf"|\b{_EN_TICKETS}\b[^,]{{0,40}}(?:\bnone\b|\bzero\b|[:=]\s*0\b|\b(?:is|are) 0\b|\bempty\b|\bdo(?:es)?(?: not|n['’]t) exist\b"
    r"|\b(?:were|was|are|is|been) (?:not|never) (?:found|recorded|registered|retrieved|listed|open)\b)")
_EN_NOT_A_DENIAL = re.compile(
    r"\bdoes(?: not|n['’]t) (?:mean|show|prove|confirm)\b|\bwhether\b|\bmatch(?:es|ed|ing)?\b"
    r"|\b(?:can(?:not|['’]t| not)|could(?: not|n['’]t)|unable to)\s+(?:\w+\s+)?(?:say|tell|confirm|check|look|access|retrieve|determine)\b")
_AR_NONE = (r"(?<!\w)(?:و|ف)?(?:(?:لا|لم|لن|ما)\s+(?:توجد|يوجد|تتوفر|يتوفر|توجود|نجد|اجد|يعثر|تسجل|يسجل|ترد|يرد|"
            r"يتم\s+(?:ال)?(?:عثور|تسجيل|استرجاع)|يتم\s+العثور)|ليس(?:ت)?\s+(?:هناك|لدي\w*|عند\w*|ثمه)|لا\s+(?:بلاغات|تذاكر)|"
            r"مفيش|مافيش|مافي|ما\s+في|عدم\s+وجود|بدون|دون|صفر|خال(?:ي|يه)?\s+من|0)(?!\w)")
_AR_DENIAL = re.compile(
    rf"{_AR_NONE}(?!\s+(?:اي\s+|لدي\s+)?(?:معلومات|بيانات|صلاحيه|تفاصيل))(?:\s+\S+){{0,6}}?\s+(?:{_AR_TICKETS})"
    rf"|(?<!\w)(?:و|ف)?لا\s+(?:{_AR_TICKETS})"
    rf"|(?:{_AR_TICKETS})(?:\s+\S+){{0,6}}?\s*(?:غير\s+موجود\S*|:\s*(?:0|صفر|لا\s+(?:يوجد|توجد|شيء))|(?<!\w)(?:0|صفر)(?!\w)"
    r"|(?<!\w)(?:لا|لم|ليست)\s+(?:توجد|تسجل|موجوده))")
_AR_NOT_A_DENIAL = re.compile(
    r"(?<!\w)(?:لا|لم|لن)\s+(?:يعني|تعني|اتمكن|يمكن\w*|استطيع|استطع|يوضح|يثبت)(?!\w)|تعذر|ما\s+اذا|مطابق|تطابق")
_AR_NARROWED = re.compile(  # says there are none OF A KIND or BESIDES some: a found ticket need not contradict it
    r"اخري|اضافي|غيرها|سوي|عالي|مرتفع|حرج|متوسط|منخفض|اولوي|مغلق|مكتمل|(?<!غير )محلول|قسم|لهذا|للجهاز|علي\s+الجهاز|[A-Za-z]|\d")


def _denials(reply: str) -> Sequence[str]:
    """The sentences of a reply that say there are no tickets (of some kind)."""
    found = [s for s in _SENTENCE.split(reply.casefold()) if _EN_DENIAL.search(s) and not _EN_NOT_A_DENIAL.search(s)]
    return found + [s for s in _SENTENCE.split(normalise_arabic(reply))
                    if _AR_DENIAL.search(s) and not _AR_NOT_A_DENIAL.search(s)]


def denies_tickets(reply: str) -> bool:
    return bool(_denials(reply or ""))


def denies_every_open_ticket_in_arabic(reply: str) -> bool:
    """An unqualified Arabic "there are no (open) tickets". The English one is judged by the fact check."""
    return any(_AR_NOUN.search(s) and not _AR_NARROWED.search(s) for s in _denials(reply or ""))


def list_tickets(count: int, items: Sequence[Mapping[str, Any]], arabic: bool) -> str:
    """The open tickets that were found, from the records: shown instead of a reply that denies them."""
    lines = [(TICKETS_FOUND_AR if arabic else TICKETS_FOUND).format(count=count)]
    for t in items[:MAX_LISTED_TICKETS]:
        priority, day = str(t.get("priority") or ""), str(t.get("created_at") or "")[:10]
        lines.append(f"- {t.get('device_code') or '-'}: {t.get('problem_description') or '-'} ("
                     + (f"الأولوية: {_PRIORITY_AR.get(priority, priority)}، تاريخ البلاغ: {day}" if arabic
                        else f"priority: {priority}, reported on {day}") + ")")
    if count > min(len(items), MAX_LISTED_TICKETS):
        lines.append(TICKETS_MORE_AR if arabic else TICKETS_MORE)
    return "\n".join(lines)


def covers_tickets(tool: str, arguments: Mapping[str, Any], result: ToolResult, about_one_device: bool) -> bool:
    """Whether a lookup is complete enough to say "there are none": it worked, was not a text search and was not
    limited to a department NAME (which may be spelled differently). Tickets of one device only count when that is what
    the question or the reply is about."""
    data = result.data
    if not result.success or tool not in TICKET_TOOLS or not isinstance(data, Mapping) \
            or data.get("result_scope") == "incomplete" or data.get("items_omitted"):
        return False
    if tool in ("search_tickets", "get_ticket"):
        return False
    if tool == "get_device_tickets":
        return about_one_device
    return not any(v is not None and k != "hospital_id" for k, v in arguments.items())

"""
Two record lookups that are decided in code, not by the model.

1. Device codes. The tools that read one device take its internal id. When the model passes the code people use
   (DEMO-MON-02), the agent first finds the device with the ordinary `search_devices` tool, under the user's own
   permissions, and uses the id of the ONE device in scope with exactly that code. No match, several matches or a search
   that may have been cut short: the lookup is not made, and the reply says that it could not be completed.

2. Tickets. "There are no open tickets" needs a ticket lookup that covers it. `ticket_question` recognises a question
   about ticket records, so that the lookup is made even when the model does not choose it. `denies_tickets` recognises a
   reply that says there are none, in English and Arabic: the fact check (ai/grounding/) reads English only.

3. The number of devices. A small model sometimes makes no lookup for "How many devices do we have?" and then says that
   the number is not available. `device_count_question` recognises that question, so that the count is always looked up.

4. Maintenance contracts. The assistant has no contract lookup for any role. Asked about one, the model wrote "No contract
   named ... was found", which is not what happened: `contract_question` recognises the question, and a fixed message
   says that contracts cannot be looked up. It does not say whether the contract exists, and holds no price.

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


# "How many devices do we have?": the whole question, so that a narrower one ("how many ventilators", "how many devices are
# under maintenance") is left to the planner.
DEVICE_COUNT = "get_device_status_distribution"
_EN_DEVICES = r"(?:registered\s+)?(?:medical\s+)?(?:devices|equipment)"
_EN_HERE = (r"(?:\s+(?:do we have|do i have|have we got|we have|are there|there are|is there|in total|in all|altogether|"
            r"(?:are\s+)?(?:registered|recorded)|(?:are\s+)?(?:in|at) (?:the |our |this )?(?:hospital|system|imedora|inventory)))*")
_EN_DEVICE_COUNT = re.compile(
    rf"(?:^|[.!?,]\s*|\b(?:tell me|show me|know|please)\s+)(?:what(?:['’]s|\s+is)\s+)?(?:the\s+)?(?:how many|(?:total\s+)?(?:number|count) of)"
    rf"\s+(?:all\s+|the\s+|our\s+|total\s+)*{_EN_DEVICES}{_EN_HERE}\s*[?.!]*\s*$")
_AR_HERE = (r"(?:\s+(?:لدينا|عندنا|لدي|هناك|يوجد|توجد|الموجوده|المسجله|المتوفره|الكلي|الاجمالي|كلها|"
            r"(?:في|ب)\s*(?:ال)?(?:مستشفي|نظام|منشاه)))*")
_AR_DEVICE_COUNT = re.compile(
    rf"^\s*(?:(?:ما|ماهو|هو|هل)\s+)*(?:كم(?:\s+(?:هو\s+)?(?:ال)?عدد)?|(?:ال)?(?:اجمالي\s+|مجموع\s+)?عدد)\s+(?:كل\s+|جميع\s+)?"
    rf"(?:ال)?(?:اجهزه|جهازا?|معدات)(?:\s+(?:ال)?طبي(?:ه|ا)?)?{_AR_HERE}\s*[?؟.!]*\s*$")


def device_count_question(question: str) -> bool:
    """Asks how many devices there are in all."""
    return _EN_DEVICE_COUNT.search(question.casefold()) is not None \
        or _AR_DEVICE_COUNT.search(normalise_arabic(question)) is not None


CONTRACTS_NOT_READ = (
    "I can't look up maintenance contracts, so I can't say whether a contract exists or what it contains. Please check the "
    "Contracts page in IMedora or ask the biomedical engineering team.")
CONTRACTS_NOT_READ_AR = (
    "لا يمكنني البحث في عقود الصيانة، لذلك لا أستطيع تأكيد وجود عقد أو ما يتضمنه. "
    "يرجى مراجعة صفحة العقود في IMedora أو الرجوع إلى فريق الهندسة الطبية.")
_CODE = r"[\"'“«]?(?=[\w/-]*\d)[a-z0-9]+(?:[-/][a-z0-9]+)+"
_EN_CONTRACT = re.compile(r"\bcontracts?\b")
_EN_THAT_CONTRACT = re.compile(rf"\bcontracts?\s+(?:(?:number|no\.?|code|named|called|is)\s+|#\s*)?{_CODE}|{_CODE}[\"'”»]?\s+contract\b"
                               rf"|{_CODE}.{{0,30}}\bunder\b.{{0,20}}\bcontract\b")
_EN_OUR_CONTRACTS = re.compile(
    r"\b(?:our|we have|do we|have we|how many|number of|list|show|which|any|active|current|signed|expired|expiring|"
    r"(?:the|this|that)\s+(?:\w+\s+){0,2}contracts?)\b")
_EN_ANY_CONTRACT = re.compile(r"\b(?:an?|types? of|kinds? of|every|each)\s+(?:\w+\s+){0,3}contracts?\b")
_AR_CONTRACT = re.compile(r"(?<!\w)[وفبلك]{0,2}(?:ال)?(?:عقد|عقود|عقدا|عقودنا|عقدنا)(?!\w)")
_AR_THAT_CONTRACT = re.compile(rf"(?:ال)?عقد\s+(?:(?:رقم|ذي\s+الرقم|المسمي)\s+)?{_CODE}", re.I)
_AR_OUR_CONTRACTS = re.compile(r"(?<!\w)[وفبل]?(?:كم|عدد|لدينا|عندنا|هل|اعرض|قائمه|اذكر|متي|عقودنا|عقدنا)(?!\w)"
                               r"|(?:قيمه|سعر|تكلفه|مبلغ|تاريخ|شركه|حاله|مده)\s+(?:انتهاء\s+|بدايه\s+|نهايه\s+)?(?:هذا\s+)?(?:ال)?عقد|ساري|منتهي")


def contract_question(question: str) -> bool:
    """About the hospital's own maintenance contracts, not about contracts in general ("What is a service contract?")."""
    text = question.casefold()
    if _EN_CONTRACT.search(text):
        return _EN_THAT_CONTRACT.search(text) is not None or (
            _EN_OUR_CONTRACTS.search(text) is not None and not _EN_ANY_CONTRACT.search(text) and not _EN_HOW_TO.search(text))
    text = normalise_arabic(question)
    if _AR_CONTRACT.search(text):
        return _AR_THAT_CONTRACT.search(text) is not None or (
            _AR_OUR_CONTRACTS.search(text) is not None and not _AR_HOW_TO.search(text))
    return False


def records_question(question: str) -> Optional[frozenset]:
    """The kind of records a question asks for (a key of RECORDS_NOT_PERMITTED), or None. Tickets: ticket_question."""
    english, arabic = question.casefold(), normalise_arabic(question)
    if _EN_HOW_TO.search(english) or _AR_HOW_TO.search(arabic):
        return None
    if (_EN_STOCK.search(english) and _EN_RECORDS.search(english)) or (_AR_STOCK.search(arabic) and _AR_RECORDS.search(arabic)):
        return STOCK_TOOLS
    if device_count_question(question):
        return DEVICE_RECORD_TOOLS
    if _DEVICE_CODE.search(question) and (_EN_DEVICE_RECORD.search(english) or _AR_DEVICE_RECORD.search(arabic)):
        return DEVICE_RECORD_TOOLS
    return None


def names_device_code(question: str) -> bool:
    return _DEVICE_CODE.search(question) is not None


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


# ---- earlier maintenance -----------------------------------------------------------------------------------
# A schedule's `last_performed_date` is only set by work that was linked to that schedule. Empty, it does not mean that the
# device had no maintenance, but a model reads it that way. So the empty field is not shown to the model, and a reply that
# says there was no earlier maintenance needs a lookup of the device's maintenance records (agent.py).
LAST_MAINTENANCE, MAINTENANCE_HISTORY = "get_last_maintenance", "get_maintenance_history"
_CORRECTIVE_HISTORY = "get_corrective_maintenance_history"
MAINTENANCE_FOUND = "The last recorded {kind}maintenance of {device} was performed on {day}."
MAINTENANCE_FOUND_AR = "آخر صيانة {kind}مسجلة {device} كانت بتاريخ {day}."
MAINTENANCE_NOT_CHECKED = ("I could not check the maintenance records of {device}, so I can't say whether it had "
                           "earlier maintenance.")
MAINTENANCE_NOT_CHECKED_AR = ("تعذر التحقق من سجلات الصيانة {device}، لذلك لا أستطيع تأكيد وجود صيانة سابقة أو عدم وجودها.")
NO_MAINTENANCE = "No maintenance records are registered in IMedora for {device}."
NO_MAINTENANCE_AR = "لا توجد سجلات صيانة مسجلة في IMedora {device}."
_KIND_AR = {"preventive": "وقائية ", "corrective": "تصحيحية "}

_EN_WORK = r"(?:maintenance|servicing|service|repairs?)"
_EN_PAST = r"(?:last|latest|previous|prior|past|earlier|recorded|completed|performed)"
_EN_NEVER_DONE = re.compile(
    rf"\bno\b[^,:;]{{0,40}}?\b{_EN_PAST}\b[^,:;]{{0,25}}?\b{_EN_WORK}\b"
    rf"|\b(?:no|not have any|without any|n['’]t (?:have )?any)\b[^,:;]{{0,25}}?\b{_EN_WORK}\b"
    r"(?:\s+(?:history|records?|work|visits?|events?|dates?|activity|activities)\b)?"
    rf"|\b{_EN_PAST}\b[^,:;]{{0,25}}?\b{_EN_WORK}\b[^,:;]{{0,50}}?\b(?:not|never|none|unknown|empty|unavailable|isn['’]t|hasn['’]t|wasn['’]t)\b"
    rf"|\b{_EN_WORK}\b(?:\s+(?:history|records?|work))?\s+(?:has|have|was|were|is|are)\s+(?:not|never)\b"
    r"|\b(?:never|not)\s+(?:yet\s+)?been\s+(?:serviced|maintained|repaired)\b")
_EN_OTHER_CLAIM = re.compile(
    rf"\b(?:next|upcoming|future|scheduled?|schedules|planned|due|overdue|required?|needed|contracts?|devices|equipment|under|since|during|"
    rf"between|after|20\d\d|whether|(?:last|past|this)\s+(?:\w+\s+)?(?:days?|weeks?|months?|years?))\b|\b{_EN_TICKETS}\b")
_AR_WORK = _ar("صيانه|صيانات|اصلاح", suffix="")
_AR_GAP = r"(?:\s+[^\s،؛:]+)"
_AR_NEVER_DONE = re.compile(
    rf"{_AR_NONE}{_AR_GAP}{{0,5}}?\s+{_AR_WORK}"
    rf"|(?<!\w)(?:و|ف)?لم\s+(?:يسبق|تجر|يجر|تجري|يجري|تتم|يتم|تنفذ|ينفذ|تسجل|يسجل|تخضع|يخضع){_AR_GAP}{{0,5}}?\s+{_AR_WORK}"
    rf"|(?<!\w)(?:و|ف)?لم\s+(?:يصن|تصن)(?!\w)"
    rf"|(?:اخر|سجل|سجلات|تاريخ){_AR_GAP}{{0,2}}?\s+{_AR_WORK}{_AR_GAP}{{0,5}}?\s+(?:غير\s+(?:متوفر|متاح|مسجل|موجود|محدد|معروف)|(?:لم|لا|ليس)(?!\w))"
    rf"|{_AR_WORK}\s+(?:ال)?سابق\S*{_AR_GAP}{{0,5}}?\s+(?:غير\s+(?:متوفر|متاح|مسجل|موجود)|(?:لم|لا|ليس)(?!\w))")
_AR_OTHER_CLAIM = re.compile(
    r"قادم|مقبل|تالي|مجدول|جدول|موعد|مستحق|متاخر|مطلوب|عقد|عقود|منذ|خلال|(?<!\w)بعد(?!\w)|(?<!من )(?<!\w)قبل(?!\w)|20\d\d"
    rf"|(?<!\w)(?:تحت|قيد|اجهزه|ما\s+اذا)(?!\w)|{_AR_NONE}\s+(?:اي\s+)?(?:جهاز|معلومات|صلاحيه)(?!\w)|{_AR_TICKETS}")
_KINDS = (("preventive", re.compile(r"\bpreventi\w+|وقائي")), ("corrective", re.compile(r"\bcorrective\b|تصحيحي|اصلاح|\brepair")))
_TAIL = re.compile(r"[^,:;،؛]{0,40}")


def maintenance_denials(reply: str) -> Sequence[tuple]:
    """(sentence, kind) for each sentence that says a device had no earlier maintenance. `kind`: "preventive" or
    "corrective" when only that is denied, else None. What is said about coming maintenance, a period, tickets or several
    devices is another claim and is left alone."""
    found = []
    for sentence in (s for s in _SENTENCE.split(reply or "") if s.strip()):
        for text, denial, other in ((sentence.casefold(), _EN_NEVER_DONE, _EN_OTHER_CLAIM),
                                    (normalise_arabic(sentence), _AR_NEVER_DONE, _AR_OTHER_CLAIM)):
            claims = [m.group() + _TAIL.match(text, m.end()).group() for m in denial.finditer(text)]
            claims = [c for c in claims if not other.search(c)]
            if claims:
                found.append((sentence.strip(), next((k for k, p in _KINDS if p.search(claims[0])), None)))
                break
    return found


def maintenance_records(tool: str, arguments: Mapping[str, Any], result: ToolResult, kind: Optional[str]) -> Optional[list]:
    """The device's records (of `kind`) from one lookup, newest first; None when that lookup cannot show there are none."""
    data = result.data
    if not result.success or not isinstance(data, Mapping):
        return None
    if tool == LAST_MAINTENANCE:
        rows = [data["item"]] if data.get("item") else []
        if rows and kind and rows[0].get("maintenance_type") != kind:
            return None  # an older record may be of that kind
    elif tool in (MAINTENANCE_HISTORY, _CORRECTIVE_HISTORY):
        rows = data.get("items") or []
        if set(arguments) != {"device_id"} and not rows:
            return None  # filtered
        if tool == _CORRECTIVE_HISTORY and kind != "corrective" and not rows:
            return None
    else:
        return None
    return [r for r in rows if kind is None or r.get("maintenance_type") == kind]


def without_empty_visit_date(data: Any) -> Any:
    """A maintenance schedule without its empty `last_performed_date` (see above)."""
    if isinstance(data, Mapping):
        return {k: without_empty_visit_date(v) for k, v in data.items() if not (k == "last_performed_date" and v is None)}
    return [without_empty_visit_date(v) for v in data] if isinstance(data, list) else data


def about_maintenance(question: str) -> bool:
    return re.search(rf"\b{_EN_WORK}\b", question, re.I) is not None or re.search(_AR_WORK, normalise_arabic(question)) is not None


def _device_words(code: Optional[str], arabic: bool) -> str:
    return (f"للجهاز {code}" if code else "لهذا الجهاز") if arabic else (f"device {code}" if code else "this device")


def no_maintenance(code: Optional[str], arabic: bool) -> str:
    """Only for a device whose records were looked up and are empty."""
    return (NO_MAINTENANCE_AR if arabic else NO_MAINTENANCE).format(device=_device_words(code, arabic))


def correct_denial(reply: str, denials: Sequence[tuple], code: Optional[str],
                   records: Optional[Sequence[Mapping[str, Any]]], arabic: bool) -> str:
    """The reply without the sentences in `denials`, and with what the records show instead (None: not checked)."""
    for sentence, _ in denials:
        reply = re.sub(rf"[ \t]*{re.escape(sentence)}[.!؟?؛;]*", "", reply)
    device = _device_words(code, arabic)
    if records is None:
        line = (MAINTENANCE_NOT_CHECKED_AR if arabic else MAINTENANCE_NOT_CHECKED).format(device=device)
    else:
        kind = denials[0][1]
        name = (_KIND_AR[kind] if arabic else f"{kind} ") if kind else ""
        line = (MAINTENANCE_FOUND_AR if arabic else MAINTENANCE_FOUND).format(
            kind=name, device=device, day=str(records[0].get("performed_at"))[:10])
    return "\n".join(part for part in (re.sub(r"\n{3,}", "\n\n", reply).strip(), line) if part)

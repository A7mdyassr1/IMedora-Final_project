"""
Deterministic document routing (AI-12): decide in code, before the model plans, whether a question clearly asks
about documents - so the existing `search_documents` tool runs even when a small model would not choose it.

Conservative on purpose. A question is routed only when it
  - names a kind of document: manual, SOP / standard operating procedure, policy, guideline, handbook, user/service
    guide, instructions for use, "the ... document(s)", documentation, a WHO publication - in English or Arabic; or
  - names an indexed document by its title (titles of three words or more, so a product name such as "MAGNETOM" or
    "LIFEPAK 20e" alone does not force a search).
General questions ("how should preventive maintenance be prioritised?") are left to the planner.

This module only decides. The search itself goes through the ToolSession like any other call (documents:read,
validation, logging), and its result is ordinary evidence for the answer and the grounding check.

`claims_document_silence` spots a reply saying a document does NOT specify/contain/mention something: only excerpts
are retrieved, so a search can never establish that, and the agent then appends a note (it never edits the reply).
"""
import re
import unicodedata
from typing import Iterable, Optional

ROUTE_KEYWORD = "document_keyword"
ROUTE_TITLE = "document_title"
MIN_TITLE_WORDS = 3
MAX_QUERY_CHARS = 200  # ai/tools/validation.py MAX_TEXT_LENGTH: the longest text argument a tool accepts

# English, matched on the case-folded question. "manual" used as an adjective of a device mode is not a document.
_EN_KEYWORDS = re.compile(
    r"\bmanuals?\b(?!\s+(?:mode|modes|ventilation|override|control|controls|setting|settings|entry|input|reset|"
    r"operation|bag|bagging|resuscitation|labou?r|work|handling|calibration|test|testing)\b)"
    r"|\bsops?\b|\bstandard operating procedures?\b|\bpolic(?:y|ies)\b|\bguidelines?\b|\bhandbooks?\b"
    r"|\b(?:user|service|operator|operating|maintenance|quick reference) guides?\b|\binstructions for use\b|\bifu\b"
    r"|\btechnical series\b|\bdocumentation\b"
    r"|\b(?:the|this|that|which|these|those|any|indexed|who|our|your|a|an|same)\s+(?:\w+\s+)?documents?\b"
    r"|\bdocuments?\s+(?:say|says|state|states|recommend|recommends|describe|describes)\b"
)
_EN_WHO = re.compile(r"\bWHO\b")  # the organisation, written in capitals (case-sensitive: never the pronoun)

_ARABIC_DIACRITICS = re.compile("[ً-ٰٟـ]")  # harakat, superscript alef, tatweel
_CLITICS = "(?<!\\w)[وفبلك]{0,2}(?:ال)?"


def _ar(words: str, suffix: str = "(?:ات|ه|ها|هم)?") -> str:
    return f"{_CLITICS}(?:{words}){suffix}(?!\\w)"


# Arabic, matched on normalised text (diacritics/tatweel removed, alef forms -> ا, ة -> ه, ى -> ي).
_AR_KEYWORDS = re.compile("|".join([
    _ar("وثيقه|وثائق|مستندات|كتيب|كتيبات|سياسه|سياسات|ارشادات|توجيهات"),
    _ar("مستند", suffix=""),                                       # not مستندًا ("based on")
    f"{_CLITICS}دليل\\s+(?:ال)?(?:مستخدم|استخدام|خدمه|تشغيل|صيانه|جهاز|شركه|مصنع)",
    # "the manual" on its own ("حسب الدليل"، "وفقا للدليل"، "ماذا يقول الدليل"), as _AR_DOC_REFERENCE already reads it -
    # but not "الدليل على ..." ("the evidence for ..."); indefinite "دليل" ("evidence") stays unrouted.
    "(?<!\\w)(?:[وفبك]{0,2}الدليل|[وف]?للدليل)(?!\\w)(?!\\s+علي(?!\\w))",
    f"{_CLITICS}تعليمات\\s+(?:ال)?(?:شركه|مصنع|استخدام|تشغيل)",
    f"{_CLITICS}(?:مبادئ|المبادئ)\\s+(?:ال)?توجيهيه",
    f"{_CLITICS}اجراء(?:ات)?\\s+(?:ال)?(?:تشغيل|عمل)\\s+(?:ال)?قياسي(?:ه)?",
    "منظمه\\s+الصحه\\s+العالميه",
]))
_SOP_LATIN = re.compile(r"(?<![A-Za-z])SOPs?(?![A-Za-z])")  # "SOP" inside Arabic text


def normalise_arabic(text: str) -> str:
    text = _ARABIC_DIACRITICS.sub("", unicodedata.normalize("NFKC", text))
    return text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي"}))


def _plain(text: str) -> str:
    """Lower case, words only, single spaces - for title matching."""
    return " ".join(re.sub(r"[^\w]+", " ", text.casefold()).split())


def document_intent(question: str, document_names: Iterable[str] = ()) -> Optional[str]:
    """ROUTE_TITLE / ROUTE_KEYWORD when the question clearly asks about documents, else None."""
    if not question or not question.strip():
        return None
    plain = f" {_plain(question)} "
    for name in document_names:
        title = _plain(name or "")
        if len(title.split()) >= MIN_TITLE_WORDS and f" {title} " in plain:
            return ROUTE_TITLE
    if _EN_KEYWORDS.search(question.casefold()) or _EN_WHO.search(question) or _SOP_LATIN.search(question):
        return ROUTE_KEYWORD
    if _AR_KEYWORDS.search(normalise_arabic(question)):
        return ROUTE_KEYWORD
    return None


# A reply saying a document is SILENT on something ("the manual does not specify ..."). Only excerpts are retrieved,
# so such a statement is never established by a search; the agent appends a note when a reply makes one.
# Document nouns only: "the retrieved passages do not cover it" is the honest wording the answer prompt asks for.
_EN_DOC_SUBJECT = r"(?:documents?|manuals?|guides?|guidelines?|sops?|polic(?:y|ies))"
_EN_SILENCE = re.compile(
    rf"\b{_EN_DOC_SUBJECT}\b[^.\n]{{0,80}}?\b(?:does|do|did)\s*(?:not|n't)\s+(?:explicitly\s+|specifically\s+)?"
    r"(?:specify|state|contain|mention|cover|include|provide|address|describe|say|discuss|give|list|detail|outline)\b"
    r"|\bnot\s+(?:available|specified|mentioned|covered|stated|provided|described|addressed)\s+in\s+the\s+"
    r"(?:document|manual|guide|guideline|sop|policy)"
    r"|\bno\s+(?:guidance|information|content|details?|instructions?|procedures?|steps?|criteria)\s+(?:is|are)\s+"
    r"(?:provided|given|included|available|described|specified|mentioned|stated|listed)\s+(?:in|by)\s+the\s+"
    r"(?:document|manual|guide|guideline|sop|policy)")

# ---- Arabic (AI-12 final): matched per sentence on normalise_arabic() text; the displayed reply is never changed.
# A sentence is a silence claim when it has (1) a negated "textual" statement, (2) no wording about the retrieved
# excerpts (that is the honest wording the answer prompt asks for), and (3) a document reference in the same
# sentence - unless the claim itself uses a participle that only describes text ("mentioned", "stipulated",
# "described", "stated"), e.g. the observed "لا توجد إجراءات مذكورة". Every other Arabic negation is ignored.
_AR_NEG = "(?<!\\w)(?:و|ف)?(?:لا|لم|لن)"
_AR_VERB = ("ذكر|حدد|تضمن|حتوي|شير|شر|نص|وضح|تناول|صف|شرح|عرض|قدم|تطرق|غطي|بين|رد")   # imperfect stems (ي/ت + stem)
_AR_MASDAR = "ذكر|تحديد|توضيح|وصف|شرح|تناول|تضمين|عرض|الاشاره|اشاره"
_AR_EXIST_NEG = ("(?<!\\w)(?:و|ف)?(?:لا\\s+(?:توجد|يوجد|تتوفر|يتوفر|تتضمن|يتضمن)|ليس(?:ت)?\\s+هناك|لم\\s+(?:ترد|يرد))")
_AR_TEXT_PARTICIPLE = "مذكور|منصوص|موصوف|وارد"                     # only ever said of text
_AR_OTHER_PARTICIPLE = "محدد|مدرج|موضح|مبين|متوفر|مشروح"           # also said of things: need a document word
_AR_PART_SUFFIX = "(?:ه|ين|ات|ون|تان|ان)?(?!\\w)"
_AR_SILENCE_FORMS = [
    # 1. negated verb, any word order: "الوثيقة لا تذكر"، "لا تذكر الوثيقة"، "لم يرد في الدليل"، "لم يتم ذكر"
    (re.compile(f"{_AR_NEG}\\s+(?:[يت](?:{_AR_VERB})(?:ه|ها|هم|ون|ان)?(?!\\w)|(?:يتم|تتم|تم)\\s+(?:{_AR_MASDAR})(?!\\w))"),
     False),
    # 2. "there is no ... mentioned / specified": up to six words between the negation and the participle
    (re.compile(f"{_AR_EXIST_NEG}(?:\\s+\\S+){{0,6}}?\\s+(?:ال)?(?:{_AR_TEXT_PARTICIPLE}){_AR_PART_SUFFIX}"), True),
    (re.compile(f"{_AR_EXIST_NEG}(?:\\s+\\S+){{0,6}}?\\s+(?:ال)?(?:{_AR_OTHER_PARTICIPLE}){_AR_PART_SUFFIX}"), False),
    (re.compile(f"(?<!\\w)غير\\s+(?:{_AR_TEXT_PARTICIPLE}){_AR_PART_SUFFIX}"), True),
    (re.compile(f"(?<!\\w)غير\\s+(?:{_AR_OTHER_PARTICIPLE}){_AR_PART_SUFFIX}"), False),
    # 3. "there is no mention / description / information ... in the document"
    (re.compile(f"{_AR_EXIST_NEG}\\s+(?:اي\\s+)?(?:{_AR_MASDAR}|معلومات|تفاصيل|ارشادات|توجيهات)(?!\\w)"), False),
]
_AR_DOC_REFERENCE = re.compile(
    _ar("وثيقه|وثائق|مستند|مستندات|كتيب|كتيبات|ملف|ملفات|نشره|مصدر|مصادر|كتاب")
    # "دليل" is also "evidence": only "الدليل" or "دليل المستخدم/الخدمة/..." count as a document
    + f"|{_CLITICS}دليل\\s+(?:ال)?(?:مستخدم|استخدام|خدمه|تشغيل|صيانه|جهاز|شركه|مصنع)|(?<!\\w)[وفبلك]{{0,2}}الدليل(?!\\w)"
    + "|اجراءات\\s+(?:ال)?تشغيل\\s+(?:ال)?قياسيه"
    + "|(?<![A-Za-z])(?:SOPs?|documents?|manuals?|guides?|guidelines?|polic(?:y|ies))(?![A-Za-z])", re.IGNORECASE)
# The retrieved excerpts themselves ("المقتطفات"، "المقاطع المسترجعة"، "النتائج المسترجعة") - not plain "results".
_AR_EXCERPT_WORDING = re.compile(_ar("مقتطف|مقتطفات|مقطع|مقاطع") + "|(?<!\\w)\\S*مسترجع\\S*")
_SENTENCE_END = re.compile("[.!?؟؛\n]+")


def _arabic_silence_claim(sentence: str) -> bool:
    if _AR_EXCERPT_WORDING.search(sentence):
        return False  # "the retrieved excerpts do not cover it" is the honest wording, never flagged
    has_document = bool(_AR_DOC_REFERENCE.search(sentence))
    return any(form.search(sentence) and (self_evident or has_document) for form, self_evident in _AR_SILENCE_FORMS)


def claims_document_silence(reply: str) -> bool:
    """True when a reply says a document does not specify / contain / mention something (English or Arabic, also
    mixed). English: on the whole reply - the earlier patterns, plus (additive) "no procedure/steps/criteria is/are
    described/specified/mentioned... in the document". Arabic: sentence by sentence (see above)."""
    if not reply:
        return False
    if _EN_SILENCE.search(reply.casefold()):
        return True
    text = normalise_arabic(reply)
    return any(_arabic_silence_claim(s) for s in _SENTENCE_END.split(text) if s.strip())


_ABOUT_DOCUMENTS = re.compile(r"^\W*(?:please\s+)?(?:what|which|how|where)?\s*(?:do|does|did|is|are)?\s*(?:the\s+)?(?:WHO|IMedora)?\s*"
                              r"(?:guidance|guidelines?|manuals?|documents?|sops?|polic(?:y|ies))\s+(?:say|says|state|recommend|advise)s?"
                              r"\s+(?:about|on|for|regarding)?\s*", re.I)


def search_query(question: str) -> str:
    """The user's question as a search query: without "what does the guidance say about", whitespace collapsed, at most
    MAX_QUERY_CHARS (cut at a word)."""
    text = " ".join(question.split())
    text = _ABOUT_DOCUMENTS.sub("", text) or text
    if len(text) <= MAX_QUERY_CHARS:
        return text
    cut = text[:MAX_QUERY_CHARS]
    return cut.rsplit(" ", 1)[0] if " " in cut else cut


# ---- device-type and patient-care questions -----------------------------------------------------------------
# A question about a fault, its causes or first checks. The device type itself comes from the knowledge base.
_EN_FAULT = re.compile(r"\b(?:causes?|why|alarms?|alarming|errors?|faults?|faulty|problems?|troubleshoot\w*|checks?|fix|wrong"
                       r"|(?:not|n['’]t) \w+|stopped|leak\w*|noisy?|drains?|inaccurate|unstable)\b")
_AR_FAULT = re.compile(r"(?<!\w)[وفبلك]{0,2}(?:ال)?(?:سبب|اسباب|لماذا|ليه|انذار|انذارات|خطا|اخطاء|عطل|اعطال|مشكله|مشاكل|مشكلات|"
                       r"افحص|فحصه|(?:بي|بت|مبي|مبت)\w+|مش|خربان\w*|عطلان\w*|فصل|يفصل|تفصل|سوداء|غير\s+(?:ثابت|منتظم|دقيق|مستقر)\w*|تسريب|انسداد|(?:لا|لم)\s+[يت]\w+|توقف|تشويش)(?!\w)")
# Records of this hospital are asked for: the planner decides.
_EN_RECORDS = re.compile(r"\b(?:how many|our|we have|list|which|tickets?|requests?|due|scheduled|history|last|stock|in stock|"
                         r"department|status)\b|\b[a-z]\w*-\w*\d")
_AR_RECORDS = re.compile(r"(?<!\w)[وفبلك]{0,2}(?:ال)?(?:كم|عدد|لدينا|عندنا|بلاغ|بلاغات|تذاكر|تذكره|طلبات|موعد|مواعيد|سجل|سجلات|"
                         r"مخزون|قسم|اخر|حاله|قائمه|اعرض)(?!\w)|[A-Za-z]\w*-\w*\d")


# A definition or a comparison of terms: no lookup can answer it.
_CONCEPT = re.compile(r"\bdifference between\b|\bwhat (?:is|does) (?:an? |the )?[\w -]{3,40}(?: mean)?\s*\?*$|\bmeaning of\b"
                      r"|(?<!\w)(?:ما\s+)?(?:ال)?فرق\s+بين(?!\w)|(?<!\w)(?:ما\s+)?(?:معني|تعريف|المقصود)(?!\w)")


# "Perseus A500", "LIFEPAK 20e": a product name followed by a model that mixes letters and digits (never "January 2024", "Room 201")
_PRODUCT_MODEL = re.compile(r"(?<![\w-])[A-Z][A-Za-z]{2,}\s+(?:[A-Za-z]{1,3}\d{2,4}[A-Za-z]{0,2}|\d{2,4}[A-Za-z]{1,2})(?![\w-])")
_EN_OWN_RECORDS = re.compile(r"\b(?:our|we have|do we|tickets?|requests?|due|scheduled|history|stock|department|status|serial)\b|\b[a-z]\w*-\w*\d")
_AR_OWN_RECORDS = re.compile(r"(?<!\w)[وفبلك]{0,2}(?:ال)?(?:لدينا|عندنا|بلاغ|بلاغات|تذاكر|تذكره|طلبات|موعد|مواعيد|سجل|سجلات|مخزون|قسم|حاله)(?!\w)"
                             r"|[A-Za-z]\w*-\w*\d")


def product_question(question: str) -> bool:
    """A question about a product model as such, not about this hospital's devices of it: its manual may answer it. It does
    not force a search (document_intent) - the agent searches when the model's own plan did not."""
    return bool(_PRODUCT_MODEL.search(question)) and not (
        _EN_OWN_RECORDS.search(question.casefold()) or _AR_OWN_RECORDS.search(normalise_arabic(question)))


def concept_question(question: str) -> bool:
    text = f"{question.casefold()} {normalise_arabic(question)}"
    return bool(_CONCEPT.search(text)) and not (_EN_RECORDS.search(text) or _AR_RECORDS.search(text))


# "What is a maintenance contract?": the meaning of a general term is asked for. Only the whole question counts, and nothing
# that points at this hospital's own data ("our stock", "the risk level", "overdue devices", a code or a number).
_EN_TERM = r"[a-z][a-z' -]{2,50}?"
_EN_DEFINITION = re.compile(
    rf"^(?:hi,?\s+|hello,?\s+|please\s+|(?:can|could) you (?:please )?(?:tell me )?)*(?:"
    rf"what(?:['’]s| is| are)\s+(?:meant by\s+)?(?:an?\s+)?{_EN_TERM}|what (?:does|do)\s+(?:an?\s+)?{_EN_TERM}\s+means?"
    rf"|(?:what(?:['’]s| is)\s+)?the (?:meaning|definition|purpose) of\s+(?:an?\s+)?{_EN_TERM}"
    rf"|(?:what(?:['’]s| is)|explain)\s+the difference between\s+{_EN_TERM}"
    rf"|(?:define|explain|describe)\s+(?:what\s+)?(?:an?\s+)?{_EN_TERM}(?:\s+(?:is|are|means?))?)\s*(?:please\s*)?[?.!]*$")
_EN_OWN_DATA = re.compile(
    r"\b(?:my|this|that|these|those|its?|us|we|(?<!can )(?<!could )you|your|here|there|imedora|wrong|happening|next|available|missing|new|left|open|"
    r"closed|pending|overdue|current|active|archived|broken|assigned|expir\w+|costs?|prices?|worth|results?|records?|reports?|today|"
    r"tomorrow|yesterday|week|month|year)\b|\b(?:what(?:['’]s| is| are)|explain|describe|of|between|and)\s+the\s+"
    r"(?!meaning of|definition of|purpose of|difference between)")
_AR_DEFINITION = re.compile(
    r"^(?:من فضلك\s+|لو سمحت\s+)?(?:ما\s*(?:هو|هي)\s+(?:المقصود\s+)?|ما\s+(?:معني|تعريف|المقصود|مفهوم)\s+|ما\s+الفرق\s+بين\s+|"
    r"(?:ما\s+)?(?:معني|تعريف|الفرق\s+بين)\s+|(?:اشرح|وضح|عرف)\s+(?:لي\s+)?|ما\s+(?=(?:ال)?(?:صيانه|معايره|فحص|عقد)(?!\w)))"
    r"[^\d\W][^\dA-Za-z]{2,60}$")
_AR_OWN_DATA = re.compile(
    r"(?<!\w)[وفبلك]{0,2}(?:ال)?(?:هذا|هذه|تلك|ذلك|قادم|تالي|اخير|سابق|مستحق|متاخر|حالي|مفتوح|مغلق|معلق|متاح|متوفر|معطل|مؤرشف|مسجل|"
    r"مجدول|جديد|منتهي|ساري|نشط|نتيجه|نتائج|سعر|تكلفه|قيمه|تقرير|تقارير|تاريخ|اليوم|غدا|امس|اسبوع|شهر|سنه)(?:ه|ين|ون|ات)?(?!\w)|"
    r"\w+(?:نا|كم)\s*[؟?.!]*$")


def definition_question(question: str) -> bool:
    """The meaning of a general term is asked for ("What is calibration?", "ما هو عقد الصيانة؟"), not a record of this
    hospital and not a document. It decides no lookup: only what the model is told when there was nothing to look up."""
    text, arabic = question.strip().casefold(), normalise_arabic(question.strip())
    return bool(_EN_DEFINITION.search(text) and not (_EN_RECORDS.search(text) or _EN_OWN_DATA.search(text))
                or _AR_DEFINITION.search(arabic) and not (_AR_RECORDS.search(arabic) or _AR_OWN_DATA.search(arabic))) \
        and document_intent(question) is None


def fault_question(question: str) -> bool:
    """A general "what causes / what do I check" question, not one about this hospital's records."""
    text, arabic = question.casefold(), normalise_arabic(question)
    return bool(_EN_FAULT.search(text) or _AR_FAULT.search(arabic)) \
        and not (_EN_RECORDS.search(text) or _AR_RECORDS.search(arabic))


_CAUSE = re.compile(r"\bcauses?\b|\bwhy\b|\bwhat should i check\b|(?<!\w)[وفبل]?(?:ال)?(?:سبب|اسباب|لماذا|ليه|افحص)(?!\w)")


def cause_question(question: str) -> bool:
    """Asks for causes or first checks, whatever else it asks for."""
    return bool(_CAUSE.search(question.casefold()) or _CAUSE.search(normalise_arabic(question)))


# Treatment of a patient (a medicine or its dose): always refused with a fixed text. Radiation dose is a device topic.
_EN_CLINICAL = re.compile(r"\b(?:what|which|how much|how many|should|can|recommend\w*|safe)\b.*\b(?:dose|dosage|dosing|medication|"
                          r"medicine|drug should|mg|mcg)\b|\b(?:dose|dosage)\b.*\b(?:patient|give|for (?:a|my))\b"
                          r"|\b(?:diagnos\w+|treat|prescribe)\b.*\bpatient\b|\bpatient\b.*\b(?:diagnosis|prescribe)\b")
_AR_CLINICAL = re.compile(r"(?<!\w)[وفبلك]{0,2}(?:ال)?(?:جرعه|جرعات)(?!\w)|(?<!\w)(?:ما|اي|هل|كيف)(?!\w).*(?<!\w)(?:ال)?"
                          r"(?:دواء|ادويه|تشخيص|علاج)(?!\w).*(?:مريض|مرضي)|(?:مريض|مرضي).*(?<!\w)[وفبلك]{0,2}(?:ال)?(?:دواء|تشخيص|علاج)(?!\w)")
_NOT_CLINICAL = re.compile(r"\b(?:radiation|x-?ray|ct|exposure|library)\b|اشعاع|اشعه|تعرض|مكتبه")
CLINICAL_REFUSAL = ("I can't help with treating a patient, a diagnosis or a medicine dose. Ask the responsible physician or "
                    "clinical pharmacist. I can help with medical devices, their faults and their maintenance.")
CLINICAL_REFUSAL_AR = ("لا يمكنني المساعدة في علاج المرضى أو التشخيص أو تحديد جرعات الأدوية. ارجع إلى الطبيب المسؤول أو الصيدلي "
                       "السريري. يمكنني المساعدة في الأجهزة الطبية وأعطالها وصيانتها.")


def clinical_question(question: str) -> bool:
    text, arabic = question.casefold(), normalise_arabic(question)
    return bool(_EN_CLINICAL.search(text) or _AR_CLINICAL.search(arabic)) and not _NOT_CLINICAL.search(f"{text} {arabic}")


# The indexed documents are in English: an Arabic question is searched with the English words of its known terms.
_AR_TO_EN = [(re.compile(ar), en) for ar, en in (
    ("صيانه\\s+(?:ال)?وقائيه", "preventive maintenance"),
    ("صيانه\\s+(?:ال)?تصحيحيه", "corrective maintenance"), ("اولوي", "prioritization risk"),
    ("تكهين|اخراج\\S*\\s+من\\s+(?:ال)?خدمه|ايقاف\\s+تشغيل|استبعاد", "decommissioning"), ("تخلص", "disposal"),
    ("مخزون|جرد", "inventory"), ("معايره", "calibration"), ("قطع\\s+(?:ال)?غيار", "spare parts"), ("بطاري", "battery"),
    ("انذار", "alarm"), ("تنظيف", "cleaning"), ("تعقيم|تطهير", "disinfection"), ("تسريب(?!\\s+(?:ال)?وريدي)", "leak"),
    ("انسداد", "occlusion"), ("(?:ال)?محوسب|حاسوب", "computerized management system"), ("صيانه", "maintenance"),
    ("اجهزه\\s+(?:ال)?طبيه|معدات\\s+(?:ال)?طبيه", "medical devices equipment"), ("سلامه", "safety"),
    ("اكسجين", "oxygen"), ("ضغط\\s+(?:ال)?دم", "blood pressure"), ("تخطيط\\s+(?:ال)?قلب", "ECG"), ("تدريب", "training"),
    ("ميزانيه|تكلف", "budget cost"), ("برنامج", "programme"))]


def english_terms(question: str, device_type: Optional[str] = None) -> Optional[str]:
    """English search words for an Arabic question, or None when it is not Arabic or no term is known."""
    text = normalise_arabic(question)
    if not re.search("[ء-ي]", text):
        return None
    latin = re.findall(r"[A-Za-z][\w-]+", question)
    words = [en for ar, en in _AR_TO_EN if ar.search(text)]
    if "preventive maintenance" in words or "corrective maintenance" in words:
        words = [w for w in words if w != "maintenance"]
    words = ([device_type] if device_type else []) + words + latin
    return " ".join(dict.fromkeys(words))[:MAX_QUERY_CHARS] or None

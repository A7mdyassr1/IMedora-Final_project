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


def search_query(question: str) -> str:
    """The user's question as a search query: whitespace collapsed, at most MAX_QUERY_CHARS (cut at a word)."""
    text = " ".join(question.split())
    if len(text) <= MAX_QUERY_CHARS:
        return text
    cut = text[:MAX_QUERY_CHARS]
    return cut.rsplit(" ", 1)[0] if " " in cut else cut

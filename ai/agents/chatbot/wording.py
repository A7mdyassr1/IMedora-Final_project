"""
Last step on the model's own words, before the fact check: the reply holds the answer only.

- Arabic is shown without diacritics, and a few wrong renderings of glossary terms are corrected
  (ai/prompts/shared/glossary.md).
- Disclaimers the model adds although it is told not to are removed: how far to trust an answer is decided in code and
  sent as fields (`verification`, `answer_type`), and the app shows exactly one notice for it.

Language only. Numbers, codes, Latin names and dates must be the same before and after; otherwise the reply is kept as
the model wrote it. Removing a sentence never makes an answer look verified: the fields do not depend on the text.
"""
import re
import unicodedata
from collections import Counter

_MARKS = re.compile("[\u064b-\u065f\u0670\u0640]")
_ARABIC = re.compile("[\u0621-\u064a]")
_PROTECTED = re.compile(r"[A-Za-z0-9][\w./-]*|[\u0660-\u0669\u06f0-\u06f9]+")

# Wrong renderings seen from the model -> the glossary term.
_TERMS = [(re.compile(rf"(?<!\w)([وفب]?)(?:{wrong})(?!\w)"), rf"\g<1>{right}") for wrong, right in (
    ("المزود الكهربائي|مزود الطاقة|المزود بالطاقة|وحدة تزويد الطاقة|وحدة إمداد الطاقة", "وحدة التغذية الكهربائية"),
    ("مضخة التسريب الوريدية|مضخة الحقن الوريدي", "مضخة التسريب الوريدي"),
    ("جهاز التنفس الاصطناعي", "جهاز التنفس الصناعي"),
    ("مراقب المريض", "جهاز مراقبة المريض"),
    ("الصيانة الوقاية|الصيانة المنعية|الصيانة المانعة", "الصيانة الوقائية"),
    ("التعيير", "المعايرة"),
)]
# A whole sentence that only says how far to trust the reply.
_DISCLAIMER = re.compile(
    r"(?:^|\b)(?:note|general guidance|disclaimer)\s*:?\s*$"
    r"|\b(?:this|these|the (?:above|information|guidance))\b[^.]*\b(?:general (?:guidance|knowledge|information)|generic)\b"
    r"|\bnot (?:specific to |based on |from )?(?:this|your|any|the) hospital(?:['’]s)?\b[^.]*\b(?:records?|data)\b"
    r"|\bnot (?:a |an )?(?:official )?manufacturer(?:['’]s)? procedures?\b|\bnot confirmed in imedora\b"
    r"|(?:هذه?|هذا)\s+(?:ال)?(?:معلومات|معرفة|إرشادات|توجيهات|توجيه|محتوى|معلومة|الرد|إجابة)[^.]*(?:عام|المستشفى|مستشفى|المصنع|الشركة المصنعة)"
    r"|(?:وليست?|ولا تعتبر|ولا تعد)\s+(?:من\s+)?(?:بيانات|سجلات|معلومات)[^.]*(?:المستشفى|مستشفى)"
    r"|\b[a-z]+_[a-z_]+\b"  # the name of a result field ("out_of_stock"): says nothing to a reader
    r"|^\s*(?:ملاحظة|تنبيه)\s*:[^.]*(?:عام|سجلات|التحقق)", re.I)
_LABEL = re.compile(r"^\s*(?:general guidance|general information|general knowledge|معلومات عامة|إرشادات عامة)\s*(?::|-)\s*", re.I)


def tidy(reply: str, *, terms: bool = True, disclaimers: bool = True) -> str:
    """`terms`: False when the reply uses hospital records (their names are never reworded). `disclaimers`: False when
    it mixes records and general knowledge (the reader must see which is which)."""
    text = reply
    if _ARABIC.search(text):
        text = _MARKS.sub("", text)
        for wrong, right in _TERMS if terms else ():
            text = wrong.sub(right, text)
    if _values(text) != _values(reply):
        return reply
    return _without_disclaimers(text) if disclaimers else text


def _foreign(text: str) -> set:
    """Letters that are neither Latin nor Arabic (nor Greek: units)."""
    return {c for c in text if c.isalpha() and not unicodedata.name(c, "").startswith(
        ("LATIN", "ARABIC", "GREEK", "MICRO", "FEMININE", "MASCULINE"))}


def has_foreign_script(reply: str, given: str) -> bool:
    """Letters of another alphabet that are not in what the model was given (a record may hold them)."""
    return bool(_foreign(reply) - _foreign(given))


def without_foreign_script(reply: str, given: str) -> str:
    extra = _foreign(reply) - _foreign(given)
    return "".join(c for c in reply if c not in extra)


def _values(text: str) -> Counter:
    return Counter(_PROTECTED.findall(text))


def _without_disclaimers(text: str) -> str:
    """Drops only sentences without any number or code, and never the whole reply."""
    lines = []
    for line in text.split("\n"):
        line = _LABEL.sub("", line)
        kept = [s for s in re.split(r"(?<=[.!؟?])\s+", line)
                if not (_DISCLAIMER.search(s.strip()) and not re.search(r"\d", s))]
        if kept or not line.strip():
            lines.append(" ".join(kept).rstrip())
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return result or text.strip()

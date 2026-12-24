"""Small text helpers shared by the knowledge base and the RAG layer."""
import re
from typing import List

_TOKEN = re.compile(r"\w+", re.UNICODE)
# Arabic diacritics (harakat, tanween, shadda, sukun, superscript alef) and tatweel are not \w: left in place they split
# every diacritized word into fragments ("الصِّيَانَةُ" -> "الص", "ي", "ان", "ة"). They carry no meaning for matching.
_ARABIC_MARKS = re.compile("[\u064b-\u065f\u0670\u0640]")
STOPWORDS = frozenset(
    "a an and are as at be by for from has have how i in is it its of on or that the this to was what when "
    "where which who why with you your do does can should".split()
)


def slugify(value: str) -> str:
    """'CT Scanner' / 'ct_scanner' / ' ct-scanner ' -> 'ct-scanner' (case, spaces, underscores, punctuation ignored)."""
    return re.sub(r"[^\w]+", "-", value.strip().lower().replace("_", "-"), flags=re.UNICODE).strip("-")


def tokenize(text: str, drop_stopwords: bool = True) -> List[str]:
    """Lower-cased word tokens with a very light plural stemmer ('alarms' -> 'alarm'). Arabic diacritics and tatweel
    are removed first, so a diacritized word is one token, the same as its plain spelling."""
    out: List[str] = []
    for tok in _TOKEN.findall(_ARABIC_MARKS.sub("", text.lower())):
        if drop_stopwords and tok in STOPWORDS:
            continue
        if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        out.append(tok)
    return out

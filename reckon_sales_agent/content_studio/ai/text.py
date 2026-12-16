"""Language-aware text measures for Bangla and English posts (pure).

* Hard channel limits count code points, which is what the platforms count (X gives Bengali letters weight 1).
* Readability limits ("see more", the recommended length) use ``visible_length``: letters a reader sees. Vowel signs,
  the hasanta (virama), candrabindu, nukta and joiners are not counted, and a consonant joined by a hasanta forms one
  conjunct, so বিদ্যালয় counts as 6, not 9.
* Hashtags keep Bangla vowel signs and conjuncts; joiners (U+200C, U+200D) are removed because several platforms split a
  hashtag at them; a tag of only digits is dropped.
"""

from __future__ import annotations

import re
import unicodedata

VIRAMA = "্"
JOINERS = "‌‍"
_TAG_CHAR = re.compile(r"[^\wঀ-৿]", re.U)
MAX_TAG = 50


def visible_length(text: str) -> int:
    count, after_virama = 0, False
    for ch in text or "":
        if ch in JOINERS or unicodedata.category(ch) in ("Mn", "Mc", "Cf"):
            after_virama = ch == VIRAMA
            continue
        if after_virama and "ঀ" <= ch <= "৿":
            after_virama = False             # the consonant after a hasanta joins the one before it
            continue
        after_virama = False
        count += 1
    return count


def clean_tag(tag: str) -> str:
    """One hashtag word: no #, spaces become _, Bangla marks kept, joiners and symbols dropped; '' if nothing usable."""
    word = str(tag or "").lstrip("#").replace(" ", "_").replace("-", "_")
    word = _TAG_CHAR.sub("", word.replace("‌", "").replace("‍", ""))
    word = word.strip("_")[:MAX_TAG]
    return "" if not word or word.isdigit() else word

"""Entity resolution v2 (pure: no Frappe imports, no database).

Decides whether two lead records describe the same business, and says why.

* **Blocking keys** put each record into a few small buckets (domain, phone, name tokens, area, geohash) so a new
  record is only compared with the records that share a bucket, never with a whole city.
* **Name matching** reads Bangla and English: Bangla letters are transliterated to a Latin skeleton, vowels and
  common spelling variants (Md/Mohammad, w/v, ph/f ...) are folded, and legal suffixes (Ltd, Limited, লিমিটেড, Enterprise)
  are dropped.
* **Address similarity** compares the meaningful words of two addresses (house, road and area numbers count).
* ``score_pair`` returns one confidence (0 to 1) with plain-language reasons. Exact keys (same source reference,
  domain, or phone with a near-identical name) give "exact"; anything else is "fuzzy" and is only ever flagged for a person, never merged.
* ``plan_merge`` works out what a merge moves to the survivor, without touching anything.

Tenant isolation is the caller's job: every pool handed to these functions must already be one Company's records.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from reckon_sales_agent.discovery.normalize import (
    normalize_domain,
    normalize_email,
    normalize_phone,
)

EXACT = "exact"
FUZZY = "fuzzy"
FLAG_THRESHOLD = 0.82      # a fuzzy pair at or above this is shown to a person
STRONG_THRESHOLD = 0.92    # shown first, "very likely the same"
# A shared phone number is only "exact" when the names are also near-identical: switchboards, shared mobiles and
# call centres serve several businesses. Anything lower is a possible match for a person to check.
PHONE_NAME_THRESHOLD = 0.8

# --------------------------------------------------------------------------- transliteration

_BN_VOWELS = {
    "অ": "o", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u", "ঊ": "u", "ঋ": "ri", "এ": "e", "ঐ": "oi", "ও": "o", "ঔ": "ou",
    "া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u", "ৃ": "ri", "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou",
}
_BN_CONSONANTS = {
    "ক": "k", "খ": "kh", "গ": "g", "ঘ": "gh", "ঙ": "ng", "চ": "ch", "ছ": "chh", "জ": "j", "ঝ": "jh", "ঞ": "n",
    "ট": "t", "ঠ": "th", "ড": "d", "ঢ": "dh", "ণ": "n", "ত": "t", "থ": "th", "দ": "d", "ধ": "dh", "ন": "n",
    "প": "p", "ফ": "f", "ব": "b", "ভ": "bh", "ম": "m", "য": "j", "র": "r", "ল": "l", "শ": "sh", "ষ": "sh",
    "স": "s", "হ": "h", "ড়": "r", "ঢ়": "r", "য়": "y", "ৎ": "t", "ং": "ng", "ঃ": "", "ঁ": "", "়": "",
}
_BN_DIGITS = {c: str(i) for i, c in enumerate("০১২৩৪৫৬৭৮৯")}
_VIRAMA = "্"
_BN_RANGE = re.compile("[ঀ-৿]")


def has_bangla(text: str | None) -> bool:
    return bool(_BN_RANGE.search(text or ""))


def transliterate(text: str | None) -> str:
    """Rough Bangla to Latin. Good enough to match names, not to display them."""
    text = unicodedata.normalize("NFC", str(text or ""))
    text = text.replace("য\u09bc", "y").replace("\u09cd\u09af", "")  # য়, and the y-phala
    out: list[str] = []
    for i, ch in enumerate(text):
        if ch in _BN_DIGITS:
            out.append(_BN_DIGITS[ch])
        elif ch in _BN_VOWELS:
            out.append(_BN_VOWELS[ch])
        elif ch == _VIRAMA:
            continue                      # joins the consonants on either side
        elif ch in _BN_CONSONANTS:
            out.append(_BN_CONSONANTS[ch])
            nxt = text[i + 1] if i + 1 < len(text) else ""
            # inherent "o" after a consonant is dropped: it is rarely written in the English spelling
            if nxt in _BN_VOWELS or nxt == _VIRAMA:
                continue
        else:
            out.append(ch)
    return "".join(out)


# --------------------------------------------------------------------------- names

# Words that do not tell one business from another (English, Bangla, and their Latin spellings).
LEGAL_SUFFIXES = {
    "ltd", "limited", "pvt", "private", "plc", "co", "company", "inc", "llc", "corp", "corporation", "llp",
    "the", "and", "bd", "bangladesh", "enterprise", "enterprises", "enterprize", "trading", "traders", "trader",
    "group", "industries", "industry", "store", "stores", "shop", "centre", "center", "agency", "associates",
    "লিমিটেড", "লিঃ", "লি", "প্রাইভেট", "কোম্পানি", "কোম্পানী", "এন্টারপ্রাইজ", "এন্টারপ্রাইজেস", "ট্রেডার্স",
    "ট্রেডিং", "গ্রুপ", "বাংলাদেশ", "স্টোর", "শপ", "এজেন্সি",
}
# Spelling variants folded to one form (applied to Latin tokens after transliteration).
_TOKEN_ALIASES = {
    "md": "muhammad", "mohammad": "muhammad", "mohammed": "muhammad", "mohamed": "muhammad", "mohd": "muhammad",
    "muhammed": "muhammad", "mahammad": "muhammad", "mahmud": "mahmud", "mst": "musammat", "sk": "sheikh",
    "shaikh": "sheikh", "sheik": "sheikh", "rahman": "rahman", "rehman": "rahman", "rahaman": "rahman",
    "intl": "international", "int": "international", "tech": "technology", "technologies": "technology",
    "pharma": "pharmacy", "pharmaceuticals": "pharmacy", "&": "", "n": "",
}
_VOWELS = set("aeiou")


def _fold_latin(token: str) -> str:
    """Skeleton of one Latin word: spelling variants collapse (Sumon/Shumon, Kabir/Qabir, Hossain/Hosain)."""
    t = token.lower()
    t = (t.replace("ph", "f").replace("w", "v").replace("z", "j").replace("q", "k").replace("x", "ks")
         .replace("ck", "k").replace("kh", "k").replace("gh", "g").replace("th", "t").replace("dh", "d")
         .replace("bh", "b").replace("sh", "s").replace("ch", "c").replace("oo", "u").replace("ee", "i")
         .replace("y", "i"))
    t = re.sub(r"(.)\1+", r"\1", t)                      # doubled letters
    if len(t) > 3:
        t = t[0] + re.sub(r"[aeiou]", "", t[1:])         # vowels after the first letter carry little signal
    return t


# Look-alike Cyrillic and Greek letters read as the Latin letter (a spoofed or mis-keyed name still matches).
_CONFUSABLES = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t", "у": "y",
    "х": "x", "і": "i", "ѕ": "s", "ј": "j", "α": "a", "β": "b", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o",
    "ρ": "p", "τ": "t", "υ": "u", "χ": "x", "η": "n",
})
_JOINERS = dict.fromkeys(map(ord, "\u200c\u200d\u2060\ufeff\u00ad"))   # invisible: inside a Bangla word, not a space


def _clean(text: str) -> str:
    """Lower case, punctuation and symbols to spaces; Bangla vowel signs and virama are kept."""
    text = text.lower().translate(_JOINERS).translate(_CONFUSABLES)
    return "".join(" " if unicodedata.category(c)[0] in "PSZC" else c for c in text)


def _domain(record: dict) -> str:
    """Business domain of a record: website first, else the stored domain, both folded (www, case, trailing dot)."""
    return normalize_domain(record.get("website")) or normalize_domain(record.get("domain"))


def name_tokens(name: str | None) -> list[str]:
    """Significant folded tokens of a business name, in order (Bangla transliterated, suffixes dropped)."""
    text = _clean(unicodedata.normalize("NFKC", str(name or "")).replace("&", " and "))
    raw = [w for w in text.split() if w]
    tokens: list[str] = []
    for word in raw:
        if word in LEGAL_SUFFIXES:
            continue
        latin = transliterate(word) if has_bangla(word) else word
        latin = _TOKEN_ALIASES.get(latin, latin)
        if not latin or latin in LEGAL_SUFFIXES:
            continue
        tokens.append(_fold_latin(latin))
    return [t for t in tokens if t]


def name_key(name: str | None) -> str:
    """Order-independent key: sorted folded tokens. Equal keys mean 'same name, spelled differently'."""
    return " ".join(sorted(name_tokens(name)))


def name_similarity(a: str | None, b: str | None) -> float:
    """0 to 1. Handles word order, spelling variants, Bangla vs English and legal suffixes."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    if sorted(ta) == sorted(tb):
        return 1.0
    sa, sb = set(ta), set(tb)
    shared = sa & sb
    # a token also counts when it is a near spelling of one on the other side
    near = 0.0
    for x in sa - shared:
        best = max((SequenceMatcher(None, x, y).ratio() for y in sb - shared), default=0.0)
        near += best if best >= 0.8 else 0.0
    overlap = (len(shared) + near) / max(len(sa | sb) - 0, 1)
    smaller = (len(shared) + near) / min(len(sa), len(sb))
    seq = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    # one-word names must be (nearly) equal; longer names may be a shortened form of the other
    if min(len(sa), len(sb)) == 1 and max(len(sa), len(sb)) > 1:
        smaller *= 0.85
    return round(max(seq, 0.55 * overlap + 0.45 * min(smaller, 1.0) if len(shared) else 0.0, 0.0), 4)


# --------------------------------------------------------------------------- addresses

_ADDRESS_NOISE = {
    "road", "rd", "street", "st", "lane", "ln", "avenue", "ave", "house", "h", "holding", "plot", "floor", "fl",
    "flat", "block", "blk", "sector", "no", "number", "near", "opposite", "beside", "behind", "bazar", "bazaar",
    "dhaka", "bangladesh", "bd", "the", "and", "of", "in", "at", "po", "ps", "thana", "upazila", "district", "division",
    "রোড", "লেন", "বাড়ি", "বাড়ী", "হোল্ডিং", "প্লট", "ব্লক", "সেক্টর", "নম্বর", "নং", "ঢাকা", "বাংলাদেশ", "থানা",
}


def address_tokens(address: str | None) -> list[str]:
    text = _clean(unicodedata.normalize("NFKC", str(address or "")))
    tokens = []
    for w in text.split():
        if w in _ADDRESS_NOISE:
            continue
        w = transliterate(w) if has_bangla(w) else w
        if w:
            tokens.append(w if w.isdigit() else _fold_latin(w))
    return [t for t in tokens if t]


def address_similarity(a: str | None, b: str | None) -> float:
    ta, tb = address_tokens(a), address_tokens(b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    return round(len(sa & sb) / min(len(sa), len(sb)) * 0.6 + len(sa & sb) / len(sa | sb) * 0.4, 4)


def city_key(city: str | None) -> str:
    """Folded city name ('Dhaka', 'ঢাকা' and 'Dhaka City' all compare equal-ish: same skeleton, 'city' dropped)."""
    words = [w for w in _clean(unicodedata.normalize("NFKC", str(city or ""))).split() if w not in ("city", "district")]
    return " ".join(_fold_latin(transliterate(w) if has_bangla(w) else w) for w in words)


def area_key(record: dict) -> str:
    """City plus the first two meaningful address words: a coarse 'same neighbourhood' bucket."""
    city = city_key(record.get("city"))
    words = [t for t in address_tokens(record.get("address")) if not t.isdigit()][:2]
    return (city + "|" + " ".join(words)).strip("|") if city or words else ""


_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"


def geohash(lat, lng, precision: int = 6) -> str:
    """Standard geohash (precision 6 is about 1.2 km). '' when the point is missing or invalid."""
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return ""
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        return ""
    lat_r, lng_r = [-90.0, 90.0], [-180.0, 180.0]
    bits, bit, ch, even, out = 0, 0, 0, True, []
    while len(out) < precision:
        rng, val = (lng_r, lng) if even else (lat_r, lat)
        mid = (rng[0] + rng[1]) / 2
        if val >= mid:
            ch |= 1 << (4 - bit)
            rng[0] = mid
        else:
            rng[1] = mid
        even = not even
        bit += 1
        bits += 1
        if bit == 5:
            out.append(_B32[ch])
            bit, ch = 0, 0
    return "".join(out)


# --------------------------------------------------------------------------- blocking

def blocking_keys(record: dict) -> set[str]:
    """Buckets a record belongs to. Two records can only be candidates if they share a bucket."""
    keys: set[str] = set()
    domain = _domain(record)
    if domain:
        keys.add(f"domain:{domain}")
    phone = record.get("normalized_phone") or normalize_phone(record.get("phone"))
    if phone:
        keys.add(f"phone:{phone}")
        keys.add(f"phone8:{phone[-8:]}")                  # same line written with a different prefix
    tokens = name_tokens(record.get("business_name"))
    area = area_key(record)
    city = city_key(record.get("city"))
    if tokens:
        keys.add(f"name:{' '.join(sorted(tokens))}")
        for tok in tokens:
            if len(tok) >= 3:
                keys.add(f"tok:{tok}|{city}")             # one distinctive word in the same city
        if len(tokens) >= 2:
            keys.add(f"pair:{' '.join(sorted(tokens[:2]))}")
    if area:
        keys.add(f"area:{area}")
    gh = geohash(record.get("latitude"), record.get("longitude"))
    if gh:
        keys.add(f"geo:{gh}")
    return keys


# --------------------------------------------------------------------------- scoring


@dataclass
class PairScore:
    confidence: float
    level: str                                   # "exact" | "fuzzy" | "none"
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"confidence": self.confidence, "level": self.level, "reasons": list(self.reasons)}


def _same_phone(a: dict, b: dict) -> bool:
    pa = a.get("normalized_phone") or normalize_phone(a.get("phone"))
    pb = b.get("normalized_phone") or normalize_phone(b.get("phone"))
    return bool(pa and pb and pa == pb)


def score_pair(a: dict, b: dict) -> PairScore:
    """Confidence that records ``a`` and ``b`` are the same business, with reasons a person can read."""
    reasons: list[str] = []
    if a.get("source_connector") and a.get("external_id") and (
            a.get("source_connector"), a.get("external_id")) == (b.get("source_connector"), b.get("external_id")):
        return PairScore(1.0, EXACT, ["Same source record"])
    da, db = _domain(a), _domain(b)
    name_sim = name_similarity(a.get("business_name"), b.get("business_name"))
    if da and da == db:
        reasons.append(f"Same website ({da})")
        return PairScore(1.0, EXACT, reasons + ([f"Name matches ({name_sim:.0%})"] if name_sim >= 0.5 else []))
    if _same_phone(a, b):
        same_email = bool(a.get("email") and b.get("email")
                          and normalize_email(a.get("email")) == normalize_email(b.get("email")))
        if name_sim >= PHONE_NAME_THRESHOLD or (same_email and name_sim >= 0.5):
            why = ["Same phone number"] + (["Same email address"] if same_email else [])
            return PairScore(1.0, EXACT, why + [f"Name matches ({name_sim:.0%})"])
        note = ("Names are only partly alike, so a person should check" if name_sim >= 0.5
                else "Names differ, so a person should check")
        return PairScore(0.9, FUZZY, ["Same phone number", note])
    city_a, city_b = city_key(a.get("city")), city_key(b.get("city"))
    same_city = bool(city_a and city_a == city_b)
    addr = address_similarity(a.get("address"), b.get("address"))
    geo_close = bool(geohash(a.get("latitude"), a.get("longitude"), 7)
                     and geohash(a.get("latitude"), a.get("longitude"), 7) == geohash(b.get("latitude"), b.get("longitude"), 7))
    if name_sim < 0.6:
        return PairScore(round(name_sim * 0.5, 4), "none", [])
    score = name_sim * 0.72
    reasons.append(f"Name looks {'identical' if name_sim >= 0.99 else 'alike'} ({name_sim:.0%})")
    if has_bangla(a.get("business_name")) != has_bangla(b.get("business_name")):
        reasons.append("Bangla and English spellings")
    if name_key(a.get("business_name")) == name_key(b.get("business_name")) != "":
        reasons.append("Same words after removing Ltd, Enterprise and spelling differences")
    if same_city:
        score += 0.10
        reasons.append("Same city")
    elif city_a and city_b:
        score -= 0.20
        reasons.append("Different cities")
    if addr >= 0.5:
        score += 0.18 * min(addr, 1.0)
        reasons.append(f"Address looks alike ({addr:.0%})")
    elif addr and addr < 0.2 and a.get("address") and b.get("address"):
        score -= 0.08
        reasons.append("Addresses differ")
    if geo_close:
        score += 0.08
        reasons.append("Within about 150 m")
    return PairScore(round(max(0.0, min(score, 0.99)), 4), FUZZY if score >= FLAG_THRESHOLD else "none", reasons)


def phone_exact_match(fields: dict, rows: list[dict]) -> str | None:
    """Name of the first row that shares the phone AND is the same business by ``score_pair`` (pure)."""
    for row in rows:
        if score_pair(fields, row).level == EXACT:
            return row["name"]
    return None


@dataclass
class Candidate:
    name: str
    confidence: float
    level: str
    reasons: list[str]

    def as_dict(self) -> dict:
        return {"name": self.name, "confidence": self.confidence, "level": self.level, "reasons": list(self.reasons)}


def rank_candidates(record: dict, pool: list[dict], exclude: str | None = None,
                    min_confidence: float = FLAG_THRESHOLD, limit: int = 10) -> list[Candidate]:
    """Score ``record`` against the pool rows that share a blocking bucket; best first.

    Pool rows need a ``name`` (the prospect id) plus the record fields. A pool row that shares no bucket is never
    scored, so cost grows with bucket size and not with the number of leads.
    """
    mine = blocking_keys(record)
    found: list[Candidate] = []
    for row in pool:
        if row.get("name") == exclude or not (mine & blocking_keys(row)):
            continue
        s = score_pair(record, row)
        if s.level != "none" and s.confidence >= min_confidence:
            found.append(Candidate(row["name"], s.confidence, s.level, s.reasons))
    found.sort(key=lambda c: (-c.confidence, c.name))
    return found[:limit]


# --------------------------------------------------------------------------- merge planning

FILL_FIELDS = ("website", "email", "phone", "address", "industry", "city", "country", "contact_name",
               "social_profiles", "domain", "rating", "review_count")
# Small Text fields whose lines are unioned.
LINE_FIELDS = ("sources_seen", "tags")


def split_lines(value: str | None) -> list[str]:
    parts = re.split(r"[\n,]+", str(value or ""))
    return [p.strip() for p in parts if p.strip()]


def union_lines(*values: str | None, sep: str = "\n") -> str:
    seen: dict[str, str] = {}
    for value in values:
        for item in split_lines(value):
            seen.setdefault(item.lower(), item)
    return sep.join(seen.values())


def merge_provenance(survivor_json: str | None, loser_json: str | None) -> str:
    """Survivor's provenance wins per field; the loser fills the fields the survivor has none for."""
    def load(raw):
        try:
            data = json.loads(raw or "{}")
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    merged = load(loser_json)
    merged.update(load(survivor_json))
    return json.dumps(merged, sort_keys=True)


def combine_notes(survivor_notes: str | None, loser_notes: str | None, loser_name: str) -> str:
    loser_notes = (loser_notes or "").strip()
    survivor_notes = (survivor_notes or "").strip()
    if not loser_notes or loser_notes in survivor_notes:
        return survivor_notes
    block = f"[From {loser_name}] {loser_notes}"
    return f"{survivor_notes}\n{block}".strip()


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def plan_merge(survivor: dict, loser: dict) -> dict:
    """What a merge changes on the survivor: {"set": {field: new}, "before": {field: old}}.

    Nothing a person entered on the survivor is overwritten: scalar fields are only filled when empty; lines
    (sources, tags) are unioned; notes are appended; provenance is combined; the CRM links and latest research
    are taken from the loser only when the survivor has none. ``before`` holds the survivor's old values for undo.
    """
    changes: dict = {}
    for f in FILL_FIELDS:
        if _blank(survivor.get(f)) and not _blank(loser.get(f)):
            changes[f] = loser[f]
    for f in LINE_FIELDS:
        merged = union_lines(survivor.get(f), loser.get(f), sep="\n" if f == "sources_seen" else ", ")
        if merged != (survivor.get(f) or ""):
            changes[f] = merged
    prov = merge_provenance(survivor.get("provenance_json"), loser.get("provenance_json"))
    if prov != "{}" and prov != (survivor.get("provenance_json") or ""):
        changes["provenance_json"] = prov
    for f in ("review_notes", "identity_notes"):
        merged = combine_notes(survivor.get(f), loser.get(f), loser.get("name") or "duplicate")
        if merged != (survivor.get(f) or "").strip():
            changes[f] = merged
    for f in ("crm_organization", "crm_lead", "latest_research", "latest_qualification", "sales_owner"):
        if not survivor.get(f) and loser.get(f):
            changes[f] = loser[f]
    if loser.get("do_not_contact") and not survivor.get("do_not_contact"):
        changes["do_not_contact"] = 1       # an opt-out is never lost in a merge
    for f in ("first_seen",):
        if loser.get(f) and (not survivor.get(f) or str(loser[f]) < str(survivor[f])):
            changes[f] = loser[f]
    return {"set": changes, "before": {k: survivor.get(k) for k in changes}}


# --------------------------------------------------------------------------- batch scan

MAX_BUCKET = 150   # a bucket bigger than this is too generic to say anything (e.g. one common word)


def find_duplicate_pairs(rows: list[dict], min_confidence: float = FLAG_THRESHOLD) -> list[tuple[str, str, PairScore]]:
    """(later row, earlier row, score) for every likely duplicate pair in ``rows`` (oldest first, one Company).

    Rows are only compared inside shared blocking buckets, so a 50,000-lead Company is not an n-squared scan.
    """
    buckets: dict[str, list[int]] = {}
    keys = [blocking_keys(r) for r in rows]
    for i, ks in enumerate(keys):
        for k in ks:
            if k.startswith(("area:", "geo:")):
                continue                       # too coarse on their own; they help rank_candidates only
            buckets.setdefault(k, []).append(i)
    best: dict[int, tuple[int, PairScore]] = {}
    done: set[tuple[int, int]] = set()
    for members in buckets.values():
        if len(members) < 2 or len(members) > MAX_BUCKET:
            continue
        for pos, j in enumerate(members):
            for i in members[:pos]:
                if (i, j) in done:
                    continue
                done.add((i, j))
                s = score_pair(rows[j], rows[i])
                if s.level != "none" and s.confidence >= min_confidence and (j not in best or s.confidence > best[j][1].confidence):
                    best[j] = (i, s)
    return [(rows[j]["name"], rows[i]["name"], s) for j, (i, s) in sorted(best.items())]


def plan_undo(log: dict, survivor_now: dict) -> dict:
    """Which survivor fields an undo may put back: only those still holding what the merge wrote.

    A field a person edited after the merge is left alone and reported in ``kept``.
    """
    restore, kept = {}, []
    for f, after in (log.get("after") or {}).items():
        if _same(survivor_now.get(f), after):
            restore[f] = (log.get("before") or {}).get(f)
        else:
            kept.append(f)
    return {"restore": restore, "kept": kept}


def _same(a, b) -> bool:
    return str(a if a is not None else "") == str(b if b is not None else "")

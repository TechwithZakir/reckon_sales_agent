"""The words on the public Help Center pages, in English and Bangla. Pure. Owner: CA4.

The public pages do not use the Desk translation files (a visitor has no Desk language): the language is the page's own
language, taken from the address. Plain words, no jargon.
"""

from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "search_label": "Search for answers", "search_placeholder": "Search for answers", "search_button": "Search",
        "browse": "Browse by topic", "popular": "Articles", "results_for": "Results for", "no_results":
        "We could not find an answer. Try different words, or contact us.", "contact": "Contact us",
        "helpful_q": "Was this article helpful?", "yes": "Yes", "no": "No", "thanks": "Thank you for your feedback.",
        "already": "You have already answered today. Thank you.", "related": "Related articles", "back": "Back to the help center",
        "updated": "Last updated", "language": "Language", "not_found": "We could not find that page.",
        "not_found_help": "It may have moved or been removed. Go back to the help center and search for what you need.",
        "empty": "There are no articles here yet.", "skip": "Skip to content", "articles": "articles", "article": "article",
        "comment_placeholder": "Tell us more (optional)", "send": "Send", "error": "Something went wrong. Please try again.",
        "searching": "Searching…",
    },
    "bn": {
        "search_label": "উত্তর খুঁজুন", "search_placeholder": "উত্তর খুঁজুন", "search_button": "খুঁজুন",
        "browse": "বিষয় অনুযায়ী দেখুন", "popular": "প্রবন্ধ", "results_for": "যার ফলাফল", "no_results":
        "কোনো উত্তর পাওয়া যায়নি। অন্য শব্দ দিয়ে চেষ্টা করুন, অথবা আমাদের সাথে যোগাযোগ করুন।", "contact": "যোগাযোগ করুন",
        "helpful_q": "এই লেখাটি কি কাজে লেগেছে?", "yes": "হ্যাঁ", "no": "না", "thanks": "আপনার মতামতের জন্য ধন্যবাদ।",
        "already": "আপনি আজ ইতিমধ্যে উত্তর দিয়েছেন। ধন্যবাদ।", "related": "সম্পর্কিত লেখা", "back": "সহায়তা কেন্দ্রে ফিরে যান",
        "updated": "সর্বশেষ হালনাগাদ", "language": "ভাষা", "not_found": "এই পাতাটি পাওয়া যায়নি।",
        "not_found_help": "পাতাটি হয়তো সরানো হয়েছে বা মুছে গেছে। সহায়তা কেন্দ্রে ফিরে গিয়ে খুঁজে দেখুন।",
        "empty": "এখানে এখনো কোনো লেখা নেই।", "skip": "মূল অংশে যান", "articles": "টি লেখা", "article": "টি লেখা",
        "comment_placeholder": "আরও জানান (ঐচ্ছিক)", "send": "পাঠান", "error": "কিছু একটা ভুল হয়েছে। আবার চেষ্টা করুন।",
        "searching": "খোঁজা হচ্ছে…",
    },
}
LOCALE_NAMES = {"en": "English", "bn": "বাংলা"}


def strings_for(locale: str) -> dict[str, str]:
    base = STRINGS["en"]
    return {**base, **STRINGS.get(locale, {})}

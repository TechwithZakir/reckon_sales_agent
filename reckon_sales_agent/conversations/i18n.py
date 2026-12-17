"""Show text in the person's language: translated where the response is built, never at import time.

Services raise and store plain English (a message record's reason stays English in the database). A sentence that
carries a value is a ``Msg``: an ordinary ``str`` (so logs, tests and comparisons see the English) that also keeps its
``{0}`` template and values, so one Bangla row fits any value. ``shown`` is what every API response runs a sentence
through, using the language of the request that is being answered."""
from __future__ import annotations


class Msg(str):
    """English text that remembers its template (``{0}`` style) and values, so it can be translated whole."""

    template: str
    args: tuple

    def __new__(cls, template: str, *args):
        text = template.format(*args) if args else template
        obj = super().__new__(cls, text)
        obj.template, obj.args = template, args
        return obj

    @classmethod
    def join(cls, *parts, sep: str = " ") -> Msg:
        obj = super().__new__(cls, sep.join(str(p) for p in parts))
        obj.template, obj.args, obj.parts, obj.sep = None, (), parts, sep
        return obj


def _translate(text: str) -> str:
    import frappe

    try:
        return frappe._(text)
    except Exception:  # no request language yet (a background job): the English stands
        return text


def shown(text):
    """The sentence in the request's language. Non-text is returned untouched; a value inside a ``Msg`` is kept as it is."""
    if not isinstance(text, str) or not text:
        return text
    if isinstance(text, Msg):
        if getattr(text, "parts", None) is not None:
            return text.sep.join(str(shown(p)) for p in text.parts)
        args = tuple(shown(a) if isinstance(a, str) else a for a in text.args)
        try:
            return _translate(text.template).format(*args)
        except (IndexError, KeyError, ValueError):
            return str(text)
    return _translate(text)

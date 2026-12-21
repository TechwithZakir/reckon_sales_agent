import frappe, json, time, sys
frappe.init(site="erpdev.reckon.tech", sites_path="."); frappe.connect(); frappe.set_user("Administrator")
CO = "Reckon Technologies Ltd."
PRICE = {"claude-fable-5-2": (8, 40), "claude-opus-5-5": (4, 20), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (0.10, 0.50)}
CALLS = []
def _patch():
    import anthropic.resources.beta.messages as bm, anthropic.resources.messages as m
    for cls in (bm.Messages, m.Messages):
        orig = cls.create
        def wrap(self, *a, __o=orig, **k):
            t = time.time(); r = __o(self, *a, **k)
            u = getattr(r, "usage", None)
            CALLS.append({"model": k.get("model"), "in": getattr(u, "input_tokens", 0) or 0, "out": getattr(u, "output_tokens", 0) or 0, "s": round(time.time() - t, 2), "stop": getattr(r, "stop_reason", "")})
            return r
        cls.create = wrap
_patch()
def cost(calls):
    return sum(c["in"] * PRICE.get(c["model"], (0, 0))[0] / 1e6 + c["out"] * PRICE.get(c["model"], (0, 0))[1] / 1e6 for c in calls)
def mark(): return len(CALLS)
def since(i):
    c = CALLS[i:]; return {"calls": len(c), "in": sum(x["in"] for x in c), "out": sum(x["out"] for x in c), "secs": round(sum(x["s"] for x in c), 2), "usd": round(cost(c), 5), "models": sorted({x["model"] for x in c})}
def llm_with(model, effort=None, company=CO):
    from reckon_sales_agent.providers.factory import get_llm
    l = get_llm(company)
    if l is None: raise SystemExit("get_llm returned None")
    l.model = model
    if effort: l.effort = effort
    return l
import os
def force_model(model=None, effort=None):
    from reckon_sales_agent.providers import llm as L
    if getattr(L.ClaudeProvider, "_patched", False): L.ClaudeProvider._fm = (model, effort); return
    o = L.ClaudeProvider.__init__
    def init(self, *a, **k):
        o(self, *a, **k)
        m, e = L.ClaudeProvider._fm
        if m: self.model = m
        if e: self.effort = e
    L.ClaudeProvider.__init__ = init; L.ClaudeProvider._patched = True; L.ClaudeProvider._fm = (model, effort)

_UNSUPPORTED_KEYS = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength",
                     "maxItems", "uniqueItems", "minProperties", "maxProperties")


_HINTS = {"maxLength": "At most {} characters", "minLength": "At least {} characters", "maxItems": "At most {} items",
          "minItems": "At least {} items", "minimum": "Not below {}", "maximum": "Not above {}"}


def strict_schema(schema):
    """A copy of ``schema`` that Anthropic structured output accepts: every object has ``additionalProperties: false``,
    ``oneOf`` becomes ``anyOf`` and the constraints it rejects (number and string limits, ``minItems`` above 1) are dropped.
    Live (erpdev, Dec 2026): every skill whose schema lacked ``additionalProperties: false`` got a 400 and the assistant
    handed over. The caller still validates the reply against the original schema, so no check is lost."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    hints = []
    for key, value in schema.items():
        if key in _UNSUPPORTED_KEYS and not isinstance(value, dict):
            if key in _HINTS:
                hints.append(_HINTS[key].format(value))
            continue
        if key == "minItems" and isinstance(value, int) and value > 1:
            hints.append(_HINTS["minItems"].format(value))
            continue
        if key == "oneOf":
            key = "anyOf"
        if key in ("properties", "$defs", "definitions") and isinstance(value, dict):
            out[key] = {name: strict_schema(sub) for name, sub in value.items()}
        else:
            out[key] = strict_schema(value) if key not in ("enum", "const", "default", "required", "examples") else value
    if hints and out.get("type") != "object":
        # The limit is no longer enforced by the API, so tell the model in words (live: without this, replies went over
        # the length limit and failed the app's own check).
        out["description"] = (str(out.get("description") or "").strip() + " " + "; ".join(hints) + ".").strip()
    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
    return out
def _install_strict():
    from reckon_sales_agent.providers import llm as L
    if getattr(L.ClaudeProvider, "_strict", False): return
    o = L.ClaudeProvider.complete_json
    L.ClaudeProvider.complete_json = lambda self, system, user, schema, max_tokens=4000: o(self, system, user, strict_schema(schema), max_tokens)
    L.ClaudeProvider._strict = True
_install_strict()   # stands in for the fix in providers/llm.py until it is deployed

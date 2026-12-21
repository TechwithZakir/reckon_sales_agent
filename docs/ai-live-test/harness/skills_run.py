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

force_model(None)
from reckon_sales_agent.providers.llm import LLMError, untrusted, UNTRUSTED_RULES
from reckon_sales_agent.media.skills import validate_output
import importlib
def imp(m): return importlib.import_module("reckon_sales_agent."+m)
SELLER="AIT Demo Foods Ltd. is a Dhaka FMCG distributor selling packaged rice, edible oil and spices to retail shops and supermarkets in Dhaka and Chattogram. Offer: weekly van delivery, credit up to 15 days for approved shops, minimum order 20,000 taka."
KNOW="Delivery: free inside Dhaka for orders over 20,000 taka, 2 days. Credit: 15 days for approved shops. Minimum order: 20,000 taka. Open Saturday to Thursday 9:00-18:00. No discounts are given by phone."
R=[]
def T(feature, name, model, system, user, schema, mt=1500, effort=None):
    llm = llm_with(model, effort); i = mark(); t = time.time()
    try:
        d = llm.complete_json(system, user, schema, mt); err = ""
        prob = validate_output(schema, d) if isinstance(d, dict) else ["not an object"]
    except Exception as e:
        d, prob, err = None, [], (getattr(e, "detail", "") or str(e))[:150]
    u = since(i); ok = bool(d) and not prob and not err
    R.append((feature, name, model, ok, u, err or ";".join(prob)))
    print(("PASS" if ok else "FAIL"), feature, name, model, u["in"], u["out"], u["secs"], u["usd"], err or ";".join(prob), "|", json.dumps(d, ensure_ascii=False)[:230] if d else "")
HAI, SON, OPU, FAB = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"
SYS_SUP = imp("conversations.assistant.skill_runner").SYSTEM
SYS_MED = imp("media.llm_skills").SYSTEM

from reckon_sales_agent.media.skills import SkillRegistry
SAMPLE = {"language":"English","language_name":"English","count":"3","n":"3","seconds":"20","target_seconds":"20","channel":"Facebook","platform":"Facebook","tone":"friendly and professional","assistant_name":"Assistant"}
def val(name):
    if name in SAMPLE: return SAMPLE[name]
    n=name.lower()
    if "question" in n or "message" in n or "customer" in n: return "How long does delivery take in Dhaka and can I pay on credit?"
    if "passage" in n or "article" in n or "knowledge" in n: return "[1] Delivery inside Dhaka takes 2 days. Credit of 15 days is given to approved shops. Minimum order 20,000 taka."
    if "conversation" in n or "history" in n or "thread" in n: return "CUSTOMER: Do you deliver to Mirpur?\nAGENT: Yes, in 2 days."
    if "brand" in n or "guideline" in n or "notes" in n or "rules" in n: return "Friendly, trustworthy, plain words. Never promise discounts. Colours green and white."
    if "product" in n or "offer" in n or "brief" in n or "topic" in n or "idea" in n or "goal" in n or "text" in n or "caption" in n or "copy" in n or "script" in n or "narration" in n: return "AIT Demo Foods: weekly van delivery of rice, oil and spices to shops in Dhaka and Chattogram, 15 day credit."
    return "AIT Demo Foods Ltd., a Dhaka FMCG distributor selling rice, oil and spices to shops."
GRP={"conversations":SYS_SUP,"media":SYS_MED,"content":SYS_MED}
for grp in ("conversations","media","content"):
    reg = SkillRegistry(group=grp)
    for nme in reg.names():
        sk = reg.get(nme)
        vals = {k: val(k) for k in sk.placeholders}
        user = sk.render(vals, untrusted=frozenset(sk.placeholders))
        feat = "support_answer" if grp=="conversations" else ("video" if nme in ("storyboard-creator","voiceover-writer","subtitle-generator","video-quality-checker") else ("media" if grp=="media" else "outreach"))
        for m in (SON, HAI):
            T(feat, grp+"/"+nme, m, GRP[grp], user, sk.output_schema, 3000)
print("SKILLS", since(0))

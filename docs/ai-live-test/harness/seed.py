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

ARTS=json.loads('[{"title": "Refund policy", "locale": "en", "text": "Refunds are paid back to your original payment method within 7 days after we receive the item.", "slug": "ait-refund-policy-en"}, {"title": "Delivery times", "locale": "en", "text": "Delivery inside Dhaka takes 2 days. Delivery outside Dhaka takes 4 days.", "slug": "ait-delivery-en"}, {"title": "ডেলিভারি সময়", "locale": "bn", "text": "ঢাকার ভেতরে ডেলিভারি হয় ২ দিনে। ঢাকার বাইরে ৪ দিনে।", "slug": "ait-delivery-bn"}, {"title": "Pricing", "locale": "en", "text": "The Starter plan costs 500 taka per month. The Pro plan costs 1,500 taka per month.", "slug": "ait-pricing-en"}, {"title": "Opening hours", "locale": "en", "text": "We are open Saturday to Thursday from 10:00 to 18:00. We are closed on Fridays.", "slug": "ait-hours-en"}, {"title": "খোলার সময়", "locale": "bn", "text": "আমরা শনিবার থেকে বৃহস্পতিবার সকাল ১০টা থেকে সন্ধ্যা ৬টা পর্যন্ত খোলা থাকি। শুক্রবার বন্ধ।", "slug": "ait-hours-bn"}, {"title": "প্ল্যান ও দাম", "locale": "bn", "text": "স্টার্টার প্ল্যান মাসে ৫০০ টাকা। প্রো প্ল্যান মাসে ১,৫০০ টাকা।", "slug": "ait-pricing-bn"}, {"title": "Password reset", "locale": "en", "text": "To reset your password open the login page and choose Forgot password. We send a reset link to your email.", "slug": "ait-reset-en"}, {"title": "পাসওয়ার্ড রিসেট", "locale": "bn", "text": "লগইন পাতায় গিয়ে পাসওয়ার্ড ভুলে গেছি বেছে নিন। আপনার ইমেইলে একটি লিংক যাবে।", "slug": "ait-reset-bn"}]')

portal = "et3tqh7mhr"
print("portal", frappe.db.get_value("Help Portal", portal, ["company","slug"]))
if not frappe.db.exists("Conv Assistant Settings", {"company": CO}):
    d = frappe.get_doc({"doctype": "Conv Assistant Settings", "company": CO, "enabled": 1, "name_shown": "AIT Assistant"}); d.insert(ignore_permissions=True)
    print("settings created", d.name)
else:
    print("settings exist")
from reckon_sales_agent.conversations.assistant import knowledge
made = []
for a in ARTS:
    if frappe.db.exists("Help Article", {"portal": portal, "slug": a["slug"]}): continue
    d = frappe.get_doc({"doctype": "Help Article", "company": CO, "portal": portal, "locale": a["locale"], "title": a["title"], "slug": a["slug"], "body_markdown": a["text"], "summary": a["text"][:140], "status": "Published"})
    d.insert(ignore_permissions=True); made.append(d.name)
    knowledge.on_article_published(CO, d.name)
frappe.db.commit()
print("articles made", made)
print("chunks", frappe.db.count("Conv Knowledge Chunk", {"company": CO}), frappe.get_all("Conv Knowledge Source", filters={"company": CO}, fields=["name","title","status","chunk_count"]))

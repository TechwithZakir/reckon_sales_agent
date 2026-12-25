"""Smoke test on a real site (CI): ``bench --site <site> execute reckon_sales_agent.ci_smoke.run``.

It catches what the database-free unit tests cannot: a DocType that does not migrate, a field name a query uses that
does not exist, an API that fails when it runs against real tables. It creates one test Company, loads every page's
API once, and walks one conversation end to end (a website chat in, assignment, tag, status, a person's reply in
dry run). No network calls: outbound stays in dry run and the AI is off.
"""

from __future__ import annotations

import json

import frappe

COMPANY = "CI Smoke Ltd"


def _company() -> str:
    # A CI site skips ERPNext's setup wizard, whose fixtures a Company needs (e.g. Warehouse Type "Transit").
    if not frappe.db.exists("Warehouse Type", "Transit"):
        from erpnext.setup.setup_wizard.operations.install_fixtures import install

        install("Bangladesh")
        frappe.db.commit()
    if not frappe.db.exists("Company", COMPANY):
        frappe.get_doc({"doctype": "Company", "company_name": COMPANY, "abbr": "CIS", "default_currency": "BDT",
                        "country": "Bangladesh"}).insert(ignore_permissions=True)
        frappe.db.commit()  # a failing check rolls back; it must never take the test Company with it
    return COMPANY


def _leadcapture_check(company: str) -> None:
    """Save to Reckon on the real database: token issue and sign-in, a capture, its replay, a duplicate, revoke."""
    from reckon_sales_agent.leadcapture import service, store
    from reckon_sales_agent.leadcapture.errors import CaptureError

    # The CI Company has no subscription: list it as the vendor's own company (rolled back with the other checks).
    frappe.db.set_single_value("Sales Agent Platform Settings", "internal_companies", company)
    frappe.clear_document_cache("Sales Agent Platform Settings", "Sales Agent Platform Settings")
    frappe.db.set_value("Sales Agent Settings", company, "leadcapture_enabled", 1)
    issued = store.issue(company, "Administrator", "CI laptop", frappe.utils.now_datetime())
    header = f"Bearer {issued['token']}"
    caller = service.authenticate(header, "127.0.0.1")
    assert caller.company == company, caller
    key = "ci-" + frappe.generate_hash(length=10)
    name = "CI Capture " + frappe.generate_hash(length=6)
    with service.acting_as("Administrator"):
        first = service.capture(caller, key, {"business_name": name, "city": "Dhaka", "website": "https://ci-capture.example.com"})
        assert first["result"] == "created" and first["review_status"] == "Pending", first
        again = service.capture(caller, key, {"business_name": name, "city": "Dhaka", "website": "https://ci-capture.example.com"})
        assert again["replayed"] and again["prospect"] == first["prospect"], again
        dup = service.capture(caller, key + "b", {"business_name": name + " Ltd", "website": "https://www.ci-capture.example.com/x"})
        assert dup["result"] == "duplicate", dup
        assert service.lookup(caller, {"domain": "ci-capture.example.com"})["already_saved"]
    row = frappe.db.get_value("Sales Prospect", first["prospect"], ["company", "source_type", "capture_method", "captured_by"], as_dict=True)
    assert (row.company, row.source_type, row.capture_method, row.captured_by) == (company, "extension", "manual", "Administrator"), row
    assert store.revoke(issued["token_id"], "Administrator", "ci", frappe.utils.now_datetime())
    try:
        service.authenticate(header, "127.0.0.1")
        raise AssertionError("a revoked token still signed in")
    except CaptureError as exc:
        assert exc.code == "invalid_token"


def run() -> None:
    from reckon_sales_agent import api, api_agent_studio, api_channels, api_conversations, api_setup
    from reckon_sales_agent.agents.chat import receive_chat
    from reckon_sales_agent.constants import COMPANY_DOCTYPES
    from reckon_sales_agent.usage import get_settings

    frappe.set_user("Administrator")
    company = _company()
    frappe.form_dict["company"] = company  # the system provider acting for this Company
    settings = get_settings(company)
    settings.db_set({"outbound_enabled": 0, "ai_enabled": 0, "webchat_enabled": 1, "chat_agents": "Administrator"})
    failures = []

    def check(label, fn):
        try:
            fn()
            print(f"ok   {label}")
        except Exception as exc:  # report every failure, then fail once
            frappe.db.rollback()
            failures.append(f"{label}: {exc!r}")
            print(f"FAIL {label}: {exc!r}")

    for doctype in COMPANY_DOCTYPES:
        check(f"meta {doctype}", lambda d=doctype: frappe.get_meta(d) and frappe.db.count(d))
    check("Agent Studio state", api_agent_studio.state)
    check("Get started status", api_setup.status)
    check("Campaign Analytics", lambda: api.analytics_dashboard(30))
    check("Channels overview", api_channels.overview)
    check("Limits panel", lambda: __import__("reckon_sales_agent.api_limits", fromlist=["overview"]).overview())
    check("Conversations list", api_conversations.threads)
    def leadcapture():
        try:
            _leadcapture_check(company)
        finally:
            # Signing in a token switches the user, which clears the acting Company the next checks rely on.
            frappe.set_user("Administrator")
            frappe.form_dict["company"] = company

    check("Save to Reckon capture", leadcapture)
    check("Integration panel save", lambda: api_channels.save_settings(
        {"calling_hours": "09:00-20:00", "sms_provider": "BulkSMSBD", "sms_api_key": ""}))

    def conversation():
        name = receive_chat(company, "Web Chat", "web", "c" * 32, "Do you deliver to Chattogram?",
                            f"web:ci:{frappe.generate_hash(length=8)}", contact_name="CI Visitor")
        prospect = frappe.db.get_value("Sales Chat Message", name, "prospect")
        thread = api_conversations.thread(prospect)
        assert thread["conversation"]["status"] == "Open", thread["conversation"]
        api_conversations.tag(prospect, "vip")
        api_conversations.set_mode(prospect, "Suggest only")
        assert "vip" in api_conversations.thread(prospect)["conversation"]["tags"]
        from reckon_sales_agent.agents.ownership import owner_for, reassign

        reassign(company, prospect, "Administrator")  # the whole lead follows its owner
        assert frappe.db.get_value("Sales Prospect", prospect, "sales_owner") == "Administrator"
        assert owner_for(prospect) == "Administrator"
        from reckon_sales_agent.agents.omni import compose

        # The CI Company has no subscription, so the approved reply waits ("Approved") instead of a dry run.
        status = compose(prospect, "Web Chat", "Yes, we deliver to Chattogram.")
        assert status in ("Dry Run", "Approved"), status
        assert api_conversations.thread(prospect)["conversation"]["ai_mode"] == "Human only"
        api_conversations.set_status(prospect, "Resolved")

    check("Conversation end to end", conversation)

    def isolation():
        # Two Companies on one site. The check runs as a real user of the other Company (not Administrator, who sees
        # everything): that user must neither list nor open a lead of the first Company.
        other = "CI Smoke Other Ltd"
        if not frappe.db.exists("Company", other):
            frappe.get_doc({"doctype": "Company", "company_name": other, "abbr": "CIO", "default_currency": "BDT",
                            "country": "Bangladesh"}).insert(ignore_permissions=True)
        get_settings(other)
        user = "ci-other-company@example.com"
        if not frappe.db.exists("User", user):
            frappe.get_doc({"doctype": "User", "email": user, "first_name": "CI Other", "send_welcome_email": 0,
                            "roles": [{"role": "Reckon Sales Agent User"}]}).insert(ignore_permissions=True)
        if not frappe.db.exists("Tenant User Assignment", {"user": user}):
            frappe.get_doc({"doctype": "Tenant User Assignment", "user": user, "company": other, "active": 1,
                            "is_default": 1}).insert(ignore_permissions=True)
        name = receive_chat(company, "Web Chat", "web", "d" * 32, "Who are you?",
                            f"web:iso:{frappe.generate_hash(length=8)}", contact_name="Isolation Visitor")
        prospect = frappe.db.get_value("Sales Chat Message", name, "prospect")
        frappe.set_user(user)
        try:
            try:
                listed = [row["prospect"] for row in api_conversations.threads()]
            except frappe.PermissionError:
                listed = []  # no Sales Agent subscription in CI: the desk refuses the list outright, which is also isolation
            assert prospect not in listed, "another Company's lead is listed"
            try:
                api_conversations.thread(prospect)
            except Exception:
                pass  # refused, as it should be
            else:
                raise AssertionError("another Company's lead opened")
        finally:
            frappe.set_user("Administrator")

    check("Companies stay separate", isolation)

    def attachments():
        # Frappe files every attachment under the shared Home/Attachments. A Company's file must be accepted there (ERPNext's
        # stock repost attaches one as Administrator) and still be invisible to the other Company.
        from erpnext.stock.stock_ledger import create_file
        from frappe.core.api.file import create_new_folder

        other, user = "CI Smoke Other Ltd", "ci-other-company@example.com"
        shared = frappe.db.get_value("File", {"is_attachments_folder": 1})
        ours = frappe.get_doc("Warehouse", {"company": company})
        theirs = frappe.get_doc("Warehouse", {"company": other})

        def attach(record):
            url = create_file(record, frappe.safe_encode(frappe.generate_hash(length=20)))
            return frappe.get_doc("File", {"file_url": url})

        stored = attach(ours)
        assert (stored.folder, stored.rsa_company) == (shared, company), (stored.folder, stored.rsa_company)
        assert not frappe.db.get_value("File", shared, "rsa_company"), "the shared folder was given to a Company"
        our_folder = create_new_folder(f"ci-{frappe.generate_hash(length=8)}", "Home")
        our_folder.db_set("rsa_company", company)

        def refused(label, fn):
            try:
                fn()
            except frappe.PermissionError:
                return
            raise AssertionError(label)

        frappe.set_user(user)
        try:
            mine = attach(theirs)  # an ordinary upload by a Company user
            assert (mine.folder, mine.rsa_company) == (shared, other), (mine.folder, mine.rsa_company)
            listed = frappe.get_list("File", filters={"folder": shared}, pluck="name", limit_page_length=0)
            assert stored.name not in listed, "another Company's file is listed"
            assert not frappe.has_permission("File", "read", doc=stored.name), "another Company's file can be read"
            assert not frappe.has_permission("File", "write", doc=stored.name), "another Company's file can be changed"
            assert not frappe.has_permission("File", "write", doc=shared), "the shared folder can be changed"
            refused("a file was attached to another Company's record", lambda: attach(ours))
            refused("a file was put in another Company's folder", lambda: mine.update({"folder": our_folder.name}).save(ignore_permissions=True))
        finally:
            frappe.set_user("Administrator")
            frappe.form_dict["company"] = company

    check("Attachments stay with their Company", attachments)

    def capture_segments_automation():
        # Lead capture, segments, CSV import and an automation, end to end on real tables. The Company is made internal for
        # this check (no subscription in CI); the change is rolled back with everything else.
        from reckon_sales_agent import api_automation, api_capture, api_segments
        from reckon_sales_agent.automation import engine as auto
        from reckon_sales_agent.automation import flow as fl
        from reckon_sales_agent.campaigns import (
            capture,
            capture_service,
            import_service,
            segment_service,
        )
        from reckon_sales_agent.campaigns.audience_resolve import resolve
        from reckon_sales_agent.campaigns.tag_service import add_tags
        from reckon_sales_agent.providers.channels import reachability

        frappe.set_user("Administrator")
        frappe.form_dict["company"] = company  # the earlier check switched users, which clears the acting Company
        frappe.db.set_single_value("Sales Agent Platform Settings", "internal_companies", company)
        frappe.clear_document_cache("Sales Agent Platform Settings", "Sales Agent Platform Settings")
        tag = "ci" + frappe.generate_hash(length=5).lower()
        form = frappe.get_doc({"doctype": "Sales Capture Form", "company": company, "form_name": "CI form", "status": "Published",
                               "tags": tag, "double_opt_in": 1, "require_consent": 1,
                               "fields_json": json.dumps([{"key": "email"}, {"key": "first_name"}])}).insert(ignore_permissions=True)
        assert form.slug and len(form.slug) == 10, form.slug
        email = f"ci-{frappe.generate_hash(length=6).lower()}@example.com"
        result = capture_service.submit(form.slug, {"email": email, "first_name": "Ci", "consent": "on"}, "127.0.0.1")
        assert result["ok"], result
        row = frappe.db.get_value("Sales Prospect", {"company": company, "email": email}, ["name", "optin_status", "optin_token"], as_dict=True)
        assert row and row.optin_status == "Unconfirmed" and row.optin_token, row
        person = frappe.get_doc("Sales Prospect", row.name)
        assert not reachability("Email", person, get_settings(company))[0], "an unconfirmed signup must not be emailed"
        assert capture_service.confirm(row.optin_token), "confirmation refused"
        person.reload()
        assert person.optin_status == "Confirmed" and tag in (person.tags or ""), (person.optin_status, person.tags)
        assert reachability("Email", person, get_settings(company))[0]
        assert capture_service.submit(form.slug, {"email": "bot@example.com", capture.HONEYPOT: "spam"}, "")["ok"]
        assert not frappe.db.exists("Sales Prospect", {"company": company, "email": "bot@example.com"}), "a bot signup was recorded"
        assert not capture_service.submit(form.slug, {"email": "not-an-email"}, "")["ok"]
        assert api_capture.form(form.name)["recent"], "the signup is not listed"
        assert any(r["name"] == form.name for r in api_capture.forms())

        seg = frappe.get_doc({"doctype": "Sales Segment", "company": company, "segment_name": "CI tagged",
                              "rules": json.dumps([{"field": "tag", "op": "has", "value": tag}])}).insert(ignore_permissions=True)
        assert segment_service.refresh(seg.name) == 1, "the segment should hold the confirmed signup"
        assert segment_service.person_in(company, person.name, seg.name)
        assert api_segments.preview([{"field": "tag", "op": "has", "value": tag}], "All")["total"] == 1
        assert any(r["name"] == seg.name for r in api_segments.segment_list())
        audience = frappe.get_doc({"doctype": "Sales Audience", "company": company, "audience_name": "CI segment audience",
                                   "audience_type": "Segment", "segment": seg.name}).insert(ignore_permissions=True)
        assert len(resolve(audience)) == 1

        other = f"imp-{frappe.generate_hash(length=6).lower()}@example.com"
        job = frappe.get_doc({"doctype": "Sales Import Job", "company": company, "label": "CI import", "status": "Queued", "total": 2,
                              "payload": f"email,name,tags\n{other},Imp One,vip\nnot-an-email,Bad,\n",
                              "mapping": json.dumps(["email", "contact_name", "tags"]), "started_by": "Administrator",
                              "source_label": "ci", "consent_statement": "CI test people who agreed"}).insert(ignore_permissions=True)
        import_service.run_job(job.name)
        job.reload()
        assert job.status == "Done" and job.created == 1 and job.skipped == 1, (job.status, job.created, job.skipped, job.problems)
        assert (frappe.db.get_value("Sales Prospect", {"company": company, "email": other}, "tags") or "") == "vip"

        trigger_tag = "go" + frappe.generate_hash(length=4).lower()
        flow = {"start": "n1", "nodes": {
            "n1": {"type": "trigger", "config": {"event": "tag_added", "tag": trigger_tag}, "next": "n2"},
            "n2": {"type": "action", "config": {"do": "add_tag", "value": "ci-done"}, "next": "n3"},
            "n3": {"type": "wait", "config": {"amount": 1, "unit": "minutes"}, "next": None}}}
        flow_doc = frappe.get_doc({"doctype": "Sales Automation", "company": company, "automation_name": "CI flow",
                                   "flow": json.dumps(flow)}).insert(ignore_permissions=True)
        assert fl.issues(auto.flow_of(flow_doc), auto.template_status(company)) == []
        assert auto.activate(flow_doc, "Administrator")["status"] == "Active"
        assert not flow_doc.campaign, "a flow with no message step needs no campaign"
        add_tags(company, person.name, trigger_tag, "ci")  # the trigger: a tag is added
        run = frappe.db.get_value("Sales Automation Run", {"automation": flow_doc.name, "prospect": person.name}, "name")
        assert run, "the tag did not start the automation"
        auto.advance_run(run)
        state = frappe.get_doc("Sales Automation Run", run)
        assert state.status == "Waiting" and state.current_node == "n3", (state.status, state.current_node, state.stop_reason)
        assert "ci-done" in (frappe.db.get_value("Sales Prospect", person.name, "tags") or "")
        frappe.db.set_value("Sales Automation Run", run, "node_entered_on", frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=-5))
        auto.advance_run(run)
        assert frappe.db.get_value("Sales Automation Run", run, "status") == "Completed"
        detail = api_automation.automation(flow_doc.name)
        assert detail["status"] == "Active" and detail["stats"]["total"] == 1, detail["stats"]
        assert api_automation.catalog()["triggers"]
        assert any(r["name"] == flow_doc.name for r in api_automation.automations())
        assert api_automation.simulate(flow)["path"]
        assert api_automation.check(flow)["issues"] == []
        assert api_automation.runs(flow_doc.name)

    check("Capture, segments, import and automations", capture_segments_automation)

    def verify_api_webhooks_mcp():
        # Address checking, the public API, outgoing webhooks and the MCP endpoint, on real tables.
        from reckon_sales_agent import api_developer, api_mcp, api_public, api_verify
        from reckon_sales_agent.campaigns import verify_service, webhook_service
        from reckon_sales_agent.providers.channels import reachability

        frappe.set_user("Administrator")
        frappe.form_dict["company"] = company
        frappe.db.set_single_value("Sales Agent Platform Settings", "internal_companies", company)
        frappe.clear_document_cache("Sales Agent Platform Settings", "Sales Agent Platform Settings")

        assert api_public.ping()["ok"]
        suffix = frappe.generate_hash(length=6).lower()
        email = f"ci-api-{suffix}@example.com"
        try:
            api_public.person_upsert(email=email)
        except frappe.ValidationError:
            pass
        else:
            raise AssertionError("a person was added without a statement of consent")
        saved = api_public.person_upsert(email=email, name="CI Api", tags="ci-api", consent_statement="CI test person who agreed to be added")
        assert saved["saved"] and saved["person"]["tags"] == ["ci-api"], saved
        assert api_public.person(email=email)["id"] == saved["person"]["id"]
        assert api_public.person_tags(email=email, add="second", remove="ci-api")["tags"] == ["second"]
        assert any(r["id"] for r in api_public.segments()) or api_public.segments() == []
        assert isinstance(api_public.forms(), list) and isinstance(api_public.automations(), list) and isinstance(api_public.events(), list)

        # an address on a reserved test domain fails the built-in check and is not emailed
        assert verify_service.check_prospect(saved["person"]["id"]) == "Invalid"
        person = frappe.get_doc("Sales Prospect", saved["person"]["id"])
        assert person.email_status == "Invalid" and person.email_check_note, (person.email_status, person.email_check_note)
        assert not reachability("Email", person, get_settings(company))[0], "an invalid address must not be emailed"
        assert api_verify.summary()["counts"]["Invalid"] >= 1
        assert api_verify.check_one("x@example.com")["status"] == "Invalid"
        assert api_public.check_email("info@mailinator.com")["status"] in ("Risky", "")

        # unsubscribing stops everything for good
        assert api_public.person_unsubscribe(email=email)["unsubscribed"]
        assert frappe.db.get_value("Sales Prospect", person.name, "do_not_contact") == 1
        assert not api_public.person_upsert(email=email, consent_statement="CI test person who agreed again")["saved"]

        # a webhook subscription: created with a secret shown once, queued for an event, never read back
        made = api_developer.save_webhook({"description": "CI hook", "url": "https://hooks.example.com/in", "events": ["signup", "opened"]})
        assert made["secret"] and len(made["secret"]) == 48, made
        assert not frappe.db.get_value("Sales Webhook Subscription", made["name"], "failures")
        try:
            api_developer.save_webhook({"description": "bad", "url": "http://insecure.example.com/in", "events": ["signup"]})
        except frappe.ValidationError:
            pass
        else:
            raise AssertionError("an http webhook address was accepted")
        webhook_service.forget(company)
        assert webhook_service.emit(company, "signup", {"person": {"id": "x"}}) == 1
        assert webhook_service.emit(company, "tag_added", {}) == 0, "a webhook that did not ask for the event was called"
        assert api_developer.webhooks()[0]["events"] == ["signup", "opened"]
        assert api_developer.overview()["calls"]
        api_developer.delete_webhook(made["name"])

        # the MCP endpoint speaks JSON-RPC, lists safe tools and runs one
        init = api_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init["result"]["serverInfo"]["name"] == "reckon-sales-agent", init
        names = {t["name"] for t in api_mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
        assert {"list_segments", "preview_segment", "find_person", "check_email"} <= names, names
        assert not any(("send" in n or "approve" in n or "delete" in n) for n in names), names
        assert api_mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        called = api_mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_hygiene", "arguments": {}}})
        assert called["result"]["isError"] is False, called
        unknown = api_mcp.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "send_everything"}})
        assert unknown["result"]["isError"] is True
        assert api_mcp.handle({"jsonrpc": "2.0", "id": 5, "method": "nope"})["error"]["code"] == -32601

    check("Address checks, API, webhooks and MCP", verify_api_webhooks_mcp)

    def insights():
        # The spam score beside the template checks, and the tracking domain setting, on real tables.
        from reckon_sales_agent import api_channels
        from reckon_sales_agent.campaigns import template_content

        frappe.set_user("Administrator")
        frappe.form_dict["company"] = company
        loud = template_content.compile_content("Email", {"subject": "FREE WINNER!!! ACT NOW", "blocks": [{"type": "text", "text": "CLICK HERE to claim your FREE prize!!!"}]})
        assert loud["spam"]["level"] in ("Medium", "High"), loud["spam"]
        assert any(c["label"].startswith("Spam score") and not c["ok"] for c in loud["checks"]), loud["checks"]
        calm = template_content.compile_content("Email", {"subject": "A summary of our call", "blocks": [
            {"type": "text", "text": "Hello, thank you for talking with us last week about your distribution routes. As promised, here is a short summary "
                                     "of how our team can help with stock visibility across your warehouses."}]})
        assert calm["spam"]["level"] == "Low", calm["spam"]

        saved = api_channels.save_settings({"tracking_domain": "Track.Example.com"})
        assert saved["values"]["tracking_domain"] == "track.example.com", saved["values"]["tracking_domain"]
        try:
            api_channels.save_settings({"tracking_domain": "https://not-a-domain/path"})
        except frappe.ValidationError:
            pass
        else:
            raise AssertionError("a tracking domain with a scheme and path was accepted")
        assert api_channels.save_settings({"tracking_domain": ""})["values"]["tracking_domain"] in ("", None)

    check("Spam score and tracking domain", insights)

    def media_run_log():
        # Steps, totals on the job, the Company summary and the finish alert, on the real tables.
        from frappe.utils import nowdate

        from reckon_sales_agent.media import run_alerts
        from reckon_sales_agent.media import runlog as rl
        from reckon_sales_agent.media import runlog_frappe as rf
        from reckon_sales_agent.providers import usage_capture as uc

        frappe.set_user("Administrator")
        frappe.form_dict["company"] = company
        job = frappe.get_doc({"doctype": "Media Generation Job", "company": company, "requested_by": "Administrator",
                              "brief": "CI smoke picture", "asset_type": "image"}).insert(ignore_permissions=True)
        recorder = rf.recorder_for(company, "Media Generation Job", job.name, "Administrator")
        with rl.run_scope(recorder), rl.step_label("Writing the picture description", 1, "Sent the brief to the AI."):
            uc.emit(uc.CallRecord(provider="anthropic", model="claude-sonnet-5-5", effort="medium", feature="media",
                                  company=company, input_tokens=2000, output_tokens=300, cost_usd=0.0105, duration_ms=900))
            rl.note(rl.KIND_CHECK, "Quality checks", "All checks passed.", rl.DONE)
        log = rf.run_log(company, "Media Generation Job", job.name)
        assert len(log["steps"]) == 2 and log["totals"]["ai_calls"] == 1, log["totals"]
        row = frappe.db.get_value("Media Generation Job", job.name, ["ai_input_tokens", "ai_output_tokens", "ai_cost", "ai_models"], as_dict=True)
        assert (row.ai_input_tokens, row.ai_output_tokens) == (2000, 300), row
        assert "claude-sonnet-5-5" in row.ai_models, row
        assert rf.company_summary(company, nowdate()[:7])["ai_calls"] >= 1
        frappe.db.set_value("Media Generation Job", job.name, "status", "needs_review")
        assert run_alerts.send_finish_alert("Media Generation Job", job.name) in ("sent", "nobody")
        assert run_alerts.send_finish_alert("Media Generation Job", job.name) in ("skipped", "nobody")
        try:
            frappe.get_doc({"doctype": "Media Run Log", "company": company, "run_doctype": "Media Generation Job",
                            "run_name": job.name, "kind": "Notice", "title": "x"}).insert(ignore_permissions=True).save()
        except frappe.PermissionError:
            pass
        else:
            raise AssertionError("a run log step could be edited")

    check("Media run log and finish alert", media_run_log)
    frappe.db.rollback()  # leave the CI site as it was (the Company stays for the next run)
    if failures:
        raise AssertionError("Smoke test failed:\n" + "\n".join(failures))
    print("Smoke test passed.")

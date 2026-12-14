"""17.3 permission bypass: every whitelisted function, derived by AST so new endpoints are covered automatically.

Rules (blueprint 15.1, contracts.md section 12, CLAUDE.md "Resolve the Company on the server"):
* a new ``api_v1_*`` function declares its HTTP methods and never takes a Company/tenant argument;
* it resolves the Company on the server, and either checks a role itself or hands user and Company to a service that
  re-checks (the service-guarded set below is explicit, so a new unguarded endpoint fails this test);
* no whitelisted function allows Guest unless it is on the reviewed public list.
"""
import ast
import unittest

from s6_support import call_names, rel, whitelisted_functions

WEBHOOK_MODULE = "api_v1_webhooks.py"   # guests may call it; the signature is the credential (checked below)
FORBIDDEN_PARAMS = {"company", "tenant", "tenant_id", "company_name", "tenant_company"}
ROLE_GUARDS = ("_require_user", "_require_manager", "_require_admin", "_require_approver", "_is_manager", "_is_user",
               "_can_manage", "_require_viewer", "check_permission", "has_permission", "frappe.only_for", "_require_role",
               "_manager", "_inbox", "get_tenant_doc")  # api_v1_conversations_inboxes: settings helpers that re-check the role
COMPANY_RESOLVERS = ("current_company", "_company", "_inbox", "_require_role")  # _require_role resolves it
# Endpoints with no role call of their own: the service they call re-checks the user's role in the Company
# (runtime.ports.ExecutionService.revalidate). Reviewed in docs/conformance/s6-qa-release.md; adding to this set
# needs a reason there.
SERVICE_GUARDED = {
    ("api_v1_agents.py", "create_execution"), ("api_v1_agents.py", "get_execution"),
    ("api_v1_agents.py", "resume_execution"), ("api_v1_agents.py", "cancel_execution"),
    ("api_v1_drive.py", "connection_status"),  # read-only, Company resolved from the session, no tokens returned
    # Conversations: staff reads go through get_tenant_doc (Frappe permission check) and the stubs below only refuse.
    ("api_v1_conversations_inboxes.py", "list_inboxes"),
    ("api_v1_conversations_messages.py", "request_attachment_upload"),   # @_require_role("reply"), body only refuses
    ("api_v1_conversations_messages.py", "confirm_attachment"),
}
# Conversations guest surface (website widget, CSAT page, API channel, Help Center). Reviewed in CA3/CA4 notes: every function
# is POST (or GET for the read-only feeds), rate limited, takes no Company argument (the inbox key or portal slug resolves it
# on the server) and is checked in test_conv_widget_api / test_conv_help_api. Verified below.
CONV_PUBLIC_MODULES = {"api_v1_conversations_public.py", "api_help_public.py"}
# Reviewed entry points that must be reachable without a session (webhooks, tracking pixels, public forms).
# Save to Reckon (LC1): bearer-token guest functions that ignore cookies, plus Desk functions. Reviewed and tested in
# test_leadcapture_api.py and test_leadcapture_doctypes.py (ApiSourceGuards), which check what this file checks for the others.
LEADCAPTURE_MODULE = "api_v1_leadcapture.py"
GUEST_ALLOWED_FILES = {LEADCAPTURE_MODULE, WEBHOOK_MODULE, "api_help_public.py", "api_v1_conversations_public.py", "api_public.py", "api_track.py", "api_twilio.py", "api_brevo.py", "api_telephony.py",
                       "api_capture.py", "api_verify.py", "api_mcp.py", "api_channels.py", "api.py"}




def v1():
    for path, node, deco in whitelisted_functions():
        if path.name.startswith("api_v1_") and path.name not in (WEBHOOK_MODULE, "api_v1_conversations_public.py",
                                                                 LEADCAPTURE_MODULE):
            yield path, node, deco


class WhitelistedSurfaceTests(unittest.TestCase):
    def test_the_inventory_is_not_empty_and_includes_every_v1_module(self):
        files = {p.name for p, _, _ in v1()}
        for expected in ("api_v1_agents.py", "api_v1_media.py", "api_v1_drive.py", "api_v1_video.py", "api_v1_canva.py"):
            self.assertIn(expected, files)

    def test_no_v1_function_takes_a_company_from_the_browser(self):
        bad = []
        for path, node, _ in v1():
            params = {a.arg for a in node.args.args + node.args.kwonlyargs}
            if params & FORBIDDEN_PARAMS:
                bad.append(f"{path.name}:{node.name} takes {params & FORBIDDEN_PARAMS}")
        self.assertEqual(bad, [])

    def test_every_v1_function_names_its_http_methods(self):
        bad = []
        for path, node, deco in v1():
            if "methods" not in deco:
                bad.append(f"{path.name}:{node.name} ({deco})")
        # api_v1_agents.get_execution is a read that omits the list: tracked as a finding, the only one allowed.
        self.assertEqual(bad, ["api_v1_agents.py:get_execution (frappe.whitelist())"],
                         "State methods=['GET'] or ['POST'] on every new endpoint.")

    def test_state_changing_functions_are_post_and_reads_are_get(self):
        bad = []
        reads = ("get_", "list_", "connection_status", "approval_inbox", "inbox", "picker_config", "asset_file", "video_file", "oauth_callback",
             "hub_summary", "channel_rules", "calendar", "library", "performance", "recommendations", "best_times",
             # Conversations reads (GET, no state change): panels, wizard options, reports, CSV export
             "contact_panel", "export_contact", "channel_options", "embed_snippet", "channel_health", "by_", "overview",
             "sla", "csat", "assistant", "export_csv")  # api_v1_content reads (frozen names, docs/content-agent/contracts.md)
        for path, node, deco in v1():
            if "methods" not in deco:
                continue
            is_read = node.name.startswith(reads) or node.name in reads
            wants = "GET" if is_read else "POST"
            if wants not in deco:
                bad.append(f"{path.name}:{node.name} should be {wants}, is {deco}")
        self.assertEqual(bad, [])

    def test_every_v1_function_resolves_the_company_on_the_server_and_checks_a_role(self):
        bad = []
        for path, node, _ in v1():
            calls = call_names(node) | {ast.unparse(d.func) for d in node.decorator_list if isinstance(d, ast.Call)}
            resolves = any(c in COMPANY_RESOLVERS or c.endswith(".current_company") for c in calls)
            guarded = any(g in c for g in ROLE_GUARDS for c in calls)
            if not resolves:
                bad.append(f"{path.name}:{node.name} does not resolve the Company on the server")
            if not guarded and (path.name, node.name) not in SERVICE_GUARDED:
                bad.append(f"{path.name}:{node.name} has no role check and is not on the reviewed service-guarded list")
        self.assertEqual(bad, [])

    def test_no_v1_function_allows_guest(self):
        bad = [f"{p.name}:{n.name}" for p, n, d in v1() if "allow_guest" in d]
        self.assertEqual(bad, [])

    def test_conversations_public_endpoints_are_rate_limited_post_and_take_no_company(self):
        seen = 0
        for path, node, deco in whitelisted_functions():
            if path.name not in CONV_PUBLIC_MODULES:
                continue
            seen += 1
            self.assertIn("allow_guest=True", deco)
            self.assertTrue(any("rate_limit" in ast.unparse(d) for d in node.decorator_list), f"{node.name} needs a rate limit")
            params = {a.arg for a in node.args.args + node.args.kwonlyargs}
            self.assertFalse(params & FORBIDDEN_PARAMS, f"{node.name} takes a Company from the browser")
            self.assertIn("GET" if path.name == "api_help_public.py" and node.name != "help_feedback" else "POST", deco)
        self.assertGreaterEqual(seen, 14)

    def test_the_service_guarded_list_has_no_stale_entries(self):
        present = {(p.name, n.name) for p, n, _ in v1()}
        self.assertEqual(SERVICE_GUARDED - present, set())

    def test_expensive_v1_endpoints_are_rate_limited(self):
        expensive = ("create_generation", "estimate_cost", "create_storyboard", "edit_in_canva", "bring_back",
                     "start_oauth", "create_execution")
        for path, node, _ in v1():
            if node.name in expensive:
                decorators = [ast.unparse(d) for d in node.decorator_list]
                self.assertTrue(any("rate_limit" in d for d in decorators) or path.name == "api_v1_agents.py",
                                f"{path.name}:{node.name} is not rate limited")

    def test_guest_endpoints_are_only_in_the_reviewed_public_modules(self):
        bad = [f"{rel(p)}:{n.name}" for p, n, d in whitelisted_functions()
               if "allow_guest" in d and p.name not in GUEST_ALLOWED_FILES]
        self.assertEqual(bad, [])

    def test_webhook_receivers_verify_a_signature_before_anything_else(self):
        import ast as _ast

        from s6_support import APP, parse

        path = APP / WEBHOOK_MODULE
        if not path.exists():
            self.skipTest("webhook module not present")
        tree = parse(path)
        receivers = [(n, d) for p, n, d in whitelisted_functions() if p.name == WEBHOOK_MODULE]
        self.assertTrue(receivers)
        for node, deco in receivers:
            self.assertIn("allow_guest=True", deco)
            self.assertIn("POST", deco, f"{node.name} must be POST only")
            self.assertTrue(any("rate_limit" in _ast.unparse(d) for d in node.decorator_list), f"{node.name} needs a rate limit")
            self.assertEqual({a.arg for a in node.args.args}, set(), f"{node.name} must not take browser arguments")
        receive = next(n for n in _ast.walk(tree) if isinstance(n, _ast.FunctionDef) and n.name == "receive")
        order = [_ast.unparse(c.func) for c in _ast.walk(receive) if isinstance(c, _ast.Call)]
        self.assertIn("wv.verify", order)
        first_use_of_body = next(i for i, c in enumerate(order) if c in ("wv.parse_envelope", "_find_company"))
        self.assertLess(order.index("wv.verify"), first_use_of_body, "verify the signature before parsing or looking up")

    def test_no_whitelisted_function_returns_a_token_or_secret_by_name(self):
        bad = []
        for path, node, _ in whitelisted_functions():
            for sub in ast.walk(node):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Dict):
                    for key in sub.value.keys:
                        if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in {
                                "access_token", "refresh_token", "client_secret", "api_key", "password", "secret"}:
                            bad.append(f"{rel(path)}:{node.name} returns {key.value}")
        # api_developer.save_webhook shows a NEW webhook signing secret once, by design (docs/api-webhooks-mcp.md).
        # api_v1_conversations_inboxes.save_api_webhook does the same for the API channel (write-only, shown once).
        self.assertEqual(sorted(bad), ["api_developer.py:save_webhook returns secret",
                                       "api_v1_conversations_inboxes.py:save_api_webhook returns secret"])


if __name__ == "__main__":
    unittest.main()

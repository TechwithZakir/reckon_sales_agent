"""Regression: the granted scope is read from Google's token response, not from Credentials.scopes (None here)."""

import sys
import types
import unittest
from unittest import mock

from reckon_sales_agent.storage import drive_client
from reckon_sales_agent.storage.schema import DRIVE_SCOPE


class ExchangeScopesTest(unittest.TestCase):
    def _run(self, token):
        creds = mock.Mock(token="a", refresh_token="r", expiry=None, scopes=None)
        flow = mock.Mock(credentials=creds)
        flow.oauth2session.token = token
        flow_cls = mock.Mock()
        flow_cls.from_client_config.return_value = flow
        module = types.ModuleType("google_auth_oauthlib.flow")
        module.Flow = flow_cls
        parent = types.ModuleType("google_auth_oauthlib")
        with mock.patch.dict(sys.modules, {"google_auth_oauthlib": parent, "google_auth_oauthlib.flow": module}):
            return drive_client.exchange_code("id", "secret", "https://x/cb", "code", "verifier")

    def test_scope_list_in_token_response(self):
        self.assertIn(DRIVE_SCOPE, self._run({"scope": [DRIVE_SCOPE]}).scopes)

    def test_scope_string_in_token_response(self):
        self.assertIn(DRIVE_SCOPE, self._run({"scope": DRIVE_SCOPE}).scopes)

    def test_no_scope_stays_empty_so_the_caller_refuses(self):
        self.assertEqual(self._run({}).scopes, ())


if __name__ == "__main__":
    unittest.main()

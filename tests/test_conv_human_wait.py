"""No person answered in time: the assistant takes the conversation back."""

import unittest
from datetime import datetime, timezone
from unittest import mock

import reckon_sales_agent
import reckon_sales_agent.conversations
from reckon_sales_agent.conversations.assistant import usage


class TakeBack(unittest.TestCase):
    def run_job(self, wait=5, last="Incoming", inbox_mode="Replies by itself"):
        frappe = mock.MagicMock()
        rows = {"Conv Assistant Settings": [{"company": "C", "human_wait_minutes": wait}],
                "Sales Conversation": [{"name": "CONV", "inbox": "IN"}],
                "Sales Chat Message": [{"name": "MSG", "message_type": last}]}
        frappe.get_all.side_effect = lambda doctype, **kw: rows[doctype]
        frappe.db.get_value.return_value = inbox_mode
        service = mock.MagicMock()
        service.as_utc.side_effect = lambda v: v
        service.to_site.side_effect = lambda v: v
        with mock.patch.object(usage, "_frappe", return_value=frappe), \
                mock.patch.dict("sys.modules", {"reckon_sales_agent.conversations.service": service,
                                                "reckon_sales_agent.usage": mock.MagicMock()}), \
                mock.patch.object(reckon_sales_agent, "usage", mock.MagicMock(unsafe=True), create=True), \
                mock.patch.object(reckon_sales_agent.conversations, "service", service, create=True):
            done = usage.take_back_unanswered(datetime(2026, 1, 2, tzinfo=timezone.utc))
        return done, frappe, service

    def test_an_unanswered_customer_gets_the_assistant_back(self):
        done, frappe, service = self.run_job()
        self.assertEqual(done, 1)
        frappe.db.set_value.assert_called_once_with("Sales Conversation", "CONV", "ai_mode", "Company default")
        service.request_assistant.assert_called_once_with("C", "CONV", "MSG")

    def test_a_customer_who_writes_again_days_later_is_still_answered(self):
        # waiting_since keeps the first unanswered message; only the latest customer message has to be recent
        _, frappe, _ = self.run_job()
        filters = next(c for c in frappe.get_all.call_args_list if c.args[0] == "Sales Conversation").kwargs["filters"]
        self.assertEqual(filters["waiting_since"][0], "<=")
        self.assertEqual(filters["last_inbound_at"], [">=", datetime(2026, 1, 1, tzinfo=timezone.utc)])

    def test_left_alone_when_answered_off_or_waiting_is_switched_off(self):
        for kwargs in ({"last": "Outgoing"}, {"inbox_mode": "Off"}, {"wait": 0}):
            done, _, service = self.run_job(**kwargs)
            self.assertEqual(done, 0, kwargs)
            service.request_assistant.assert_not_called()

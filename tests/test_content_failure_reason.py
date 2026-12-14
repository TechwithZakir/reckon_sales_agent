import unittest

from reckon_sales_agent.content_studio.publishing_bridge import GENERIC_FAILURE, plain_failure


class ValidationError(Exception):
    pass


class PlainFailureTests(unittest.TestCase):
    def test_an_app_message_is_passed_on(self):
        self.assertEqual(plain_failure(ValidationError("Social publishing is switched off by the platform vendor.")),
                         "Social publishing is switched off by the platform vendor.")

    def test_other_errors_become_a_generic_line(self):
        self.assertEqual(plain_failure(RuntimeError("boom")), GENERIC_FAILURE)

    def test_a_message_with_a_link_or_token_is_hidden(self):
        self.assertEqual(plain_failure(ValidationError("see https://x.test?access_token=abc")), GENERIC_FAILURE)

    def test_html_is_stripped_and_length_is_limited(self):
        out = plain_failure(ValidationError("<b>Choose</b> an account " + "x" * 500))
        self.assertNotIn("<", out)
        self.assertLessEqual(len(out), 300)


if __name__ == "__main__":
    unittest.main()

"""Media and video pages: fixes found while writing the user manual (static checks, no bench)."""
import unittest
from pathlib import Path

PAGES = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "page"


def text(name):
    return (PAGES / name / f"{name}.js").read_text(encoding="utf-8")


class JobMessageTests(unittest.TestCase):
    """The progress line must not say the same words twice ("Ready for your review · Ready for your review")."""

    def test_video_studio_skips_a_message_equal_to_the_status_label(self):
        js = text("video_studio")
        self.assertEqual(js.count("j.message && j.message !== (V().JOB[j.status] || j.status)"), 1)
        self.assertEqual(js.count("job.message && job.message !== (V().JOB[job.status] || job.status)"), 1)
        self.assertNotIn('${job.message ? " · "', js)

    def test_media_studio_skips_a_message_equal_to_the_status_label(self):
        js = text("media_studio")
        self.assertIn("j.message && j.message !== (M().JOB[j.status] || j.status)", js)


if __name__ == "__main__":
    unittest.main()

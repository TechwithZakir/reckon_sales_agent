"""Voice notes: only Meta's own file servers are fetched, and the audio is passed on for transcription."""

import unittest

from reckon_sales_agent.agents.chat import meta_events
from reckon_sales_agent.conversations.assistant import hear


class VoiceNotes(unittest.TestCase):
    def test_only_meta_file_servers_are_fetched(self):
        self.assertTrue(hear.meta_audio_url("https://cdn.fbsbx.com/v/a.mp4?x=1"))
        for bad in ("http://cdn.fbsbx.com/a", "https://fbsbx.com.evil.test/a", "https://127.0.0.1/a", "", None):
            self.assertFalse(hear.meta_audio_url(bad), bad)

    def test_the_file_name_follows_the_bytes(self):
        self.assertEqual(hear.file_name(b"OggS1234"), "voice.ogg")
        self.assertEqual(hear.file_name(b"\0\0\0\x18ftypmp42"), "voice.mp4")

    def test_a_messenger_voice_note_carries_its_address(self):
        payload = {"object": "page", "entry": [{"id": "P", "messaging": [{
            "sender": {"id": "U"}, "recipient": {"id": "P"},
            "message": {"mid": "m1", "attachments": [{"type": "audio", "payload": {"url": "https://cdn.fbsbx.com/a"}}]}}]}]}
        event = meta_events(payload)[0]
        self.assertEqual(event["text"], "[sent audio]")
        self.assertEqual(event["audio"], {"url": "https://cdn.fbsbx.com/a"})

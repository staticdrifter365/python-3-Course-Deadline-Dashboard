import json
import unittest
from unittest.mock import MagicMock, patch

import app
from streamlit.testing.v1 import AppTest


class AIDraftParserTests(unittest.TestCase):
    def test_missing_summary_from_model_defaults_to_empty_string(self):
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value.text = json.dumps(
            {
                "events": [
                    {
                        "course_name": "Python",
                        "title": "Project",
                        "category": "作業",
                        "due_date": "2026-12-20",
                        "due_time": "23:59",
                    }
                ]
            }
        )

        with patch.object(
            app.st,
            "secrets",
            {"GEMINI_API_KEY": "test-key"},
        ), patch.object(app.genai, "Client", return_value=client):
            events = app.extract_announcement_draft("Announcement", "")

        self.assertEqual("", events[0]["summary"])

    def test_ai_and_manual_sections_render_separately(self):
        source = """
import app
from unittest.mock import patch

with patch.object(app, "load_events", return_value=[]):
    app.main()
"""
        page = AppTest.from_string(source).run()

        self.assertEqual(
            [
                "AI 公告整理",
                "手動逐題新增（不使用 AI）",
                "月曆",
                "尚未到期",
                "無期限／期限未完整事項",
                "已過期事項",
            ],
            [expander.label for expander in page.expander],
        )
        self.assertTrue(
            all(not expander.proto.expanded for expander in page.expander)
        )
        self.assertEqual([], page.exception)

    def test_manual_expander_stays_open_during_active_entry(self):
        source = """
import app
from unittest.mock import patch

with patch.object(app, "load_events", return_value=[]):
    app.main()
"""
        page = AppTest.from_string(source).run()
        page.text_input(key="add_chat_course_name").set_value("Python")
        page.button(key="add_chat_submit_course_name").click().run()

        self.assertTrue(page.session_state["manual_entry_active"])
        self.assertTrue(page.expander[1].proto.expanded)
        self.assertEqual([], page.exception)


if __name__ == "__main__":
    unittest.main()

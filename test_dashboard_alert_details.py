"""測試首頁三種期限提醒都能呈現可展開的事項詳情。"""

import unittest

from streamlit.testing.v1 import AppTest


class DashboardAlertDetailsTests(unittest.TestCase):
    """驗證提醒卡片顯示的內容，不呼叫 Gemini 或修改期限資料。"""

    def test_deadline_alerts_expand_to_show_event_details(self):
        """同一筆期限出現在三個提醒區時，都提供摘要和公告原文。"""
        event = {
            "id": 8,
            "course_name": "Python",
            "title": "期末專題",
            "category": "作業",
            "due_date": "2026-01-01",
            "due_time": "16:00",
            "due_date_partial": "",
            "due_time_partial": "",
            "summary": "完成報告並上傳程式。",
            "source_text": "請於 1 月 1 日 16:00 前繳交報告與程式。",
            "deadline_evidence": "1 月 1 日 16:00 前",
            "task_steps": [],
            "read_reminders": [],
        }
        source = """
import app

app.render_dashboard_alerts(EVENTS, app.datetime(2026, 1, 1, 12, 0), False)
""".replace("EVENTS", repr([event]))

        page = AppTest.from_string(source).run()
        expander_labels = [expander.label for expander in page.expander]

        self.assertTrue(
            any("2026-01-01 16:00" in label for label in expander_labels)
        )
        self.assertTrue(
            any("剩 0 天 4 小時" in label for label in expander_labels)
        )
        self.assertTrue(
            any("到期前 6 小時提醒" in label for label in expander_labels)
        )
        self.assertGreaterEqual(
            sum(
                item.value == event["source_text"]
                for item in page.text_area
            ),
            3,
        )
        self.assertTrue(
            any(
                "公告重點" in str(item.value)
                and "完成報告並上傳程式。" in str(item.value)
                for item in page.markdown
            )
        )
        self.assertEqual([], page.exception)


if __name__ == "__main__":
    unittest.main()

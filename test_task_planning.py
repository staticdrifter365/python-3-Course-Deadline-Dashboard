"""測試 AI 任務拆解、期限密集度與期限依據核對規則。"""

import json
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

import app
from streamlit.testing.v1 import AppTest


def make_event(event_id=1, due_date="", due_time=""):
    """建立測試用事項字典，讓各測試只需指定不同期限。"""
    return {
        "id": event_id,
        "course_name": "Python",
        "title": "期末專題",
        "category": "作業",
        "due_date": due_date,
        "due_time": due_time,
        "summary": "完成並繳交專題。",
        "source_text": "",
        "read_reminders": [],
    }


class TaskPlanningTests(unittest.TestCase):
    """用小型資料和假 Gemini 回應測試規劃功能。"""

    def test_deadline_evidence_matches_source_ignoring_whitespace(self):
        """引用句忽略空白差異比對；來源中找不到時必須回傳不匹配。"""
        event = {
            "deadline_evidence": "週五 23:59 前繳交",
            "source_text": "請於\n週五　23:59 前繳交。",
        }

        self.assertTrue(app.deadline_evidence_matches(event))
        event["deadline_evidence"] = "下週一前繳交"
        self.assertFalse(app.deadline_evidence_matches(event))

    def test_deadline_density_includes_window_edges_and_excludes_incomplete(self):
        """統計納入七日區間邊界內的完整期限，排除已到期和不完整日期。"""
        now = datetime(2026, 1, 1, 12, 0)
        events = [
            make_event(1, "2026-01-01", "12:00"),
            make_event(2, "2026-01-01", "12:01"),
            make_event(3, "2026-01-08", "12:00"),
            make_event(4, "2026-01-08", "12:01"),
            make_event(5),
            {
                **make_event(6),
                "due_date_partial": "1/5",
            },
        ]

        density = app.get_deadline_density(events, now, window_days=7)

        self.assertEqual(
            {
                datetime(2026, 1, 1).date(): [events[1]],
                datetime(2026, 1, 8).date(): [events[2]],
            },
            density,
        )

    def test_task_plan_requires_dates_in_order_before_future_deadline(self):
        """有未來期限時要求每步有日期，且日期依步驟順序排列。"""
        event = make_event(1, "2026-01-10", "23:59")
        now = datetime(2026, 1, 1, 12, 0)
        steps = [
            {"title": "規劃內容", "target_date": "2026-01-03", "completed": False},
            {"title": "完成初稿", "target_date": "2026-01-05", "completed": False},
            {"title": "檢查並繳交", "target_date": "2026-01-10", "completed": False},
        ]

        app.validate_task_steps_for_event(steps, event, now, True)

        steps[1]["target_date"] = "2026-01-02"
        with self.assertRaisesRegex(ValueError, "依步驟順序"):
            app.validate_task_steps_for_event(steps, event, now, True)

    def test_task_plan_without_future_deadline_cannot_assign_suggested_dates(self):
        """沒有完整未來期限時，不允許 AI 草稿自行預設日期。"""
        event = make_event()
        steps = [
            {"title": "規劃內容", "target_date": "2026-01-03", "completed": False},
            {"title": "完成初稿", "target_date": "", "completed": False},
            {"title": "檢查並繳交", "target_date": "", "completed": False},
        ]

        with self.assertRaisesRegex(ValueError, "不應預設日期"):
            app.validate_task_steps_for_event(
                steps,
                event,
                datetime(2026, 1, 1, 12, 0),
                True,
            )

    def test_ai_task_plan_parses_valid_steps_with_mocked_gemini(self):
        """用假 Gemini 回應確認 JSON 會轉成尚未完成的步驟清單。"""
        client = MagicMock()
        client.__enter__.return_value = client
        client.models.generate_content.return_value.text = json.dumps(
            {
                "steps": [
                    {"title": "規劃內容", "target_date": "2026-01-03"},
                    {"title": "完成初稿", "target_date": "2026-01-05"},
                    {"title": "檢查並繳交", "target_date": "2026-01-10"},
                ]
            }
        )

        with patch.object(
            app.st,
            "secrets",
            {"GEMINI_API_KEY": "test-key"},
        ), patch.object(app.genai, "Client", return_value=client):
            steps = app.generate_task_plan(
                make_event(1, "2026-01-10", "23:59"),
                datetime(2026, 1, 1, 12, 0),
            )

        self.assertEqual(3, len(steps))
        self.assertTrue(all(not step["completed"] for step in steps))

    def test_old_saved_events_remain_valid_without_new_optional_fields(self):
        """舊版事項缺少新欄位時仍可通過資料驗證。"""
        event = make_event()

        app.validate_saved_event(event, 1)

    def test_dashboard_and_saved_task_plan_render_without_errors(self):
        """首頁可以顯示既有步驟、進度和七日期限區塊。"""
        event = make_event()
        event["task_steps"] = [
            {
                "title": "規劃內容",
                "target_date": "",
                "completed": False,
            },
            {
                "title": "完成初稿",
                "target_date": "",
                "completed": True,
            },
            {
                "title": "檢查並繳交",
                "target_date": "",
                "completed": False,
            },
        ]
        source = """
import app
from unittest.mock import patch

with patch.object(app, "load_events", return_value=EVENTS):
    app.main()
""".replace("EVENTS", repr([event]))

        page = AppTest.from_string(source).run()

        self.assertEqual([], page.exception)
        self.assertTrue(
            any("未來 7 日期限密集度" in element.value for element in page.subheader)
        )

    def test_ai_draft_displays_source_match_for_deadline_evidence(self):
        """AI 草稿表單能顯示期限依據與公告來源的比對結果。"""
        source = """
import app
from unittest.mock import patch

with patch.object(app, "load_events", return_value=[]):
    app.main()
"""
        page = AppTest.from_string(source)
        page.session_state["ai_drafts"] = [
            {
                "course_name": "Python",
                "title": "期末專題",
                "category": "作業",
                "due_date": "2026-12-20",
                "due_time": "23:59",
                "summary": "",
                "deadline_evidence": "12 月 20 日 23:59 前",
                "source_text": "請於 12 月 20 日 23:59 前繳交。",
            }
        ]

        page.run()

        self.assertIn(
            "期限原文依據與來源文字相符。",
            [message.value for message in page.success],
        )
        self.assertEqual([], page.exception)


if __name__ == "__main__":
    unittest.main()

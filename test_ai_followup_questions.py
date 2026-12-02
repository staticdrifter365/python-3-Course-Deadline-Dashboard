import unittest

from app import get_ai_followup_questions


class AIFollowupQuestionTests(unittest.TestCase):
    def test_only_missing_required_fields_are_asked(self):
        event = {
            "course_name": "Python",
            "title": "",
            "category": "作業",
            "due_date": "2026-12-20",
            "due_time": "",
            "summary": "上傳 PDF 報告與程式，檔名需包含學號。",
        }

        questions = get_ai_followup_questions(event)

        self.assertEqual(
            ["title"],
            [question[0] for question in questions],
        )

    def test_missing_deadline_does_not_require_followup(self):
        event = {
            "course_name": "Python",
            "title": "期末專題",
            "category": "作業",
            "due_date": "",
            "due_time": "",
            "summary": "上傳 PDF 報告與程式。",
            "source_text": "Python 期末專題公告",
        }

        self.assertEqual([], get_ai_followup_questions(event))

    def test_complete_event_needs_no_followup(self):
        event = {
            "course_name": "Python",
            "title": "期末專題",
            "category": "作業",
            "due_date": "2026-12-20",
            "due_time": "23:59",
            "summary": "上傳 PDF 報告與程式。",
            "source_text": "Python 期末專題公告",
        }

        self.assertEqual([], get_ai_followup_questions(event))

    def test_invalid_deadline_format_is_asked_again(self):
        event = {
            "course_name": "Python",
            "title": "期末專題",
            "category": "作業",
            "due_date": "2026-2-30",
            "due_time": "23:59",
            "summary": "上傳 PDF 報告與程式。",
            "source_text": "Python 期末專題公告",
        }

        questions = get_ai_followup_questions(event)

        self.assertEqual(["due_date"], [question[0] for question in questions])


if __name__ == "__main__":
    unittest.main()

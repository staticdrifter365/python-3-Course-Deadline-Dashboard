import os
import tempfile
import unittest
from datetime import datetime

from app import (
    export_ics,
    filter_events,
    get_countdown,
    get_pending_reminders,
    get_read_reminders,
    load_events,
    has_deadline,
    parse_due_datetime,
    prepare_deadline_event,
    save_events,
    update_event,
    validate_event,
    validate_saved_event,
)


def make_event(event_id=1, due_date="", due_time="", title="期末專題"):
    return {
        "id": event_id,
        "course_name": "Python",
        "title": title,
        "category": "作業",
        "due_date": due_date,
        "due_time": due_time,
        "summary": "繳交報告與程式。",
        "source_text": "",
        "read_reminders": [],
    }


class OptionalDeadlineTests(unittest.TestCase):
    def test_blank_deadline_is_valid_and_parses_as_none(self):
        event = make_event()

        self.assertIsNone(parse_due_datetime(event))
        self.assertEqual([], validate_event(event, datetime(2026, 1, 1)))
        validate_saved_event(event, 1)

    def test_partial_deadline_is_rejected_by_validation_and_saved_data(self):
        event = make_event(due_date="2026-12-20")

        self.assertIn(
            "到期日期與時間格式不正確。",
            validate_event(event, datetime(2026, 1, 1)),
        )
        with self.assertRaisesRegex(ValueError, "日期或時間格式錯誤"):
            validate_saved_event(event, 1)

    def test_date_only_defaults_to_next_day_midnight_with_reminders(self):
        event = make_event(due_date="2026-12-30")
        event["read_reminders"] = ["one_hour_before"]

        prepared, confirmation = prepare_deadline_event(event)

        self.assertEqual("2026-12-31", prepared["due_date"])
        self.assertEqual("00:00", prepared["due_time"])
        self.assertTrue(has_deadline(prepared))
        self.assertIsNotNone(confirmation)
        self.assertEqual(
            ["day_before_8am", "six_hours_before"],
            [
                reminder["code"]
                for reminder in get_pending_reminders(
                    [prepared],
                    datetime(2026, 12, 30, 18, 0),
                )
            ],
        )

    def test_time_only_is_retained_without_reminders(self):
        event = make_event(due_time="17:00")

        prepared, confirmation = prepare_deadline_event(event)

        self.assertEqual("", prepared["due_date"])
        self.assertEqual("", prepared["due_time"])
        self.assertEqual("17:00", prepared["due_time_partial"])
        self.assertFalse(has_deadline(prepared))
        self.assertIsNone(parse_due_datetime(prepared))
        self.assertEqual(
            [],
            get_pending_reminders(
                [prepared],
                datetime(2026, 12, 20),
            ),
        )
        self.assertIn("不會啟用提醒", confirmation)

    def test_incomplete_date_and_time_are_retained_without_reminders(self):
        event = make_event(due_date="30號", due_time="5點")

        prepared, confirmation = prepare_deadline_event(event)

        self.assertEqual("30號", prepared["due_date_partial"])
        self.assertEqual("5點", prepared["due_time_partial"])
        self.assertFalse(has_deadline(prepared))
        self.assertIsNone(parse_due_datetime(prepared))
        self.assertIn("日期：30號", confirmation)
        self.assertIn("時間：5點", confirmation)
        validate_saved_event(prepared, 1)
        self.assertEqual([], validate_event(prepared, datetime(2026, 1, 1)))

    def test_partial_deadline_round_trips_and_is_not_exported(self):
        event, _ = prepare_deadline_event(
            make_event(due_date="30號", due_time="5點")
        )
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "deadlines.json")

            save_events([event], path)
            loaded_events = load_events(path)

        self.assertEqual("30號", loaded_events[0]["due_date_partial"])
        self.assertEqual("5點", loaded_events[0]["due_time_partial"])
        self.assertNotIn("SUMMARY:期末專題", export_ics(loaded_events))

    def test_complete_date_and_time_needs_no_confirmation(self):
        event = make_event(due_date="2026-12-20", due_time="5:00")

        prepared, confirmation = prepare_deadline_event(event)

        self.assertTrue(has_deadline(prepared))
        self.assertEqual("05:00", prepared["due_time"])
        self.assertIsNone(confirmation)

    def test_blank_deadline_round_trips_through_json_storage(self):
        event = make_event()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "deadlines.json")

            save_events([event], path)

            self.assertEqual([event], load_events(path))

    def test_undated_events_are_not_reminded_or_counted_down(self):
        event = make_event()
        now = datetime(2026, 12, 20, 12, 0)

        self.assertEqual([], get_pending_reminders([event], now))
        self.assertEqual([], get_read_reminders([event], now))
        self.assertEqual(("無期限", False), get_countdown("", "", now))

    def test_undated_events_sort_after_dated_and_are_excluded_from_ics(self):
        dated = make_event(
            event_id=1,
            due_date="2026-12-21",
            due_time="12:00",
            title="有期限",
        )
        undated = make_event(event_id=2, title="無期限")
        events = [undated, dated]

        self.assertEqual(
            ["有期限", "無期限"],
            [event["title"] for event in filter_events(events)],
        )
        calendar = export_ics(events)
        self.assertEqual(1, calendar.count("BEGIN:VEVENT"))
        self.assertIn("SUMMARY:有期限", calendar)
        self.assertNotIn("SUMMARY:無期限", calendar)

    def test_clearing_deadline_clears_read_reminders(self):
        event = make_event(
            due_date="2026-12-21",
            due_time="12:00",
        )
        event["read_reminders"] = ["one_hour_before"]
        updates = {
            "due_date": "",
            "due_time": "",
            "summary": event["summary"],
        }

        updated_events = update_event([event], event["id"], updates)

        self.assertEqual([], updated_events[0]["read_reminders"])
        self.assertEqual("", updated_events[0]["due_date"])
        self.assertEqual("", updated_events[0]["due_time"])


if __name__ == "__main__":
    unittest.main()

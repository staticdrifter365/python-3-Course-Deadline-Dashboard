"""測試完整、部分及空白期限的規則，以及 JSON 與日曆輸出。"""

import os
import tempfile
import unittest
from datetime import datetime

from streamlit.testing.v1 import AppTest

from app import (
    delete_events,
    export_ics,
    filter_events,
    find_duplicate_event,
    get_countdown,
    get_pending_reminders,
    get_read_reminders,
    has_deadline,
    load_events,
    parse_due_datetime,
    prepare_deadline_event,
    save_events,
    update_event,
    validate_event,
    validate_saved_event,
)


def make_event(event_id=1, due_date="", due_time="", title="期末專題"):
    """建立期限測試所需的最小事項字典。"""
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
    """用不同日期文字驗證期限解析、儲存、提醒和匯出行為。"""

    def test_blank_deadline_is_valid_and_parses_as_none(self):
        """空白期限可儲存，解析結果為 None，不產生錯誤。"""
        event = make_event()

        self.assertIsNone(parse_due_datetime(event))
        self.assertEqual([], validate_event(event, datetime(2026, 1, 1)))
        validate_saved_event(event, 1)

    def test_partial_deadline_is_rejected_by_validation_and_saved_data(self):
        """只存完整日期而缺少時間時，不能當成完整期限。"""
        event = make_event(due_date="2026-12-20")

        self.assertIn(
            "到期日期與時間格式不正確。",
            validate_event(event, datetime(2026, 1, 1)),
        )
        with self.assertRaisesRegex(ValueError, "日期或時間格式錯誤"):
            validate_saved_event(event, 1)

    def test_date_only_defaults_to_next_day_midnight_with_reminders(self):
        """只輸入日期時，確認後期限預設為隔天午夜並啟用提醒。"""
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

    def test_yearless_month_day_uses_current_or_next_year(self):
        """未寫年份的月日會推定為最近尚未過期的今年或明年。"""
        now = datetime(2026, 12, 25, 12, 0)
        current_year_event = make_event(due_date="12/28", due_time="23:59")
        next_year_event = make_event(due_date="1月1日", due_time="23:59")

        current_year_prepared, current_year_confirmation = prepare_deadline_event(
            current_year_event,
            now,
        )
        next_year_prepared, next_year_confirmation = prepare_deadline_event(
            next_year_event,
            now,
        )

        self.assertEqual("2026-12-28", current_year_prepared["due_date"])
        self.assertEqual("2027-01-01", next_year_prepared["due_date"])
        self.assertIn("推定為 2026-12-28", current_year_confirmation)
        self.assertIn("推定為 2027-01-01", next_year_confirmation)

    def test_yearless_date_already_past_rolls_forward(self):
        """公告月日已過期時，推定年份會往後延一年。"""
        event = make_event(due_date="12/24", due_time="23:59")

        prepared, confirmation = prepare_deadline_event(
            event,
            datetime(2026, 12, 25, 12, 0),
        )

        self.assertEqual("2027-12-24", prepared["due_date"])
        self.assertIn("推定為 2027-12-24", confirmation)

    def test_yearless_same_day_with_past_time_rolls_forward(self):
        """同一天但時間已過期時，也會推定到下一年。"""
        event = make_event(due_date="12/25", due_time="11:59")

        prepared, _ = prepare_deadline_event(
            event,
            datetime(2026, 12, 25, 12, 0),
        )

        self.assertEqual("2027-12-25", prepared["due_date"])

    def test_yearless_chinese_date_with_weekday_is_parsed(self):
        """日期後的中文星期文字不會妨礙月日解析。"""
        event = make_event(due_date="12月11日（五）", due_time="23:59")

        prepared, _ = prepare_deadline_event(
            event,
            datetime(2026, 12, 4, 12, 0),
        )

        self.assertEqual("2026-12-11", prepared["due_date"])

    def test_yearless_leap_day_uses_next_valid_year(self):
        """閏日只會採用有效的閏年，不會建立不存在的日期。"""
        event = make_event(due_date="2/29", due_time="23:59")

        prepared, confirmation = prepare_deadline_event(
            event,
            datetime(2026, 1, 1, 12, 0),
        )

        self.assertEqual("2028-02-29", prepared["due_date"])
        self.assertIn("推定為 2028-02-29", confirmation)

    def test_yearless_date_only_infers_year_before_next_day_default(self):
        """先為月日推定年份，再套用日期-only 隔天午夜規則。"""
        event = make_event(due_date="1/1")

        prepared, confirmation = prepare_deadline_event(
            event,
            datetime(2026, 12, 25, 12, 0),
        )

        self.assertEqual("2027-01-02", prepared["due_date"])
        self.assertEqual("00:00", prepared["due_time"])
        self.assertIn("推定為 2027-01-01", confirmation)
        self.assertIn("期限將設為 2027-01-02 00:00", confirmation)

    def test_invalid_yearless_month_day_remains_partial(self):
        """像 2 月 30 日這種無效月日會保留原文，不猜年份。"""
        event = make_event(due_date="2/30", due_time="23:59")

        prepared, confirmation = prepare_deadline_event(
            event,
            datetime(2026, 1, 1, 12, 0),
        )

        self.assertEqual("2/30", prepared["due_date_partial"])
        self.assertFalse(has_deadline(prepared))
        self.assertNotIn("推定為", confirmation)

    def test_date_only_at_maximum_date_reports_error(self):
        """最大日期無法再加一天時，明確回報錯誤而非溢位。"""
        with self.assertRaisesRegex(ValueError, "無法設定為隔天"):
            prepare_deadline_event(make_event(due_date="9999-12-31"))

    def test_time_only_is_retained_without_reminders(self):
        """只填時間會保存為部分期限，但不產生倒數或提醒。"""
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
        """不完整日期和時間保留原文，並排除在提醒及期限計算之外。"""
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
        """部分期限存入再讀回後保留文字，但不輸出到 iCalendar。"""
        event, _ = prepare_deadline_event(
            make_event(due_date="30號", due_time="5點")
        )
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "deadlines.json")

            save_events([event], path)
            loaded_events = load_events(path)

        self.assertEqual("30號", loaded_events[0]["due_date_partial"])
        self.assertEqual("5點", loaded_events[0]["due_time_partial"])
        self.assertNotIn("SUMMARY:Python-期末專題", export_ics(loaded_events))

    def test_complete_date_and_time_needs_no_confirmation(self):
        """完整且有效的日期時間可直接解析，不需要額外確認提示。"""
        event = make_event(due_date="2026-12-20", due_time="5:00")

        prepared, confirmation = prepare_deadline_event(event)

        self.assertTrue(has_deadline(prepared))
        self.assertEqual("05:00", prepared["due_time"])
        self.assertIsNone(confirmation)

    def test_clearing_selected_date_preserves_partial_date_text(self):
        """清除日期選擇器時保留使用者輸入的部分日期文字。"""
        source = """
import streamlit as st
from app import clear_date_selection

with st.form("date_form"):
    st.date_input("Date", value=None, key="selected_date")
    st.text_input("Partial date", value="30號", key="partial_date")
    st.form_submit_button(
        "Clear date",
        on_click=clear_date_selection,
        args=("selected_date",),
    )
    st.form_submit_button("Save")
"""
        app = AppTest.from_string(source)
        app.session_state["selected_date"] = datetime(2026, 12, 30).date()
        app.run()

        app.button[0].click().run()

        self.assertIsNone(app.date_input[0].value)
        self.assertEqual("30號", app.text_input[0].value)
        self.assertEqual([], app.exception)

    def test_blank_summary_is_valid_and_omitted_from_ics_description(self):
        """摘要可留白；匯出日曆時不產生空摘要欄位。"""
        event = make_event(
            due_date="2026-12-20",
            due_time="23:59",
        )
        event["summary"] = ""

        self.assertEqual([], validate_event(event, datetime(2026, 1, 1)))
        calendar = export_ics([event])

        self.assertIn("SUMMARY:Python-期末專題", calendar)
        self.assertNotIn("摘要：", calendar)

    def test_summary_must_be_text_even_when_it_is_optional(self):
        """摘要可以空白，但資料型別仍必須是文字。"""
        event = make_event()
        event["summary"] = None

        self.assertIn(
            "公告重點摘要格式不正確。",
            validate_event(event, datetime(2026, 1, 1)),
        )

    def test_ics_exports_taiwan_time_as_utc_with_three_alarms(self):
        """匯出結果會轉換台灣時間，並包含三種提醒。"""
        event = make_event(
            due_date="2026-12-20",
            due_time="23:59",
        )

        calendar = export_ics([event])

        self.assertIn("DTSTART:20261220T155900Z", calendar)
        self.assertIn("DTEND:20261220T162900Z", calendar)
        self.assertEqual(3, calendar.count("BEGIN:VALARM"))
        self.assertIn("TRIGGER:-P1DT15H59M", calendar)
        self.assertIn("TRIGGER:-PT6H", calendar)
        self.assertIn("TRIGGER:-PT1H", calendar)

    def test_duplicate_detection_matches_course_title_and_deadline(self):
        """只有課程、事項名稱和期限都相同時才視為可能重複。"""
        existing = make_event(
            due_date="2026-12-20",
            due_time="23:59",
        )
        deadline = parse_due_datetime(existing)

        self.assertTrue(
            find_duplicate_event([existing], "Python", "期末專題", deadline)
        )
        self.assertFalse(
            find_duplicate_event([existing], "資料結構", "期末專題", deadline)
        )

    def test_blank_deadline_round_trips_through_json_storage(self):
        """沒有期限的事項仍能正常寫入並從 JSON 讀回。"""
        event = make_event()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "deadlines.json")

            save_events([event], path)

            self.assertEqual([event], load_events(path))

    def test_undated_events_are_not_reminded_or_counted_down(self):
        """無期限事項不產生待處理或已讀提醒，也沒有倒數。"""
        event = make_event()
        now = datetime(2026, 12, 20, 12, 0)

        self.assertEqual([], get_pending_reminders([event], now))
        self.assertEqual([], get_read_reminders([event], now))
        self.assertEqual(("無期限", False), get_countdown("", "", now))

    def test_undated_events_sort_after_dated_and_are_excluded_from_ics(self):
        """無期限事項排在有期限事項後面，且不匯出到日曆。"""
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
        self.assertIn("SUMMARY:Python-有期限", calendar)
        self.assertNotIn("SUMMARY:Python-無期限", calendar)

    def test_clearing_deadline_clears_read_reminders(self):
        """清除完整期限時同步清空已讀提醒，避免舊狀態殘留。"""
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

    def test_bulk_delete_removes_only_selected_events(self):
        """批次刪除只移除指定 ID，且不直接改動原始清單。"""
        events = [
            make_event(event_id=1),
            make_event(event_id=2),
            make_event(event_id=3),
        ]

        updated_events = delete_events(events, {1, 3})

        self.assertEqual([2], [event["id"] for event in updated_events])
        self.assertEqual([1, 2, 3], [event["id"] for event in events])


if __name__ == "__main__":
    unittest.main()

"""測試單筆、全選及分區批次刪除的確認流程。"""

import unittest
from streamlit.testing.v1 import AppTest


def make_event(
    event_id,
    due_date="2026-12-20",
    due_time="23:59",
):
    """建立單筆用於刪除測試的期限資料。"""
    return {
        "id": event_id,
        "course_name": "Python",
        "title": f"事項 {event_id}",
        "category": "作業",
        "due_date": due_date,
        "due_time": due_time,
        "due_date_partial": "",
        "due_time_partial": "",
        "summary": "",
        "source_text": "",
        "read_reminders": [],
    }


def create_bulk_delete_app(events):
    """用 AppTest 開啟主頁，並以假儲存函式記錄最後保留的 ID。"""
    source = """
import streamlit as st
from unittest.mock import patch
import app

events = EVENTS

def capture_deleted_events(updated_events, message, **kwargs):
    st.session_state["saved_event_ids"] = [
        event["id"] for event in updated_events
    ]

with patch.object(app, "load_events", return_value=events), patch.object(
    app, "save_and_refresh", side_effect=capture_deleted_events
):
    app.main()
"""
    return AppTest.from_string(
        source.replace("EVENTS", repr(events))
    )


class BulkDeleteTests(unittest.TestCase):
    """確認勾選和刪除不會意外移除未選取的事項。"""

    def test_select_all_and_clear_selection(self):
        """全選和清除按鈕會正確設定每筆事項的勾選狀態。"""
        page = create_bulk_delete_app(
            [make_event(1), make_event(2), make_event(3)]
        ).run()

        page.button(key="bulk_delete_select_visible").click().run()
        self.assertTrue(
            all(
                page.session_state[f"bulk_delete_{event_id}"]
                for event_id in (1, 2, 3)
            )
        )

        page.button(key="bulk_delete_clear_selection").click().run()
        self.assertFalse(
            any(
                page.session_state[f"bulk_delete_{event_id}"]
                for event_id in (1, 2, 3)
            )
        )
        self.assertEqual([], page.exception)

    def test_selected_events_require_confirmation_before_deletion(self):
        """未勾選二次確認時不刪除，確認後只移除勾選事項。"""
        page = create_bulk_delete_app(
            [make_event(1), make_event(2), make_event(3)]
        ).run()

        page.checkbox(key="bulk_delete_1").check().run()
        page.checkbox(key="bulk_delete_2").check().run()
        page.button(key="bulk_delete_start").click().run()

        self.assertEqual(
            [1, 2],
            page.session_state["pending_bulk_delete"]["event_ids"],
        )
        page.button(key="bulk_delete_confirm_submit_1").click().run()
        self.assertNotIn("saved_event_ids", page.session_state)

        page.checkbox(key="confirm_bulk_delete_1").check()
        page.button(key="bulk_delete_confirm_submit_1").click().run()

        self.assertEqual([3], page.session_state["saved_event_ids"])
        self.assertNotIn("pending_bulk_delete", page.session_state)
        self.assertEqual([], page.exception)

    def test_section_delete_controls_only_change_that_sections_selection(self):
        """各清單區塊的全選及清除按鈕不會影響其他區塊。"""
        events = [
            make_event(1),
            make_event(2, due_date="", due_time=""),
            make_event(3, due_date="2026-11-20"),
        ]
        page = create_bulk_delete_app(events).run()

        page.checkbox(key="bulk_delete_2").check().run()
        page.button(key="bulk_delete_select_upcoming").click().run()

        self.assertTrue(page.session_state["bulk_delete_1"])
        self.assertTrue(page.session_state["bulk_delete_2"])
        self.assertFalse(page.session_state["bulk_delete_3"])

        page.button(key="bulk_delete_clear_upcoming").click().run()

        self.assertFalse(page.session_state["bulk_delete_1"])
        self.assertTrue(page.session_state["bulk_delete_2"])
        self.assertFalse(page.session_state["bulk_delete_3"])

        page.button(key="bulk_delete_clear_undated").click().run()
        self.assertFalse(page.session_state["bulk_delete_2"])
        page.button(key="bulk_delete_select_undated").click().run()
        self.assertTrue(page.session_state["bulk_delete_2"])
        self.assertFalse(page.session_state["bulk_delete_1"])
        self.assertFalse(page.session_state["bulk_delete_3"])

        page.button(key="bulk_delete_clear_undated").click().run()
        page.button(key="bulk_delete_select_expired").click().run()
        self.assertTrue(page.session_state["bulk_delete_3"])
        self.assertFalse(page.session_state["bulk_delete_1"])
        self.assertFalse(page.session_state["bulk_delete_2"])
        page.button(key="bulk_delete_clear_expired").click().run()

        page.button(key="bulk_delete_select_upcoming").click().run()
        page.button(key="bulk_delete_start_upcoming").click().run()

        self.assertEqual(
            [1],
            page.session_state["pending_bulk_delete"]["event_ids"],
        )
        page.checkbox(key="confirm_bulk_delete_1").check()
        page.button(key="bulk_delete_confirm_submit_1").click().run()

        self.assertEqual([2, 3], page.session_state["saved_event_ids"])
        self.assertEqual([], page.exception)


if __name__ == "__main__":
    unittest.main()

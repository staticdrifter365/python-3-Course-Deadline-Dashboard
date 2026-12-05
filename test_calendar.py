"""測試月曆日期選取、月份切換和事項詳情顯示。"""

import unittest
from datetime import date

from streamlit.testing.v1 import AppTest


def make_event(
    event_id,
    due_date="",
    due_date_partial="",
    due_time="",
    due_time_partial="",
    title=None,
    course_name="Python",
    summary="",
    source_text="",
):
    """建立可設定完整或部分期限的測試事項字典。"""
    return {
        "id": event_id,
        "course_name": course_name,
        "title": title or f"事項 {event_id}",
        "category": "作業",
        "due_date": due_date,
        "due_date_partial": due_date_partial,
        "due_time": due_time,
        "due_time_partial": due_time_partial,
        "summary": summary,
        "source_text": source_text,
    }


def create_calendar_app(events):
    """建立只執行月曆元件的 Streamlit AppTest 頁面。"""
    source = """
import app

app.render_deadline_calendar(EVENTS)
"""
    return AppTest.from_string(source.replace("EVENTS", repr(events)))


class DeadlineCalendarTests(unittest.TestCase):
    """用不同日期和事項清單測試月曆的互動功能。"""

    def test_calendar_includes_full_partial_date_but_does_not_guess(self):
        """月曆只顯示可辨識的日期，不替模糊日期猜測月份或年份。"""
        events = [
            make_event(1, due_date="2026-12-20", due_time="23:59"),
            make_event(
                2,
                due_date_partial="2026-12-20",
                due_time_partial="5點",
            ),
            make_event(3, due_date_partial="30號"),
            make_event(4),
        ]
        page = create_calendar_app(events)
        page.session_state["calendar_month"] = date(2026, 12, 1)
        page = page.run()

        day_button = page.button(key="calendar_day_2026-12-20")
        self.assertEqual("20日(2項)", day_button.label)
        page.button(key="calendar_day_2026-12-20").click().run()

        self.assertEqual(
            ["2026-12-20"],
            page.session_state["calendar_selected_dates"],
        )
        self.assertTrue(
            any("事項 1" in str(item.value) for item in page.markdown)
        )
        self.assertTrue(
            any("事項 2" in str(item.value) for item in page.markdown)
        )
        self.assertTrue(
            any("2 筆日期未完整或無期限" in str(item.value) for item in page.caption)
        )
        self.assertEqual([], page.exception)

    def test_date_previews_use_truncated_course_name_and_category(self):
        """日期預覽顯示縮短課名與類別，完整內容留給事項詳情。"""
        events = [
            make_event(
                1,
                due_date="2026-12-06",
                title="期末專題分組表單與初步題目繳交",
                course_name="影像模擬與處理",
            )
        ]
        page = create_calendar_app(events)
        page.session_state["calendar_month"] = date(2026, 12, 1)
        page = page.run()

        self.assertEqual(
            "6日(1項)",
            page.button(key="calendar_day_2026-12-06").label,
        )
        self.assertEqual(
            "影像模擬｜作業",
            page.button(key="calendar_event_1").label,
        )

    def test_calendar_event_selection_shows_full_details_and_can_be_toggled(self):
        """選取月曆事項會展開摘要及原文，再點一次可取消選取。"""
        events = [
            make_event(
                1,
                due_date="2026-12-06",
                due_time="23:59",
                title="期末專題分組表單與初步題目繳交",
                course_name="影像模擬與處理",
                summary="請先提交分組與初步題目。",
                source_text="完整公告原文。",
            ),
            make_event(
                2,
                due_date="2026-12-07",
                title="第二筆事項",
                course_name="數學課",
                summary="第二筆摘要。",
            ),
        ]
        page = create_calendar_app(events)
        page.session_state["calendar_month"] = date(2026, 12, 1)
        page = page.run()

        page.button(key="calendar_event_1").click().run()

        self.assertEqual([1], page.session_state["calendar_selected_event_ids"])
        first_event_details = [
            item
            for item in page.expander
            if item.label
            == "影像模擬與處理｜期末專題分組表單與初步題目繳交"
        ]
        self.assertEqual(1, len(first_event_details))
        self.assertTrue(first_event_details[0].proto.expanded)
        self.assertTrue(
            any("公告重點" in str(item.value) for item in page.markdown)
        )
        self.assertEqual(["完整公告原文。"], [item.value for item in page.text_area])

        page.button(key="calendar_event_2").click().run()
        self.assertEqual([1, 2], page.session_state["calendar_selected_event_ids"])
        self.assertTrue(
            any(item.label == "數學課｜第二筆事項" for item in page.expander)
        )

        page.button(key="calendar_event_1").click().run()

        self.assertEqual([2], page.session_state["calendar_selected_event_ids"])
        self.assertFalse(
            any(
                item.label
                == "影像模擬與處理｜期末專題分組表單與初步題目繳交"
                for item in page.expander
            )
        )
        page.button(key="calendar_event_2").click().run()
        self.assertEqual([], page.session_state["calendar_selected_event_ids"])
        self.assertFalse(
            any("已選事項詳細內容" in str(item.value) for item in page.markdown)
        )
        self.assertEqual([], page.exception)

    def test_multiple_dates_can_be_selected_and_toggled_off(self):
        """使用者可同時選取多個日期，也能逐一取消。"""
        events = [
            make_event(1, due_date="2026-12-20"),
            make_event(2, due_date="2026-12-21"),
        ]
        page = create_calendar_app(events)
        page.session_state["calendar_month"] = date(2026, 12, 1)
        page = page.run()

        page.button(key="calendar_day_2026-12-20").click().run()
        page.button(key="calendar_day_2026-12-21").click().run()

        self.assertEqual(
            ["2026-12-20", "2026-12-21"],
            page.session_state["calendar_selected_dates"],
        )
        self.assertTrue(
            any(
                "2026 年 12 月 20 日 的事項" in str(item.value)
                for item in page.markdown
            )
        )
        self.assertTrue(
            any(
                "2026 年 12 月 21 日 的事項" in str(item.value)
                for item in page.markdown
            )
        )

        page.button(key="calendar_day_2026-12-20").click().run()

        self.assertEqual(
            ["2026-12-21"],
            page.session_state["calendar_selected_dates"],
        )
        self.assertEqual([], page.exception)

    def test_month_navigation_keeps_selected_dates(self):
        """切換月份時保留已選日期，避免不必要地清除使用者選擇。"""
        page = create_calendar_app([]).run()
        page.session_state["calendar_month"] = date(2026, 12, 1)
        page.session_state["calendar_year_selector"] = 2026
        page.session_state["calendar_month_selector"] = 12
        page.session_state["calendar_selected_dates"] = ["2026-12-20"]
        page.run()

        page.button(key="calendar_next_month").click().run()

        self.assertEqual(date(2027, 1, 1), page.session_state["calendar_month"])
        self.assertEqual(2027, page.session_state["calendar_year_selector"])
        self.assertEqual(1, page.session_state["calendar_month_selector"])
        self.assertEqual(
            ["2026-12-20"],
            page.session_state["calendar_selected_dates"],
        )
        self.assertEqual([], page.exception)

    def test_month_and_year_selectors_change_displayed_month(self):
        """年月下拉選單會更新月曆顯示月份。"""
        page = create_calendar_app([]).run()
        page.selectbox(key="calendar_year_selector").select(2027).run()
        page.selectbox(key="calendar_month_selector").select(3).run()

        self.assertEqual(date(2027, 3, 1), page.session_state["calendar_month"])
        self.assertEqual([], page.exception)


if __name__ == "__main__":
    unittest.main()

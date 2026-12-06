"""測試新增事項的確認表單與可能重複事項的防誤刪流程。"""

import unittest

import app
from streamlit.testing.v1 import AppTest


def create_confirmation_app(pending):
    """建立一般確認頁面，並用假儲存函式觀察是否真的確認。"""
    source = """
import streamlit as st
import app

def fake_save(events, message, **kwargs):
    st.session_state["saved"] = True

app.save_and_refresh = fake_save
if "pending_deadline_save" not in st.session_state:
    st.session_state["pending_deadline_save"] = PENDING
app.render_pending_save_confirmation()
"""
    return AppTest.from_string(
        source.replace("PENDING", repr(pending))
    )


def create_ai_confirmation_app(pending):
    """建立 AI 區塊中的確認畫面，檢查表單是否放在正確位置。"""
    source = """
import streamlit as st
import app

st.session_state["pending_deadline_save"] = PENDING
with st.expander("AI 公告整理"):
    app.render_pending_save_confirmation(location="ai_drafts")
app.render_pending_save_confirmation()
"""
    return AppTest.from_string(
        source.replace("PENDING", repr(pending))
    )


class DuplicateConfirmationTests(unittest.TestCase):
    """驗證二次確認表單能嵌入不同新增流程並阻止未確認儲存。"""

    def test_manual_previous_question_preserves_answers(self):
        """返回上一題後可修改答案，並保留尚未送出的下一題內容。"""
        app_test = AppTest.from_string(
            "from unittest.mock import patch\n"
            "import app\n"
            "with patch.object(app, 'load_events', return_value=[]):\n"
            "    app.main()\n"
        ).run()
        self.assertFalse(any(button.label == "上一題" for button in app_test.button))
        app_test.text_input(key="add_chat_course_name").set_value("代數")
        app_test.button(key="add_chat_submit_course_name").click().run()

        app_test.text_input(key="add_chat_title").set_value("期末報告")
        app_test.button(key="add_chat_back").click().run()
        self.assertEqual("代數", app_test.text_input(key="add_chat_course_name").value)

        app_test.text_input(key="add_chat_course_name").set_value("線性代數")
        app_test.button(key="add_chat_submit_course_name").click().run()
        self.assertEqual("期末報告", app_test.text_input(key="add_chat_title").value)
        app_test.button(key="add_chat_submit_title").click().run()
        self.assertEqual(4, len(app_test.session_state["add_chat_messages"]))

        app_test.button(key="add_chat_submit_category").click().run()
        app_test.text_input(key="add_chat_partial_due_date").set_value("30號")
        app_test.button(key="add_chat_submit_due_date").click().run()
        app_test.button(key="add_chat_back").click().run()
        self.assertEqual("30號", app_test.text_input(key="add_chat_partial_due_date").value)
        self.assertEqual([], app_test.exception)

        app_test.button(key="add_chat_cancel_in_progress").click().run()
        self.assertEqual({}, app_test.session_state["add_chat_draft"])
        self.assertEqual({}, app_test.session_state["add_chat_unsubmitted"])
        self.assertEqual("", app_test.text_input(key="add_chat_course_name").value)

    def test_ai_confirmation_is_nested_under_ai_drafts(self):
        """AI 草稿的確認表單會顯示在 AI 公告整理區塊內。"""
        pending = {
            "events": [],
            "message": "AI drafts saved",
            "warning": False,
            "duplicate_confirmation_required": False,
            "duplicate_confirmation_key": "duplicate_save_confirmation_1",
            "reset_chat": False,
            "ai_drafts_after_save": [],
            "edit_form_version": None,
            "confirmation_messages": ["日期需確認"],
        }

        app_test = create_ai_confirmation_app(pending).run()

        self.assertEqual(1, len(app_test.expander))
        nested_forms = [
            element
            for element in app_test.expander[0].children.values()
            if element.type == "form"
        ]
        self.assertEqual(1, len(nested_forms))
        self.assertIn("pending_save_confirmation_form", str(nested_forms[0]))
        self.assertEqual([], app_test.exception)

    def test_manual_confirmation_can_render_inside_manual_expander(self):
        """手動新增的確認表單會顯示在手動輸入區塊內。"""
        pending = {
            "events": [],
            "message": "Manual item saved",
            "warning": False,
            "duplicate_confirmation_required": False,
            "duplicate_confirmation_key": "duplicate_save_confirmation_1",
            "reset_chat": True,
            "ai_drafts_after_save": None,
            "edit_form_version": None,
            "confirmation_messages": ["日期需確認"],
        }
        source = """
import streamlit as st
import app

st.session_state["pending_deadline_save"] = PENDING
with st.expander("手動逐題新增（不使用 AI）"):
    app.render_pending_save_confirmation(location="manual_add")
app.render_pending_save_confirmation()
"""
        app_test = AppTest.from_string(
            source.replace("PENDING", repr(pending))
        ).run()

        nested_forms = [
            element
            for element in app_test.expander[0].children.values()
            if element.type == "form"
        ]
        self.assertEqual(1, len(nested_forms))
        self.assertIn("pending_save_confirmation_form", str(nested_forms[0]))
        self.assertEqual([], app_test.exception)

    def test_duplicate_is_not_saved_until_acknowledged_and_confirmed(self):
        """可能重複時，必須先勾選確認並再次送出才執行儲存。"""
        pending = {
            "events": [],
            "message": "Possible duplicate",
            "warning": True,
            "duplicate_confirmation_required": True,
            "duplicate_confirmation_key": "duplicate_save_confirmation_1",
            "reset_chat": False,
            "ai_drafts_after_save": None,
            "edit_form_version": None,
            "confirmation_messages": [],
        }
        original_save = app.save_and_refresh
        try:
            app_test = create_confirmation_app(pending).run()
            app_test.button[1].click().run()

            self.assertFalse(app_test.session_state.get("saved", False))
            self.assertIsNotNone(
                app_test.session_state.get("pending_deadline_save")
            )

            app_test.checkbox[0].check()
            app_test.button[1].click().run()

            self.assertTrue(app_test.session_state.get("saved", False))
        finally:
            app.save_and_refresh = original_save

    def test_deadline_confirmation_still_requires_explicit_submission(self):
        """只有期限提示時不要求重複勾選，但仍須明確按確認送出。"""
        pending = {
            "events": [],
            "message": "Deadline confirmation",
            "warning": False,
            "duplicate_confirmation_required": False,
            "duplicate_confirmation_key": "duplicate_save_confirmation_1",
            "reset_chat": False,
            "ai_drafts_after_save": None,
            "edit_form_version": None,
            "confirmation_messages": ["日期需確認"],
        }
        original_save = app.save_and_refresh
        try:
            app_test = create_confirmation_app(pending).run()

            self.assertEqual([], list(app_test.checkbox))
            self.assertFalse(app_test.session_state.get("saved", False))
            app_test.button[1].click().run()

            self.assertTrue(app_test.session_state.get("saved", False))
        finally:
            app.save_and_refresh = original_save


if __name__ == "__main__":
    unittest.main()

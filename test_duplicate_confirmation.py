import unittest

import app
from streamlit.testing.v1 import AppTest


def create_confirmation_app(pending):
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
    def test_ai_confirmation_is_nested_under_ai_drafts(self):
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

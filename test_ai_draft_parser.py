"""測試 Gemini 公告草稿解析、圖片限制與相關 Streamlit 畫面。"""

import json
import unittest
from unittest.mock import MagicMock, call, patch

import app
from streamlit.testing.v1 import AppTest


def make_uploaded_image(mime_type="image/png", data=b"image-bytes"):
    """建立假的上傳圖片，避免測試需要讀取真實圖片檔。"""
    uploaded_image = MagicMock()
    uploaded_image.type = mime_type
    uploaded_image.getvalue.return_value = data
    uploaded_image.name = "announcement.png"
    uploaded_image.size = len(data)
    return uploaded_image


def make_gemini_client(response):
    """建立回傳指定 JSON 的假 Gemini 用戶端，不會連接網路。"""
    client = MagicMock()
    client.__enter__.return_value = client
    client.models.generate_content.return_value.text = json.dumps(response)
    return client


class AIDraftParserTests(unittest.TestCase):
    """集中測試 AI 公告整理的輸入、回應與表單行為。"""

    def test_missing_summary_from_model_defaults_to_empty_string(self):
        """模型沒回傳摘要時，草稿仍以空字串保存並可繼續使用。"""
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

    def test_multiple_images_use_multimodal_input_and_store_transcript(self):
        """多張圖片作為多模態輸入，辨識出的文字成為公告來源。"""
        announcement_text = "期末專題於 12 月 28 日 23:59 前繳交。"
        image_parts = [object(), object()]
        client = make_gemini_client(
            {
                "announcement_text": announcement_text,
                "events": [
                    {
                        "course_name": "Python",
                        "title": "期末專題",
                        "category": "作業",
                        "due_date": "12月28日",
                        "due_time": "23:59",
                        "summary": "繳交期末專題。",
                    }
                ],
            }
        )
        uploaded_images = [
            make_uploaded_image(),
            make_uploaded_image("image/jpeg", b"second-image"),
        ]

        with patch.object(
            app.st,
            "secrets",
            {"GEMINI_API_KEY": "test-key"},
        ), patch.object(
            app.genai,
            "Client",
            return_value=client,
        ), patch.object(
            app.types.Part,
            "from_bytes",
            side_effect=image_parts,
        ) as from_bytes:
            events = app.extract_announcement_draft(
                "",
                "Python",
                uploaded_images,
            )

        self.assertEqual(
            [
                call(data=b"image-bytes", mime_type="image/png"),
                call(data=b"second-image", mime_type="image/jpeg"),
            ],
            from_bytes.call_args_list,
        )
        model_contents = client.models.generate_content.call_args.kwargs[
            "contents"
        ]
        self.assertEqual(image_parts, model_contents[1:])
        self.assertIn("announcement_text", model_contents[0])
        self.assertEqual(announcement_text, events[0]["source_text"])

    def test_image_draft_rejects_missing_transcript(self):
        """圖片未能辨識出公告文字時，拒絕產生看似成功的草稿。"""
        client = make_gemini_client(
            {
                "announcement_text": " ",
                "events": [
                    {
                        "course_name": "Python",
                        "title": "期末專題",
                        "category": "作業",
                        "due_date": "2026-12-28",
                        "due_time": "23:59",
                    }
                ],
            }
        )
        uploaded_image = make_uploaded_image()

        with patch.object(
            app.st,
            "secrets",
            {"GEMINI_API_KEY": "test-key"},
        ), patch.object(
            app.genai,
            "Client",
            return_value=client,
        ), patch.object(
            app.types.Part,
            "from_bytes",
            return_value=object(),
        ):
            with self.assertRaisesRegex(ValueError, "未能辨識圖片"):
                app.extract_announcement_draft("", "", [uploaded_image])

    def test_image_upload_limits_are_checked_before_gemini_request(self):
        """確認圖片數量、格式和大小錯誤會在呼叫 Gemini 前被攔下。"""
        client = make_gemini_client({"events": []})
        uploaded_image = make_uploaded_image()
        too_many_images = [uploaded_image] * (
            app.MAX_ANNOUNCEMENT_IMAGES + 1
        )

        with patch.object(
            app.st,
            "secrets",
            {"GEMINI_API_KEY": "test-key"},
        ), patch.object(app.genai, "Client", return_value=client):
            with self.assertRaisesRegex(ValueError, "最多上傳"):
                app.extract_announcement_draft("", "", too_many_images)
            with self.assertRaisesRegex(ValueError, "格式不支援"):
                app.extract_announcement_draft(
                    "",
                    "",
                    [make_uploaded_image("image/gif")],
                )
            with patch.object(app, "MAX_ANNOUNCEMENT_IMAGE_BYTES", 4):
                with self.assertRaisesRegex(ValueError, "超過"):
                    app.extract_announcement_draft(
                        "",
                        "",
                        [make_uploaded_image(data=b"12345")],
                    )
            with patch.object(
                app,
                "MAX_ANNOUNCEMENT_IMAGES_TOTAL_BYTES",
                4,
            ):
                with self.assertRaisesRegex(ValueError, "圖片合計"):
                    app.extract_announcement_draft(
                        "",
                        "",
                        [
                            make_uploaded_image(data=b"123"),
                            make_uploaded_image(data=b"456"),
                        ],
                    )

        client.models.generate_content.assert_not_called()

    def test_text_and_images_cannot_be_submitted_together(self):
        """確認公告文字與圖片必須擇一輸入，不能同時送出。"""
        with self.assertRaisesRegex(ValueError, "其中一種方式"):
            app.extract_announcement_draft(
                "公告文字",
                "",
                [make_uploaded_image()],
            )

    def test_ai_and_manual_sections_render_separately(self):
        """確認 AI 與手動新增區各自呈現，且初始清單維持收合。"""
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
        """使用者開始逐題輸入後，手動新增區會保持展開。"""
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

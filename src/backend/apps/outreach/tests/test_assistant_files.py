"""业务助手上传文件：Word / Excel / CSV 转文字；PDF 和聊天截图存下，提问时交给模型；追问时接着带上。"""
import io
import json
import zipfile
from unittest import mock
from unittest.mock import patch

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APIClient, APITestCase

from apps.ai_gateway.llm.base import LLMFile, LLMRequest
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.ai_gateway.tests.test_openai import FakeHTTP, client as openai_client, ok_body
from apps.outreach.assistant import files, service
from apps.outreach.models import AssistantFile

from .test_api import grant
from .test_assistant import ANSWER, FakeKB, employee

BASE = "/api/v1/outreach"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 24


def docx_bytes():
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    xml = (f'<w:document {w}><w:body>'
           '<w:p><w:r><w:t>Quotation for Camp Shop</w:t></w:r></w:p>'
           '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Item</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Price</w:t></w:r></w:p></w:tc></w:tr>'
           '<w:tr><w:tc><w:p><w:r><w:t>Folding chair</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>8.50</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
           '</w:body></w:document>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def xlsx_bytes():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Orders"
    sheet.append(["SKU", "Qty"])
    sheet.append(["CH-01", 500])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


class ReadTests(SimpleTestCase):
    def test_docx_keeps_paragraphs_and_tables(self):
        text = files.read_text("q.docx", docx_bytes()).text
        self.assertEqual(text, "Quotation for Camp Shop\nItem | Price\nFolding chair | 8.50")

    def test_xlsx_and_csv(self):
        self.assertEqual(files.read_text("o.xlsx", xlsx_bytes()).text, "## Orders\nSKU\tQty\nCH-01\t500")
        self.assertEqual(files.read_text("o.csv", "a;b\n1;2\n".encode()).text, "a\tb\n1\t2")
        self.assertEqual(files.read_text("n.txt", "你好".encode("gb18030")).text, "你好")

    def test_long_text_truncated_and_bad_files_refused(self):
        result = files.read_text("long.txt", b"x" * (files.MAX_TEXT + 10))
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.text), files.MAX_TEXT)
        for name, data in [("a.exe", b"MZ"), ("b.docx", b"not a zip"), ("c.txt", b"   ")]:
            with self.assertRaises(files.FileReadError):
                files.read_text(name, data)
        with self.assertRaises(files.FileReadError):
            files.check_pdf(b"hello")

    def test_images_checked_by_content(self):
        self.assertEqual(files.check_upload("chat.png", PNG), "image")
        self.assertEqual(files.check_upload("chat.JPG", JPG), "image")
        self.assertEqual(files.check_upload("r.pdf", PDF), "pdf")
        with self.assertRaises(files.FileReadError):
            files.check_upload("chat.png", JPG)
        with self.assertRaises(files.FileReadError):
            files.check_upload("chat.webp", PNG)
        with self.assertRaises(files.FileReadError):
            files.read_text("chat.png", PNG)
        self.assertEqual(files.mime_type("a.jpeg"), "image/jpeg")

    def test_openai_sends_images_as_image_parts(self):
        from apps.ai_gateway.llm.openai import _input_part

        http = FakeHTTP(ok_body({"name": "A", "brand": "B"}))
        schema = {"type": "object", "properties": {"name": {"type": "string"}, "brand": {"type": "string"}},
                  "required": ["name", "brand"], "additionalProperties": False}
        request = LLMRequest(task="t", system="sys", user="usr", schema=schema, prompt_version="v",
                             files=(LLMFile("chat.png", "image/png", PNG), LLMFile("r.pdf", "application/pdf", PDF)))
        with patch("urllib.request.urlopen", http):
            openai_client().complete_json(request)
        content = json.loads(http.requests[0][0].data)["messages"][1]["content"]
        self.assertEqual(content[1]["type"], "image_url")
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,iVBORw0KGgo"))
        self.assertEqual(content[2]["type"], "file")
        self.assertEqual(_input_part(LLMFile("c.jpg", "image/jpeg", JPG))["type"], "input_image")
        self.assertEqual(_input_part(LLMFile("r.pdf", "application/pdf", PDF))["type"], "input_file")

    def test_openai_sends_pdf_as_file_part(self):
        http = FakeHTTP(ok_body({"name": "A", "brand": "B"}))
        schema = {"type": "object", "properties": {"name": {"type": "string"}, "brand": {"type": "string"}},
                  "required": ["name", "brand"], "additionalProperties": False}
        request = LLMRequest(task="t", system="sys", user="usr", schema=schema, prompt_version="v",
                             files=(LLMFile("r.pdf", "application/pdf", PDF),))
        with patch("urllib.request.urlopen", http):
            openai_client().complete_json(request)
        content = json.loads(http.requests[0][0].data)["messages"][1]["content"]
        self.assertEqual(content[0], {"type": "text", "text": "usr"})
        self.assertEqual(content[1]["type"], "file")
        self.assertEqual(content[1]["file"]["filename"], "r.pdf")
        self.assertTrue(content[1]["file"]["file_data"].startswith("data:application/pdf;base64,JVBERi0"))


@mock.patch("apps.outreach.assistant.service.get_kb_client", return_value=FakeKB())
class UploadApiTests(APITestCase):
    def setUp(self):
        self.user, self.employee = employee()
        grant(self.user, "outreach.view_assistantthread", "outreach.add_assistantthread")
        self.client = APIClient()
        self.client.force_login(self.user)

    def upload(self, name, data, client=None):
        return (client or self.client).post(f"{BASE}/assistant/files/", {"file": SimpleUploadedFile(name, data)}, format="multipart")

    def test_word_becomes_text(self, _kb):
        response = self.upload("报价.docx", docx_bytes())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["kind"], "text")
        self.assertIn("Folding chair | 8.50", response.data["data"]["text"])
        self.assertFalse(AssistantFile.objects.exists())
        self.assertEqual(self.upload("x.exe", b"MZ").status_code, 400)

    def test_pdf_goes_to_model_and_stays_for_follow_up(self, _kb):
        response = self.upload("BSCI 报告.pdf", PDF)
        self.assertEqual(response.status_code, 201, response.data)
        file_id = response.data["data"]["id"]
        # 别人用不了这个文件
        other_user, _ = employee("别人")
        grant(other_user, "outreach.view_assistantthread", "outreach.add_assistantthread")
        other = APIClient()
        other.force_login(other_user)
        self.assertEqual(other.post(f"{BASE}/assistant/", {"scenario": "research", "file_id": file_id}, format="json").status_code, 400)

        created = self.client.post(f"{BASE}/assistant/", {"scenario": "research", "file_id": file_id}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        thread = created.data["data"]
        self.assertEqual(thread["title"], "BSCI 报告.pdf")
        self.assertEqual(thread["messages"][0]["files"], [{"id": file_id, "filename": "BSCI 报告.pdf", "size": len(PDF)}])
        seen = []
        fake = FakeLLMClient({service.TASK: lambda request: seen.append(request) or ANSWER})
        service.process_next("w", llm=fake)
        self.assertEqual([(f.filename, f.data) for f in seen[0].files], [("BSCI 报告.pdf", PDF)])
        self.assertIn("【业务员上传的文件】BSCI 报告.pdf", seen[0].user)
        # 同一个文件不能再用第二次
        self.assertEqual(self.client.post(f"{BASE}/assistant/", {"scenario": "research", "file_id": file_id}, format="json").status_code, 400)

        self.client.post(f"{BASE}/assistant/{thread['id']}/follow_up/", {"question": "审核有效期到哪天？"}, format="json")
        service.process_next("w", llm=fake)
        self.assertEqual(len(seen[1].files), 1)

    def test_several_screenshots_in_one_question(self, _kb):
        ids = []
        for name, data in (("chat-1.png", PNG), ("chat-2.jpg", JPG), ("报价单.pdf", PDF)):
            response = self.upload(name, data)
            self.assertEqual(response.status_code, 201, response.data)
            self.assertEqual(response.data["data"]["kind"], "pdf" if name.endswith(".pdf") else "image")
            ids.append(response.data["data"]["id"])
        self.assertEqual(self.upload("fake.png", b"hello").status_code, 400)
        created = self.client.post(f"{BASE}/assistant/", {"scenario": "deal", "question": "客户已读不回", "file_ids": ids},
                                   format="json")
        self.assertEqual(created.status_code, 201, created.data)
        thread = created.data["data"]
        self.assertEqual([f["filename"] for f in thread["messages"][0]["files"]], ["chat-1.png", "chat-2.jpg", "报价单.pdf"])
        seen = []
        fake = FakeLLMClient({service.TASK: lambda request: seen.append(request) or ANSWER})
        service.process_next("w", llm=fake)
        self.assertEqual([(f.filename, f.mime_type) for f in seen[0].files],
                         [("chat-1.png", "image/png"), ("chat-2.jpg", "image/jpeg"), ("报价单.pdf", "application/pdf")])
        self.assertIn("【业务员上传的文件】chat-1.png、chat-2.jpg、报价单.pdf", seen[0].user)
        # 追问不带新图：接着看上一次那几张；带了新图就只看新的
        self.client.post(f"{BASE}/assistant/{thread['id']}/follow_up/", {"question": "客户又说太贵"}, format="json")
        service.process_next("w", llm=fake)
        self.assertEqual(len(seen[1].files), 3)
        new_id = self.upload("chat-3.png", PNG).data["data"]["id"]
        self.client.post(f"{BASE}/assistant/{thread['id']}/follow_up/", {"question": "这是新的", "file_ids": [new_id]}, format="json")
        service.process_next("w", llm=fake)
        self.assertEqual([f.filename for f in seen[2].files], ["chat-3.png"])
        # 一次最多 6 个
        many = [self.upload(f"c{i}.png", PNG).data["data"]["id"] for i in range(7)]
        self.assertEqual(self.client.post(f"{BASE}/assistant/", {"scenario": "deal", "file_ids": many}, format="json").status_code, 400)

import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_gateway.kb.obsidian import ObsidianKnowledgeBaseClient
from apps.outreach import sequences
from apps.outreach.assistant import library, service

from .test_sequences import Fixture, fake_llm


def page(title, *, status="已审核", access="内部", category="产品", body=""):
    return (f'---\ntitle: "{title}"\n分类: {category}\n更新日期: "2026-12-08"\nstatus: {status}\n访问级别: {access}\n'
            f'来源:\n  - "[[raw/x#1]]"\n---\n# {title}\n\n{body}\n')


MATCH_BODY = """本页说明每类产品推给哪类买家。

| 产品 | 最优客户 |
| --- | --- |
| [[wiki/术语表#XY-118|XY-118]] Hero 椅 | 户外品牌 |

## 待确认事项

> [!待确认]
> XY-118 规格尚未提供。

> [!冲突]
> 两种说法。
> 第二行。

## 相关页面

- [[wiki/产品/产品目录与型号系列]]
"""


def make_vault(root: Path):
    (root / "wiki" / "产品").mkdir(parents=True)
    (root / "wiki" / "公司").mkdir(parents=True)
    (root / "wiki" / "产品" / "产品与买家匹配.md").write_text(page("产品与买家匹配", body=MATCH_BODY), encoding="utf-8")
    (root / "wiki" / "产品" / "产品目录与型号系列.md").write_text(page("产品目录与型号系列", status="草稿", body="折叠椅、折叠床。"), encoding="utf-8")
    (root / "wiki" / "公司" / "经营数据与目标.md").write_text(page("经营数据与目标", access="机密", category="公司", body="销售额"), encoding="utf-8")
    (root / "wiki" / "公司" / "旧页.md").write_text(page("旧页", status="已过期", category="公司"), encoding="utf-8")


class ObsidianClientTests(SimpleTestCase):
    def test_filters_and_cleans_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_vault(Path(tmp))
            reviewed_only = ObsidianKnowledgeBaseClient(tmp)
            self.assertEqual([item.title for item in reviewed_only.list_items([])], ["产品与买家匹配"])
            with_drafts = ObsidianKnowledgeBaseClient(tmp, include_drafts=True)
            items = {item.title: item for item in with_drafts.list_items([])}
            self.assertEqual(set(items), {"产品与买家匹配", "产品目录与型号系列"})  # 机密、已过期不读
            self.assertEqual(with_drafts.list_items(["公司"]), [])
            content = items["产品与买家匹配"].content
            self.assertIn("| XY-118 Hero 椅 | 户外品牌 |", content)
            for gone in ("待确认", "冲突", "第二行", "规格尚未提供", "相关页面", "[["):
                self.assertNotIn(gone, content)
            self.assertEqual((items["产品与买家匹配"].id, items["产品与买家匹配"].category), ("wiki/产品/产品与买家匹配", "产品"))
            self.assertEqual(items["产品与买家匹配"].updated_at.date().isoformat(), "2026-12-08")
            self.assertEqual([item.title for item in with_drafts.search("折叠床", [])], ["产品目录与型号系列"])


@override_settings(OUTREACH_ENVIRONMENT="development")
class GenerationUsesKnowledgeBaseTests(Fixture, TestCase):
    def setUp(self):
        self.make_world()

    def test_fill_prompt_and_draft_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_vault(Path(tmp))
            llm = fake_llm()
            with override_settings(OUTREACH_KB_PROVIDER="obsidian", OUTREACH_KB_DIR=tmp, OUTREACH_KB_INCLUDE_DRAFTS=True,
                                   OUTREACH_KB_LETTER_PAGES=["产品与买家匹配", "产品目录与型号系列", "不存在的页"]):
                sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=llm)
        fill_prompt = next(call for call in llm.calls if call.task == "outreach.fill").user
        self.assertIn("OUR COMPANY:\n[产品与买家匹配]", fill_prompt)
        self.assertIn("折叠椅、折叠床。", fill_prompt)
        self.assertNotIn("规格尚未提供", fill_prompt)
        self.assertIn("SALES METHOD:\n## 五、判断规则与决策门", fill_prompt)
        self.assertNotIn("大宗师", fill_prompt)
        refs = sequence.drafts.get(step_number=1).kb_refs
        # 知识库页 + 写信参考的销售方法
        self.assertEqual([ref["title"] for ref in refs], ["产品与买家匹配", "产品目录与型号系列", "MAIL-01 客户相关性驱动的首次邮件"])

    def test_missing_vault_only_warns(self):
        with override_settings(OUTREACH_KB_PROVIDER="obsidian", OUTREACH_KB_DIR="/nonexistent-kb"):
            sequence = sequences.generate_sequence(contact=self.contact, actor_employee=self.employee, llm=fake_llm())
        self.assertTrue(any("知识库读不了" in w for w in sequence.generation["warnings"]))
        self.assertEqual(sequence.drafts.count(), 5)


class SameWordsAsBeforeTests(SimpleTestCase):
    """分词搬到 ``ai_gateway/kb`` 和资料库共用以后，获客挑方法、挑页面的结果不能变。"""

    QUESTIONS = ("客户说太贵了，要便宜 10%", "How to reply when buyer says price is too high?", "折叠椅 MOQ 和交期", "XY-118 适合推给谁", "样品寄不寄", "德国展会前怎么约客户", "", "a b 1 2")

    @staticmethod
    def before(text):
        """搬之前的写法，原样留在这里对照。"""
        tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{2,}", str(text).lower()))
        for run in re.findall(r"[一-鿿]+", str(text)):
            tokens.update(run[i:i + 2] for i in range(len(run) - 1))
        return tokens

    def test_same_words_methods_and_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_vault(Path(tmp))
            with override_settings(OUTREACH_KB_PROVIDER="obsidian", OUTREACH_KB_DIR=tmp, OUTREACH_KB_INCLUDE_DRAFTS=True):
                def picked():
                    return [([row["id"] for task in library.ROUTES for row in library.select(task, question)], service.knowledge(question)) for question in self.QUESTIONS]

                now = picked()
                with patch.object(library, "terms", self.before):
                    self.assertEqual(now, picked())
        for question in self.QUESTIONS:
            self.assertEqual(library.terms(question), self.before(question))

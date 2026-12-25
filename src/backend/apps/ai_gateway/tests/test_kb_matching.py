from datetime import datetime, timezone

from django.test import SimpleTestCase

from apps.ai_gateway.kb.base import KBItem
from apps.ai_gateway.kb.fake import FakeKnowledgeBaseClient
from apps.ai_gateway.kb.matching import terms


def item(title, content, category="产品"):
    return KBItem(title, category, title, content, datetime(2026, 12, 1, tzinfo=timezone.utc))


PAGES = [item("起订量和交期", "每款 MOQ 是 300 件，混装另谈。大货 45 天左右。"), item("样品怎么收费", "样品费在下大货时退回，运费客户付。"), item("XY-121 示例椅", "示例椅，带遮阳篷。"),
         item("XY-12 示例凳", "示例凳，小号。"), item("验厂和检测", "通过了示例验厂，检测报告找质量部拿。"), item("请假流程", "先在系统里填单，主管批了才算。", "流程与制度")]


class ChineseSearchTests(SimpleTestCase):
    def found(self, *words):
        return [page.title for page in FakeKnowledgeBaseClient(PAGES).search(" ".join(words), ["产品", "流程与制度"])]

    def test_whole_sentences_find_the_right_page(self):
        for asked, title in (("样品费怎么收", "样品怎么收费"), ("我们有没有验厂", "验厂和检测"), ("起订量", "起订量和交期"), ("请假要怎么办", "请假流程")):
            with self.subTest(asked):
                self.assertEqual(self.found(asked)[:1], [title])

    def test_several_ways_to_say_it(self):
        self.assertEqual(self.found("最少订多少", "MOQ")[0], "起订量和交期")

    def test_models_are_whole_words(self):
        self.assertEqual(self.found("XY-12"), ["XY-12 示例凳"])
        self.assertEqual(self.found("XY-121"), ["XY-121 示例椅"])

    def test_nothing_is_better_than_something_unrelated(self):
        self.assertEqual(self.found("叉车年检"), [])
        self.assertEqual(self.found(""), [])

    def test_the_words_used_by_outreach_are_unchanged(self):
        self.assertEqual(terms("折叠椅 MOQ 300，XY-121 ab"), {"折叠", "叠椅", "moq", "xy-121"})

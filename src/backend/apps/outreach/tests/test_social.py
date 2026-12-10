"""公司社媒主页：官网链接里找、和 AI 找到的合并。"""
from django.test import SimpleTestCase

from apps.outreach import social

LINKS = [
    ("https://www.facebook.com/sharer.php?u=https://x.com", "Share"),
    ("https://www.linkedin.com/in/someone", "Our CEO"),
    ("//de.linkedin.com/company/reimo-gmbh/", "LinkedIn"),
    ("https://facebook.com/ReimoReisemobil/", "Facebook"),
    ("https://www.instagram.com/p/abc123/", "post"),
    ("https://instagram.com/reimo_official", "Instagram"),
    ("https://www.facebook.com/ReimoOther", "Facebook 2"),
    ("mailto:info@reimo.com", "mail"),
]


class SocialTests(SimpleTestCase):
    def test_from_links(self):
        self.assertEqual(social.from_links("https://www.reimo.com/", LINKS), {
            "linkedin": "https://www.linkedin.com/company/reimo-gmbh",
            "facebook": "https://www.facebook.com/ReimoReisemobil",
            "instagram": "https://www.instagram.com/reimo_official",
        })
        self.assertEqual(social.normalize("facebook", "https://m.facebook.com/profile.php?id=100012345678"),
                         "https://www.facebook.com/profile.php?id=100012345678")
        self.assertEqual(social.normalize("facebook", "https://facebook.com/profile.php"), "")
        self.assertEqual(social.normalize("linkedin", "linkedin.com/in/anna"), "")

    def test_merge_priority(self):
        current = {"facebook": {"url": "https://www.facebook.com/manual", "source": "手动"},
                   "linkedin": {"url": "https://www.linkedin.com/company/old", "source": "AI 搜索"}}
        merged = social.merge(current, {"facebook": "https://www.facebook.com/site", "linkedin": "https://www.linkedin.com/company/site"},
                              social.SOURCE_SITE)
        self.assertEqual(merged["facebook"]["url"], "https://www.facebook.com/manual")  # 人工的不动
        self.assertEqual(merged["linkedin"], {"url": "https://www.linkedin.com/company/site", "source": "官网"})
        again = social.merge(merged, {"linkedin": "https://www.linkedin.com/company/ai"}, social.SOURCE_AI)
        self.assertEqual(again["linkedin"]["source"], "官网")  # AI 的不替换官网的

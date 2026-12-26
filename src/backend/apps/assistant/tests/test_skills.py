"""业务沟通：场景变成技能，自己选、用到才载入；草稿先过程序检查，只放出来，不发送。"""
import json

from django.contrib.auth.models import Permission
from django.test import SimpleTestCase

from apps.ai_gateway.llm.chat import FakeChatClient
from apps.assistant import skills
from apps.assistant.actor import actor_for
from apps.assistant.draft_check import Checked, check
from apps.assistant.memory import Said
from apps.assistant.menu_pages import LIST_PAGES
from apps.assistant.models import default_disabled_tools
from apps.assistant.redactor import Redactor
from apps.assistant.runner import AgentRunner
from apps.assistant.tools import TOOLS, available_tools, execute_tool
from apps.mailer.models import OutboundMessage
from apps.outreach.assistant.scenarios import CARDS, SCENARIOS

from .test_library import LibraryCase
from .test_runner import say, use

GOOD = "Hi Anna,\n\nThanks for your message about the folding chairs. We can sample the grey version first. Which market is it for?"


class DraftCheckTests(SimpleTestCase):
    def test_what_must_not_be_there_in_any_language(self):
        for text, word in (("The chair is USD 12.50.", "金额"), ("Der Preis: 9,90 pro Stück", "金额"), ("El precio es 12 euros", "金额"), ("单价：12.5", "金额"),
                           ("Mail me at a@b.example", "邮箱"), ("Rufen Sie an: Tel: 040 1234567", "邮箱"), ("see https://x.example", "邮箱"),
                           ("Dear 客户#1,", "代号"), ("write to [邮箱]", "代号"), ("Hi {{name}}", "代号"),
                           ("We heard about your insolvency.", "经营风险"), ("wegen Ihrer Insolvenz", "经营风险"), ("sus deudas", "经营风险"), ("听说贵司股东变更", "经营风险"),
                           ("We can offer 11.80 per piece for 1000 pcs.", "金额"), ("我们可以做到 68 一把", "金额"), ("We offer 5% discount for the first order.", "折扣"), ("首单可以给您让 5 个点", "折扣"), ("首单让五个点", "折扣"),
                           ("Wir geben 3 % Rabatt", "折扣"), ("Dear [Name],", "代号"), ("from [Your Name]", "代号"), ("【客户名】您好", "代号"), ("【您的姓名】", "代号"), ("[日期] 发货", "代号"), ("Reach me on 0171 2345678", "邮箱"),
                           ("we know about your payment difficulties", "经营风险"), ("your credit score", "经营风险"), ("With only 8 employees and 2 million turnover", "经营风险"), ("贵司 20 名员工", "经营风险"), ("你们营业额约 300 万", "经营风险"), ("We know you have 12 stores and about 40 employees.", "经营风险"), ("了解到贵司有 40 名员工", "经营风险"), ("With only 8 employees you may prefer smaller lots", "经营风险"), ("Wir wissen, dass Sie 40 Mitarbeiter haben.", "经营风险"), ("your cash flow", "经营风险"),
                           ("We guarantee the quality.", "保证"), ("Wir garantieren das", "保证"), ("我们保证没问题", "保证")):
            with self.subTest(text):
                self.assertTrue(any(word in why for why in check(text).must_fix), check(text))

    def test_what_he_should_look_at(self):
        for text, word in (("ready in 45 days", "天数"), ("in 6 Wochen", "天数"), ("en 30 días", "天数"), ("大货 45 天", "天数"), ("30% deposit", "百分比"), ("BSCI certified", "认证"), ("REACH report", "认证"), ("about 68 for the grey one", "没有单位的数字（68）"), ("We can do 68 for the folding chairs", "没有单位的数字（68）"), ("We are a factory with 300 employees", "人数或营业额"), ("我们工厂有 300 名员工", "人数或营业额"), ("our XY-118", "型号")):
            with self.subTest(text):
                checked = check(text)
                self.assertEqual(checked.must_fix, ())
                self.assertTrue(any(word in why for why in checked.look_at), checked)
        for text in (GOOD, "Reach me any time, the coating is within reach.", "1. Grey version\n2. Black version", "We have 3 colours and 300 pcs in 2026.", "size 190x68x49 cm, 600D fabric", "See you on 12 May", "For the 500 grey folding chairs you need", "800 black camping chairs"):
            with self.subTest(text):
                self.assertEqual(check(text), Checked())
        # 正常的话不能退回去：标红会误导业务员
        for text in ("The balance is now 40 days overdue.", "Late payments can happen, could you check with your bank?", "We need the 30% deposit to kick off production.", "Once the 30% deposit arrives we will send off the samples.",
                     "30% 定金到账后，让我们尽快安排生产。", "【新品】2026 款折叠椅目录，请查收", "We are a factory with 300 employees.", "我们工厂有 300 名员工。", "We are a factory with 300 employees and would be glad to support your stores.",
                     "我们工厂有 300 名员工，希望能为您供货。", "Wir sind ein Hersteller mit 300 Mitarbeitern und beliefern gern Ihre Filialen.", "Unsere Stühle sind robust, sie werden von 120 Mitarbeitern gefertigt.",
                     "Wir sind ein Werk in China. Unsere Näherinnen sind erfahren, sie arbeiten mit 120 Mitarbeitern in drei Hallen.", "To support your stores, we run a factory with 300 employees."):
            with self.subTest(text):
                self.assertEqual(check(text).must_fix, ())
        for text in ("5% off for the first order", "给您让价 3%", "让利 2 个点"):
            with self.subTest(text):
                self.assertTrue(check(text).must_fix)


class SkillCase(LibraryCase):
    def setUp(self):
        super().setUp()
        self.follower.user.user_permissions.add(Permission.objects.get(content_type__app_label="outreach", codename="add_assistantthread"))

    def use(self, name, who="follower", **args):
        return self.call(name, who, **args)


class LoadingTests(SkillCase):
    def test_every_scenario_is_a_skill_except_the_one_with_a_form(self):
        self.assertEqual(set(skills.SKILLS), {scenario.id for scenario in SCENARIOS} - {"reactivate"})
        self.assertEqual(len(skills.SKILLS), 21)
        rules = skills.rules()
        self.assertTrue(all(card.label in rules for card in CARDS if card.id != "reactivate"))
        self.assertIn("获客业务助手", rules)  # 激活沉睡客户带他去原页面

    def test_each_one_loads_within_the_limit_and_without_prices(self):
        for name in skills.SKILLS:
            with self.subTest(name):
                data = self.use("use_skill", skill=name, about="德国客户说太贵了，要便宜 10%，买折叠椅")["data"]
                self.assertGreater(len(data["how_to"]), 300)
                self.assertLessEqual(len(data["how_to"]) + len(data["writing"]), skills.MOST)
                self.assertNotRegex(data["how_to"] + data["facts"], r"[$€£]\s?\d|\d\s?美元")
                self.assertIn("不能照抄", data["note"])

    def test_facts_come_from_the_library(self):
        data = self.use("use_skill", skill="inquiry", about="问起订量 MOQ 和交期")["data"]
        self.assertIn("起订量和交期", data["facts_from"])
        self.assertIn("300 件", data["facts"])
        self.assertNotIn("12.50", data["facts"])

    def test_more_methods_can_be_read(self):
        for name in skills.SKILLS:
            data = self.use("use_skill", skill=name, about="客户说太贵了")["data"]
            for row in data["more_methods"]:
                self.assertTrue(self.use("read_method", id=row.split(" ")[0])["data"]["text"])
        self.assertIn("没有编号", self.use("read_method", id="ABCD-99")["error"])

    def test_only_who_may_use_the_old_assistant(self):
        names = {"use_skill", "read_method", "show_draft"}
        self.assertLessEqual(names, set(available_tools(actor_for(self.people["follower"]))))
        self.assertFalse(names & set(available_tools(actor_for(self.people["planner"]))))
        self.assertLessEqual(names, set(default_disabled_tools()))
        for who, shown in (("follower", True), ("planner", False)):
            fake = FakeChatClient([say("好")])
            AgentRunner(fake, self.people[who], redactor=Redactor()).ask("你好")
            self.assertEqual("客户嫌贵、要让步" in fake.calls[0].system, shown)


class DraftTests(SkillCase):
    def draft(self, text=GOOD, **args):
        return self.use("show_draft", kind="EMAIL", language="英文", text=text, **args)

    def test_a_draft_goes_on_a_card_and_nowhere_else(self):
        before = OutboundMessage.objects.count()
        turn = self.answer(self.ask("客户问折叠椅，帮我回一封", employee=self.follower), use("show_draft", kind="EMAIL", language="英文", subject="Folding chairs", text=GOOD, meaning="谢谢来信……"), say("草稿放在下面了。"))
        card, = turn.actions
        self.assertEqual((card["title"], card["path"], card["draft"]["text"], card["draft"]["kind"], card["draft"]["must_fix"]), ("草稿", "", GOOD, "邮件", []))
        self.assertEqual(OutboundMessage.objects.count(), before)
        self.assertNotIn("send", " ".join(TOOLS))

    def test_a_bad_draft_is_sent_back_and_marked_if_it_cannot_be_fixed(self):
        bad = GOOD + " The price is USD 12.50."
        result = self.draft(bad)
        self.assertIn("先改：写了具体金额", result["error"])
        turn = self.answer(self.ask("帮我回一封", employee=self.follower), use("show_draft", kind="EMAIL", language="英文", text=bad), use("show_draft", kind="EMAIL", language="英文", text=GOOD), say("放在下面了。"))
        self.assertEqual([action["draft"]["text"] for action in turn.actions], [GOOD])  # 退回去的那版不显示
        self.assertIn("先改", self.draft(bad, final=True)["error"])  # 第一次就填 final 没有用，由程序数
        put = use("show_draft", kind="EMAIL", language="英文", text=bad, final=True)
        turn = self.answer(self.ask("帮我回一封", employee=self.follower), put, put, put, say("放在下面了，价格要你自己改。"))
        card, = turn.actions
        self.assertIn("写了具体金额", card["draft"]["must_fix"][0])

    def test_a_letter_written_without_the_template_says_so(self):
        """他明说要单独写的才走这里；草稿卡上写明不是审定的模板。"""
        alone, letter = ("use_skill", {"skill": "outreach"}), json.dumps({"kind": "EMAIL", "language": "英文", "text": GOOD})
        for looked in ("lead_detail", "lead_mails"):
            found = execute_tool(self.follower.pk, "show_draft", letter, earlier=[alone, (looked, {"company": "Nordic Patio AB"})])
            self.assertIn("不是审定的模板", found.action["draft"]["look_at"][0])

    def test_what_counts_as_asking_for_a_cold_letter(self):
        for asked in ("开发信没人回复，帮我写一封新的群发", "开发信发了没有人回，再写一封群发的", "开发信一直无人回复，重新写一版群发", "开发信一直没回，换一封", "发了三封开发信不见回信，再写一封", "写一封客户愿意回复的开发信",
                      "开发信回复率太低，写版新的", "怎么让客户回复开发信，写一封看看", "客户不回我们的开发信，再写一封", "写封开发信"):
            with self.subTest(asked):
                self.assertTrue(skills._asks_for_a_cold_letter(asked))
        for asked in ("他回了我们的开发信，帮我回他", "Anna 来信说看到了开发信，帮我回复", "客户回复开发信说太贵，写一封给他", "收到开发信的回信了，帮我写一封", "开发信有人问价了，这封怎么回", "帮我催尾款"):
            with self.subTest(asked):
                self.assertFalse(skills._asks_for_a_cold_letter(asked))

    def test_no_letter_to_nobody_in_particular(self):
        """通用的开发信底稿只能走审定的模板：没有先看过某一家，程序不放草稿。"""
        turn = self.answer(self.ask("要出一版新的开发信底稿", employee=self.follower), use("use_skill", skill="outreach", about="通用首封"), use("show_draft", kind="EMAIL", language="英文", text=GOOD), say("带你去模板页。"))
        self.assertEqual(turn.actions, [])
        self.assertIn("开发信模板", str(turn.steps.get(tool="show_draft").result))
        letter = json.dumps({"kind": "EMAIL", "language": "英文", "text": GOOD})
        self.assertIn("draft", execute_tool(self.follower.pk, "show_draft", letter, earlier=[("use_skill", {"skill": "linkedin"})]).action)  # 别的做法不受影响
        for asked, allowed in (("帮我写封开发信", False), ("写一封通用的 cold email", False), ("开发邮件写一版短的", False), ("开发信没人回复，帮我写一封新的群发", False), ("他回了我们的开发信，说嫌贵，帮我回他", True), ("催一下尾款", True), ("领英第一句说什么", True), ("展会见过的，跟一封", True)):
            for skill in (None, "followup", "prepare"):  # 不管载入哪种做法，没载入也一样
                with self.subTest(asked=asked, skill=skill):
                    said, earlier = Said(str, (asked,)), [("use_skill", {"skill": skill})] if skill else []
                    self.assertEqual(execute_tool(self.follower.pk, "show_draft", letter, said=said, earlier=earlier).action is not None, allowed)
                    looked = execute_tool(self.follower.pk, "show_draft", letter, said=said, earlier=[*earlier, ("lead_mails", {"company": "Nordic Patio AB"})])
                    self.assertIsNotNone(looked.action)
        for page in ("开发信模板", "获客客户列表", "开发信发送记录"):
            self.assertIn(f"带他去“{page}”", skills.rules())
            self.assertIn(page, LIST_PAGES)

    def test_customer_names_come_back_in_the_draft(self):
        """模型只认得代号，草稿里要换回真名。"""
        turn = self.answer(self.ask("给北岸花园写一条 WhatsApp", employee=self.follower), use("show_draft", kind="WHATSAPP", language="中文", text="客户#1 您好，椅子样品准备好了，寄哪个地址？"), say("放在下面了。"))
        self.assertIn("北岸花园 您好", turn.actions[0]["draft"]["text"])

    def test_the_result_says_nothing_was_sent(self):
        data = self.draft(GOOD + " Ready in 45 days.")["data"]
        self.assertIn("不要说已经发了", data["how"])
        self.assertIn("天数", json.dumps(data["look_at"], ensure_ascii=False))

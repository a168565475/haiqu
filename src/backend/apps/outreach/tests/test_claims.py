"""回信草稿、超级开发信：我方的说法有没有套错产品、套错部位（M11-T7）。产品卡和事实都是测试用的小知识库，模型是假的。"""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.ai_gateway.llm.base import LLMError
from apps.ai_gateway.llm.fake import FakeLLMClient
from apps.mailer.models import InboundCategory, InboundMessage
from apps.outreach import claims, product_cards, reply_drafts, super_letters
from apps.outreach.models import InboundLink, LeadCompany, PainList

from .test_super_letters import DEV, World, letters, super_llm

FACTS = {"moq": "500", "moq_large": "200–300", "days": "45"}
CHAIR = SimpleNamespace(name_zh="夹棉扶手露营椅", name_en="Padded Folding Camping Armchair", features=(
    "框架：钢管 Ø16×0.8 mm", "座面：Double-layer 600D polyester, PE coated, padded sponge", "收纳袋：210D carry bag", "细节：带扶手冰包和侧袋", "细节：扶手杯托", "细节：支架铰接件"))
MATERIAL = "MOQ：每款 500 个；桌子、套装等大件 200–300 个\n" + "\n".join(CHAIR.features)


def row(quote, verdict="OK", source="", problem="", about="椅子"):
    return {"where": "reply", "quote": quote, "about_zh": about, "source": source, "source_about_zh": "", "verdict": verdict, "problem_zh": problem}


def checked(*rows):
    return {claims.TASK: {"statements": list(rows)}}


class ProgramTests(SimpleTestCase):
    """程序自己就能算准的，模型说没问题也要拦；有出处的不能拦。"""

    def found(self, text, *rows, cards=(CHAIR,), theirs=""):
        with patch("apps.outreach.claims.posters.our_facts", return_value=FACTS):
            return claims.check({"reply": text}, MATERIAL, FakeLLMClient(checked(*rows)), cards=cards, theirs=theirs)

    def test_the_smaller_minimum_belongs_to_tables(self):
        for text in ("Der MOQ liegt bei 500 Stück pro Modell, bei großen Artikeln wie Feldbetten bei 200 bis 300 Stück.", "MOQ for our camping cots is 200–300 pcs.",
                     "Pour les lits de camp, à partir de 200 à 300 pièces."):
            with self.subTest(text):
                problem, = self.found(text)
                self.assertEqual((problem["severity"], problem["quote"]), ("error", text))
                self.assertIn("只适用桌子、桌椅套装", problem["problem_zh"])
        for text in ("MOQ is 500 pcs per item (200–300 pcs for large items such as tables and table-and-chair sets).", "Für Klapptische ab 200–300 Stück.", "The bed measures 200 x 300 cm.",
                     "The cot carries 200 kg. We ship 300 chairs."):
            with self.subTest(text):
                self.assertEqual(self.found(text), [])
        self.assertEqual(self.found("For large items the MOQ is 200-300 pcs.", cards=())[0]["severity"], "warn")  # 回信不知道推的是哪款，让人看一眼

    def test_a_combination_says_which_product_the_smaller_minimum_is_for(self):
        """小重跑：先说桌子、再说搭配的椅子，接着“200–300 件起”，读的人会以为椅子也是。"""
        table = SimpleNamespace(name_zh="铝板折叠桌", name_en="Aluminium Slat Folding Table", features=())
        text = "Our folding table pairs with a padded chair. Minimum order is from 200–300 pcs per item."
        problem, = self.found(text, cards=(table, CHAIR))
        self.assertEqual((problem["severity"], problem["quote"]), ("error", "Minimum order is from 200–300 pcs per item."))
        self.assertIn("没写明是哪样产品", problem["problem_zh"])
        self.assertEqual(self.found(text)[0]["severity"], "error")  # 只推椅子的更不行
        self.assertEqual(self.found("The table starts at 200–300 pcs, the chair at 500 pcs.", cards=(table, CHAIR)), [])
        self.assertEqual(self.found("Minimum order is from 200–300 pcs per item.", cards=(table,)), [])  # 只推桌子，说的就是它
        self.assertEqual(self.found("Our camping cots start at 200–300 pcs.", cards=(table,))[0]["severity"], "error")
        self.assertEqual(self.found("You run 200–300 shops.", cards=(table, CHAIR))[0]["severity"], "warn")  # 不是起订量，不逼它改

    def test_a_material_stays_on_its_part(self):
        for text in ("Double-layer 600D polyester, PE coated, with sponge padding on the armrest.", "sponge on armrest", "It has padded armrests.", "An aluminium frame.",
                     "Armrests with sponge padding.", "The legs are aluminium."):
            with self.subTest(text):
                self.assertEqual([item["severity"] for item in self.found(text)], ["error"])
        for text in ("A padded seat in double-layer 600D polyester on a steel frame.", "A steel frame and hinged joints at the frame.", "The armrest has a cup holder.",
                     "Our padded folding camping armchair.", "A steel frame with a padded seat.", "A steel frame with double-layer 600D polyester.", "600D polyester seat on the steel frame.",
                     "Steel tube frame, 600D polyester seat with sponge padding, and armrests with a cup holder.", "The seat has 600D polyester and sits on steel legs."):
            with self.subTest(text):
                self.assertEqual(self.found(text), [])

    def test_what_the_name_or_a_sister_product_says_is_fine(self):
        cot = SimpleNamespace(name_zh="折叠行军床", name_en="Aluminium Camping Cot with Steel Legs", features=("框架：铝管 25×35 mm",))
        self.assertEqual(self.found("An aluminium frame with steel legs.", cards=(cot,)), [])
        other = SimpleNamespace(name_zh="铝板折叠桌", name_en="Aluminium Folding Table", features=("框架：铝管", "桌面：Aluminium"))
        self.assertEqual(self.found("A steel frame, and a table with an aluminium tabletop.", cards=(CHAIR, other)), [])  # 组合卖法两个产品都算
        table = SimpleNamespace(name_zh="铝板折叠桌", name_en="Aluminium Slat Folding Table", features=("框架：铝管", "桌面：Aluminium slats, 53 × 9 mm"))
        self.assertEqual(self.found("It has a tabletop of aluminium slats.", cards=(table,)), [])
        self.assertEqual(self.found("Some buyers say the foam in the armrest came out.", theirs="Reviews: the foam in the armrest came out."), [])  # 说的是对方的产品


class ModelTests(SimpleTestCase):
    def found(self, *rows, **more):
        with patch("apps.outreach.claims.posters.our_facts", return_value=FACTS):
            return claims.check({"reply": more.get("text", "x")}, MATERIAL, FakeLLMClient(checked(*rows)))

    def test_its_sources_are_looked_up(self):
        self.assertEqual(self.found(row("hinged joints at the frame", source="细节：支架铰接件"), row("210D bag", source="收纳袋： 210D Carry Bag")), [])  # 标点、大小写差一点不算
        made_up, = self.found(row("no rust for 5 years", source="五年不生锈"))
        self.assertEqual((made_up["severity"], made_up["quote"]), ("warn", "no rust for 5 years"))

    def test_two_lines_copied_as_one_are_still_a_source(self):
        self.assertEqual(self.found(row("steel frame, hinged", source="细节：支架铰接件\n框架：钢管 Ø16×0.8 mm"), row("bag and frame", source="收纳袋：210D carry bag；框架：钢管")), [])
        self.assertEqual(len(self.found(row("steel, no rust", source="框架：钢管\n五年不生锈"))), 1)  # 有一行是编的就不算

    def test_terms_we_settled_are_known(self):
        """第三遍试做：每款 500 件有出处，AI 却说没有，信里的起订量就被删了。"""
        def said(quote, about, problem="资料里没有"):
            return [item["severity"] for item in self.found(row(quote, "NONE", problem=problem, about=about))]

        for quote, about in (("The minimum is 500 pcs per item.", "我司每款产品的起订量"), ("For tables the minimum starts at 200 pcs.", "桌子的起订量"), ("Die Lieferzeit beträgt 45 Tage.", "大货交期"),
                             ("500 pcs per model, about 45 days", "起订量和交期"), ("200–300 pcs for tables and table-and-chair sets", "桌子、套装的起订量")):
            with self.subTest(quote):
                self.assertEqual(said(quote, about), [])
        for quote, about in (("The minimum is 300 pcs per item.", "起订量"), ("The minimum for tables is 500 pcs.", "桌子的起订量"), ("Delivery in 20 days.", "交期"), ("A low minimum.", "起订量"),
                             ("MOQ 500, stock in Hamburg", "起订量和汉堡仓库"), ("500 stores buy from us.", "客户数量"),
                             ("Large items such as tables and camping cots start at 200–300 pcs.", "大件的起订量"), ("Tische und Feldbetten ab 200 Stück", "桌子和行军床的起订量")):
            with self.subTest(quote):
                self.assertEqual(said(quote, about), ["error"])

    def test_internal_labels_stay_inside(self):
        """第三遍试做：核对的 AI 建议改成 Hero Product，重写时照抄了。"""
        found = self.found(row("our Hero Product", source="细节：支架铰接件"), text="XY-118 is our Hero Product for this range.")
        self.assertEqual([(item["severity"], item["quote"]) for item in found], [("error", "Hero Product")])

    def test_the_minimum_is_put_first(self):
        llm = FakeLLMClient(checked())
        with patch("apps.outreach.claims.posters.our_facts", return_value=FACTS):
            claims.check({"reply": "x"}, MATERIAL, llm)
        self.assertTrue(llm.calls[0].user.startswith("MATERIAL\nOUR MINIMUM ORDER\n500 pcs per item; tables and table-and-chair sets 200–300 pcs per item\n"))

    def test_moved_and_unknown_are_told_in_chinese(self):
        moved, none = self.found(row("Lager in Hamburg", "NONE", problem="说我们在汉堡有仓库，资料里没有，请删掉。"), row("Garantie", "MOVED"))
        self.assertEqual((moved["severity"], moved["problem_zh"]), ("error", "说我们在汉堡有仓库，资料里没有，请删掉。"))
        self.assertIn("请删掉或核实", none["problem_zh"])

    def test_the_same_sentence_is_reported_once(self):
        text = "MOQ for our camping cots is 200–300 pcs."
        self.assertEqual(len(self.found(row("camping cots is 200–300 pcs", "MOVED", problem="套错了"), text=text)), 1)

    def test_a_failed_check_says_so(self):
        def broken(request):
            raise LLMError("TRUNCATED", "太长了")

        with patch("apps.outreach.claims.posters.our_facts", return_value=FACTS):
            text = "MOQ for our camping cots is 200–300 pcs."
            found = claims.check({"reply": text}, MATERIAL, FakeLLMClient({claims.TASK: broken}))
        self.assertEqual([item["severity"] for item in found], ["error", "warn"])  # 程序查出来的还在
        self.assertIn("请自己把数字和产品说法对一遍", found[1]["problem_zh"])


@override_settings(**DEV)
class PagesTests(World, TestCase):
    def setUp(self):
        self.make_super()

    def reply(self, *bodies, checks=()):
        inbound = InboundMessage.objects.create(mailbox=self.mailbox, message_id=f"<{uuid4().hex}@x>", from_address=self.contact.email, subject="Re: cots",
                                                text_body="Your cots have a warranty of 9 years, right?", received_at=timezone.now(), category=InboundCategory.REPLY)
        link = InboundLink.objects.create(inbound=inbound, contact=self.contact, company=self.company)
        written, answers = iter(bodies), iter(checks)
        self.llm = FakeLLMClient({"outreach.reply_draft": lambda request: {"subject": "Re: cots", "body": next(written), "check_zh": ["补目录链接"]},
                                  claims.TASK: lambda request: {"statements": next(answers, [])}})
        return reply_drafts.draft(link, llm=self.llm)

    def test_a_wrong_reply_is_rewritten_once(self):
        link = self.reply("MOQ for cots is 200–300 pcs.", "MOQ for cots is 500 pcs.")
        self.assertEqual((link.reply_body, link.reply_check_zh), ("MOQ for cots is 500 pcs.", ["补目录链接"]))
        again = self.llm.calls[2].user
        self.assertIn("YOUR LAST VERSION\nMOQ for cots is 200–300 pcs.", again)
        self.assertIn("只适用桌子、桌椅套装", again)

    def test_what_is_still_wrong_is_marked_for_the_salesperson(self):
        bad = [row("9 Jahre Garantie", "NONE", problem="说质保 9 年，资料里没有，请删掉。")]
        link = self.reply("9 Jahre Garantie.", "9 Jahre Garantie.", checks=(bad, [*bad, row("Muster", source="没有这句")]))
        self.assertEqual(link.reply_check_zh, ["要改：“9 Jahre Garantie”，说质保 9 年，资料里没有，请删掉。", "留意：“Muster”，没在资料里找到这句的原话（椅子），发之前核实一下。", "补目录链接"])
        self.assertEqual([call.task for call in self.llm.calls], ["outreach.reply_draft", claims.TASK] * 2)  # 只重写一遍

    def test_what_the_customer_wrote_is_not_our_source(self):
        self.reply("Hello.")
        self.assertNotIn("warranty of 9 years", self.llm.calls[1].user)
        self.assertIn("warranty of 9 years", self.llm.calls[0].user)

    QA = "# 问答\n\n### 有质保吗？\n\n测试口径：不提供。\n\n### 样品\n\n收费，一般 71–83 美元，下大货时退；对外不写金额。\n\n### 业务员反馈（某天）\n\n- 某某的个人经验\n\n### 承重\n\n按要求配置。\n"

    def test_common_answers_come_along_without_amounts(self):
        """常见问答那页（M11-T8）：口径给它，页里“对外不写”的金额和个人经验不给它。"""
        with override_settings(OUTREACH_KB_DIR=str(root := self.use_kb())):
            self.add_page(root, reply_drafts.QA_PAGE, self.QA)
            self.reply("Hello.")
        writing, checking = self.llm.calls[0].user, self.llm.calls[1].user
        for given in (writing, checking):  # 核对时也有，照口径说的不会被当成没出处
            self.assertIn("OUR STANDARD ANSWERS", given)
            self.assertIn("测试口径：不提供。", given)
            self.assertIn("一般 （金额由业务员报），下大货时退", given)
            self.assertIn("按要求配置", given)
            for hidden in ("71", "83", "个人经验"):
                self.assertNotIn(hidden, given)

    def test_a_draft_page_is_not_used(self):
        with override_settings(OUTREACH_KB_DIR=str(root := self.use_kb())):
            self.add_page(root, reply_drafts.QA_PAGE, self.QA, status="草稿")
            self.reply("Hello.")
        self.assertNotIn("测试口径", self.llm.calls[0].user)
        self.assertNotIn("standard answers", (self.llm.calls[0].system + self.llm.calls[0].user).lower())  # 没有就不能说有，免得逼它编

    def test_no_amount_goes_out_unmarked(self):
        for text in ("Samples cost $60.", "Die Muster kosten 60–80 EUR.", "US$ 12.50 per chair", "Your target of 20 euros works.", "样品 60 美元", "Muster: 60,- €", "EUR60", "1.200,50 EUR"):
            with self.subTest(text):
                self.assertEqual(len(reply_drafts._amounts(text)), 1)
        for text in ("30% deposit, 70% against copy of B/L.", "500 pcs, 45 days, 600D, XY-118, EN 581, 2027.", "[price to be confirmed]", "Euro pallets, 120 kg", "33 Euro pallets per container", "It holds 300 pounds.", "Hauteur 45 cm, largeur 70 cm"):
            with self.subTest(text):
                self.assertEqual(reply_drafts._amounts(text), [])
        link = self.reply("Samples cost $60.", "Samples are charged: [sample fee].")
        self.assertEqual((link.reply_body, link.reply_check_zh), ("Samples are charged: [sample fee].", ["补目录链接"]))
        link = self.reply("Samples cost $60.", "Samples cost $60.")
        self.assertEqual(link.reply_check_zh[0], "要改：“$60”，写了金额。价格和费用由业务员报，请删掉，或者核对好再留。")

    def generate(self, llm):
        PainList.objects.create(company=self.company, status="DONE", items=super_letters.find_pains(self.company, super_llm()))
        self.company = LeadCompany.objects.get(pk=self.company.pk)
        options = super_letters.clean_options({"pain": 0, "product": "XY-118D"}, self.company)
        return super_letters.generate(contact=self.contact, options=options, actor_employee=self.employee, llm=llm)

    def test_super_letter_and_poster(self):
        wrong = letters()
        wrong["poster"] = {**wrong["poster"], "sub": "Folding armchair with sponge on armrest"}
        answers = iter([wrong, letters()])
        llm = super_llm(**{"outreach.super_letter": lambda request: next(answers)})
        sequence = self.generate(llm)
        self.assertEqual((sequence.poster.texts["sub"], sequence.generation["issues"]), (letters()["poster"]["sub"], []))
        writes = [call.user for call in llm.calls if call.task == "outreach.super_letter"]
        self.assertEqual(len(writes), 2)
        self.assertIn('poster "sponge on armrest": 产品卡上没有写扶手用海绵、夹棉', writes[1])
        self.assertIn("The Chinese name does not say where a material is", writes[0])  # 品名“夹棉扶手”能读成两种意思
        material = next(call.user for call in llm.calls if call.task == claims.TASK).split("TEXTS TO CHECK")[0]
        self.assertIn("细节：扶手网兜杯托", material)  # 照片说明是出处
        self.assertNotIn("seat fabric tore", material)  # 对方的差评不是

    def test_a_table_top_is_called_a_table_top(self):
        """规格表把桌面填在“座面”那一栏（第三遍试做的 f08），卡上要改回桌面。"""
        features = product_cards.load()["XY-605A"].features
        self.assertTrue([line for line in features if line.startswith("桌面：")], features)
        self.assertFalse([line for line in features if line.startswith("座面：")], features)
        self.assertTrue([line for line in product_cards.load()["XY-118D"].features if line.startswith("座面：")])
        self.assertEqual([product_cards._part("座面", name) for name in ("中柱庭院伞", "折叠野营车", "双人庭院秋千", "折叠凳")], ["伞面", "车厢面料", "座面和顶篷", "座面"])

    def test_super_letter_that_stays_wrong(self):
        wrong = letters()
        wrong["poster"] = {**wrong["poster"], "sub": "Folding armchair with sponge on armrest"}
        sequence = self.generate(super_llm(**{"outreach.super_letter": wrong}))
        sequence.refresh_from_db()
        first = sequence.generation["ai_check"]["problems"][0]
        self.assertEqual((first["severity"], first["kind"], first["quote"]), ("error", "FACT", "sponge on armrest"))
        self.assertTrue(sequence.generation["needs_attention"])
        self.assertIn("细节：扶手网兜杯托", product_cards.load()["XY-118D"].features)

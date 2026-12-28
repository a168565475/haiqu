"""没说原因的要问他，说了的不再问：只说要办什么、哪天、哪一件，不算原因。"""
from django.test import SimpleTestCase

from apps.assistant.action_tools import CHANGES as TASK
from apps.assistant.memory import Said
from apps.assistant.reasons import his_reasons, only_the_order, says_why
from apps.assistant.spoken import asked, pointed
from apps.assistant.work_tools import CHANGES as WORK

NAMES = ("王示例", "吴示例", "冯示例", "郑示例", "示例明亮喷塑厂", "六角螺丝", "坐垫布", "圆管")
TITLES = ("盘点 A 区圆管", "核对下周要交的单", "买 HT90002 的沙发布")
PAUSE, RESUME, UPDATE, BACK = TASK["PAUSE"], TASK["RESUME"], WORK["UPDATE"], WORK["RETURN"]


def gives_a_reason(intent, words, reason, quote=""):
    """和工具里一样走：词表认得的直接看，认不出的看模型指的那几个字。"""
    said = Said(lambda text: text, (words,), names=NAMES)
    if not asked(said, intent.wants, listed_only=True, unless=intent.unless, **intent.how):
        said, quote = pointed(said, quote or words, intent.wants, intent.unless, intent.verb, dated=intent.dated, blames=intent.blames), quote or words
        assert said is not None, words
    else:
        quote = ""
    return says_why(said, reason, intent, quote) and not (intent is BACK and only_the_order(said, reason, TITLES))


class PointingTests(SimpleTestCase):
    """模型没抄对原因时，指给它看的是哪一句：拿得准的才指。"""

    def test_only_what_is_clearly_a_reason(self):
        for intent, words, expected in (
                (UPDATE, "沙发四天后就得交，冯示例排那张单的活挪到今天做完", ["沙发四天后就得交"]), (UPDATE, "折叠椅都晚三天了，郑示例追喷塑那200支的活改到今天中午前办完", ["折叠椅都晚三天了"]),
                (BACK, "吴示例圆管盘点漏了规格，叫他拿回去补了重交", ["吴示例圆管盘点漏了规格"]), (RESUME, "HT90004不用再等颜色了，客户刚给了准话，把单子转回在产", ["客户刚给了准话"]),
                (BACK, "吴示例盘的A区圆管没分规格，打回去，明天中午前分开重盘", ["吴示例盘的A区圆管没分规格"]), (BACK, "盘点那份退回，让吴示例明天补上照片", []), (RESUME, "HT90004这会儿就复工吧", []), (PAUSE, "有张单要先停掉", []), (PAUSE, "折叠椅那张90001，给我转成暂停", []), (UPDATE, "冯示例排藤编沙发那个，截止时间调到明天下午", []), (PAUSE, "HT90001先停，行不行", [])):
            with self.subTest(words):
                self.assertEqual(his_reasons(Said(lambda text: text, (words,), names=NAMES), intent), expected)


class ReasonTests(SimpleTestCase):
    def check(self, wanted, rows):
        for intent, words, reason, *quote in rows:
            with self.subTest(f"{words} ⇒ {reason}"):
                self.assertEqual(gives_a_reason(intent, words, reason, *quote), wanted)

    def test_only_the_order_is_not_a_reason(self):
        self.check(False, (
            (PAUSE, "把HT90001停一下，金工装配都先别做", "金工装配都先别做"), (UPDATE, "王示例买坐垫布那件提到最急", "提到最急"),
            (UPDATE, "冯示例排藤编沙发那个，截止时间调到明天下午", "截止时间调到明天下午"), (BACK, "冯示例核交期那活打回去，明天十点前重交", "打回去，明天十点前重交"),
            (PAUSE, "暂停90001", "暂停90001"), (PAUSE, "90001 今天先停", "今天先停"), (PAUSE, "藤编沙发那张停了吧", "藤编沙发那张停了吧"), (RESUME, "90004接着做", "接着做"),
            (RESUME, "90001可以做了，恢复吧", "可以做了，恢复吧"), (RESUME, "90001可以接着做了，恢复吧", "可以接着做了"), (UPDATE, "盘点那项改到周五", "盘点那项改到周五"), (UPDATE, "那件延两天", "延两天")))

    def test_a_clock_in_words_is_still_a_time(self):
        for order in ("明天十点前重交", "下周一九点前交上来", "今晚八点半前重报", "叫吴示例两点前重新数一遍", "明天10点前重交", "让他明早再交", "叫他拿回去补了重交"):
            self.check(False, ((BACK, f"盘点那份打回去，{order}", order), (BACK, f"盘点那份打回去，{order}", f"打回去，{order}")))

    def test_hurrying_or_saying_it_again_is_not_a_reason(self):
        self.check(False, (
            (PAUSE, "HT90001停一下，马上", "马上"), (PAUSE, "HT90001停一下，现在就要", "现在就要"), (RESUME, "HT90004恢复，明天一早就开", "明天一早就开"), (UPDATE, "盘点那项改一下，下周三再交", "下周三再交"), (PAUSE, "90001先停，下午再说", "下午再说"),
            (RESUME, "HT90004恢复生产", "HT90004恢复生产"), (PAUSE, "麻烦把HT90001这张单暂停掉", "麻烦把HT90001这张单暂停掉"), (UPDATE, "盘点那项截止改到后天上午", "截止改到后天上午"), (UPDATE, "买沙发布那件改到 30 号交", "买沙发布那件改到 30 号交"), (PAUSE, "HT90001先停，装配那边都别动", "装配那边都别动")))
        self.check(True, ((PAUSE, "HT90001先停，工序改了", "工序改了"), (PAUSE, "HT90001先停，车间停电", "车间停电"), (PAUSE, "HT90001先停，机器坏了", "机器坏了"), (PAUSE, "HT90001先停，缺料", "缺料"), (UPDATE, "盘点那项改到后天，他请假", "他请假"),
                          (PAUSE, "HT90001先停，客户叫别动，颜色没定", "颜色没定"),
                          (RESUME, "HT90004 恢复吧，布到了", "布到了"), (UPDATE, "吴示例那件改到明天再交，今天先盘 B 区", "今天先盘 B 区"), (RESUME, "90004 今天就恢复，后天要交了", "后天要交了"), (UPDATE, "快到期了，这件加急", "快到期了"), (UPDATE, "船期提前了 装柜那个任务提到明天早上八点", "船期提前了 装柜那个任务提到明天早上八点")))

    def test_which_one_it_is_is_not_a_reason(self):
        self.check(False, ((BACK, "冯示例核交期那活打回去，明天十点前重交", "核交期那活打回去"), (BACK, "冯示例核交期那活打回去，明天十点前重交", "核交期那活打回去，明天十点前重交"), (BACK, "圆管那份退回去", "圆管那份退回去")))

    def test_what_he_did_say_is_taken(self):
        self.check(True, (
            (PAUSE, "HT90001停工，缺六角螺丝", "缺六角螺丝"), (PAUSE, "90001 缺螺丝先停", "缺螺丝先停"), (PAUSE, "90001 缺六角螺丝先停", "90001 缺六角螺丝先停"), (PAUSE, "模具坏了90001停一停", "模具坏了90001停一停"),
            (RESUME, "颜色定了90004可以接着做了", "颜色定了90004可以接着做了"), (UPDATE, "沙发就剩四天了，冯示例那活提到今天上午办完", "沙发就剩四天了"),
            (UPDATE, "90002买布这活往前提到明早，得给车间留点做的时间", "得给车间留点做的时间"), (UPDATE, "王示例那项工作改到 5 天后下午五点前，布要晚到", "布要晚到"), (UPDATE, "客户催得急，那件改到明天", "客户催得急"),
            (BACK, "核单那件我不收，漏了 90003-1，叫冯示例周五前重弄", "漏了 90003-1"), (BACK, "盘点那份打回去，B区两点那次没点", "B区两点那次没点"), (BACK, "验厂文件缺消防那份，把吴示例的退回去补", "验厂文件缺消防那份"), (PAUSE, "缺六角螺丝那张先停", "缺六角螺丝那张先停"), (BACK, "盘点那份退回，少点了20圆管，明天十点前重交", "少点了20圆管")))

    def test_when_the_model_pointed_at_the_whole_sentence(self):
        """词表没认出来的，指的是整句：说了原因的那半句要认，要办的那半句不能当原因。"""
        words = "吊篮椅那张HT90004把停工撤了，改色的事谈妥了"
        self.check(True, ((RESUME, words, "改色的事谈妥了"), (RESUME, words, "改色的事谈妥了", "把停工撤了，改色的事谈妥了"), (RESUME, words, "改色的事谈妥了", "把停工撤了"), (PAUSE, "90001挂起来，缺五金", "缺五金"), (RESUME, "喷粉线修好了，麻烦帮我把90002重新跑起来", "喷粉线修好了"),
                          (RESUME, "90003-1这单赶紧续上，别耽误交期", "别耽误交期"), (RESUME, "给我解开HT90003-1，今天就要排上线", "今天就要排上线")))
        self.check(False, ((RESUME, words, "吊篮椅那张HT90004把停工撤了"), (RESUME, words, words), (PAUSE, "90001挂起来，缺五金", "90001挂起来"), (PAUSE, "90001挂起来", "90001挂起来")))

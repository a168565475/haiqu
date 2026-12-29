"""工人平时怎么说：明说要办的认得出来，在问、在商量、说反话的不算。"""
from django.test import SimpleTestCase

from apps.assistant import action_tools, forms, punch_tools, schedule_tools, wage_tools, work_tools
from apps.assistant.memory import Said
from apps.assistant.models import DraftForm
from apps.assistant.spoken import asked, pointed

INTENTS = {
    "暂停": action_tools.CHANGES["PAUSE"],
    "恢复": action_tools.CHANGES["RESUME"],
    "派工作": work_tools.ASSIGN,
    "改安排": work_tools.CHANGES["UPDATE"],
    "催办": work_tools.CHANGES["REMIND"],
    "验收": work_tools.CHANGES["APPROVE"],
    "退回": work_tools.CHANGES["RETURN"],
    "排产": schedule_tools.CREATE,
    "审工价": wage_tools.REVIEW,
    "交工价": wage_tools.SUBMIT,
    "撤工价": wage_tools.WITHDRAW,
    "核打卡": punch_tools.SUBMIT,
}
# 每样：明说要办的，在问的
PHRASES = {
    "暂停": (
        ["HT90001 停了吧", "这单先不做了，等客户", "把那张单子停住", "HT90001 压一压，先别往下做", "这个单先放一放", "客户没付钱，HT90001 不要做了", "把 90001 停下", "这单叫停", "HT90001 先搁着，客户在改图", "暂时不要生产 HT90001", "这几张都停", "停止生产 HT90001", "先歇一歇 HT90001，布没来", "HT90002 客户那边有变动，生产先缓一缓", "把 HT90002 冻结", "这单子先卡住", "90002 停喽", "先把 HT90002 停止投料", "HT90002 等通知再做", "让车间先别碰 HT90002", "把 HT90002 挂起来", "HT90002 暂缓", "停产 HT90002"],
        ["HT90001 停了没", "为什么停了", "要不要停", "这单停多久了", "不要停", "停着的有哪些", "外发停了吗", "HT90002 停了几天", "是谁停的", "停不停", "停的单有几张", "别停"]),
    "恢复": (
        ["HT90004 可以做了", "这单接着干", "把停的那张重新开起来", "HT90004 开工吧，颜色定了", "90004 继续", "解除暂停", "停的那单放开，可以生产了", "HT90004 重新做起来", "可以动工了", "把 HT90004 恢复一下", "HT90004 可以往下走了", "停着的那张放行", "HT90004 重启", "让 HT90004 继续走", "把暂停取消掉", "HT90004 接着来", "客户确认好了，HT90004 照做", "HT90004 可以开始了"],
        ["恢复了没有", "什么时候恢复", "还不能恢复", "能不能继续做", "继续停着", "什么时候能恢复", "先不要恢复"]),
    "派工作": (
        ["喊吴示例去把圆管数一下", "叫个人把货点了", "这事交给王示例办", "给吴示例安排个活，点圆管", "麻烦王示例明天跑一趟喷塑厂", "吴示例明天去点一下圆管", "找吴示例把布的事跟一下", "通知王示例明天把螺丝买回来", "让仓库的人把 A 区理一理", "要王示例去催一下", "你让冯示例核对一下交期", "指派吴示例盘点", "把这个活给吴示例", "叫吴示例明天点圆管", "让老王，不对，让王示例去看看布到没到", "给吴示例布置一下，圆管盘一遍", "王示例负责去催布", "叫冯示例过来对下单子", "把点圆管的活安排给吴示例", "请冯示例帮忙把日期核一下", "吴示例周五前把圆管数清楚", "让吴示例带人去卸货", "这个让王示例跟进", "要冯示例明早把表交上来"],
        ["谁在盘点", "派给谁了", "要不要派个人", "安排了没有", "先不派", "吴示例现在在忙什么", "谁去的", "王示例去了没有"]),
    "改安排": (
        ["吴示例那个活往后拖两天", "盘点改到后天", "王示例忙不过来，给冯示例做", "那件事晚两天也行", "吴示例那项放宽到周五", "时间往前赶一天", "那个活让冯示例接手", "换成冯示例来做", "再给他两天时间", "把截止时间调到下周一", "那件事急，提到明天", "吴示例那项先不急", "吴示例的活顺延一天", "王示例请假了，盘点让别人顶上", "截止改成下周三", "那项宽两天", "时间再放放", "吴示例那个要得急，今天就要", "盘点的时间挪到周一", "把负责人改一下，改成冯示例", "再缓两天", "时间压缩一下，明天要"],
        ["改了没有", "能不能改", "不要改", "什么时候改的", "谁改的"]),
    "催办": (
        ["追一下吴示例", "盯紧点，问问王示例弄到哪了", "叫王示例快点", "让吴示例抓紧", "再跟王示例说一声，今天要", "给没接单的都提个醒", "促一下", "王示例那个活催催", "敦促一下吴示例", "叫王示例动作快一些", "跟王示例说今天必须交", "王示例那里再盯一下", "给他们加把劲", "问一下王示例进展", "王示例那边怎么还没动静，催一声", "别忘了提醒吴示例", "通知他们尽快"],
        ["催过没有", "谁在催", "不用催", "催了几次", "有没有催"]),
    "验收": (
        ["吴示例那个可以了，过", "盘点那项算他做完了", "交上来的都 OK", "这两项行了，通过", "吴示例的活我认了", "那个活结了吧", "盘点做得可以，收了", "合格，关掉吧", "给他过了", "吴示例做的我看了，行", "收下了，没毛病", "点圆管的活验了吧", "这项完事了，关掉", "圆管那项做得对，算过", "两项都算合格", "我同意，验收", "这个活可以结束了"],
        ["验收了没有", "谁验收的", "通过了吗", "没通过", "还没做完", "验收了几个", "还没验收", "不给通过"]),
    "退回": (
        ["这个不行，重新点一遍", "数不对，让他重来", "打回去重做", "盘点的数对不上，叫他再点一次", "不合格，返工", "没弄清楚，退给他", "这活没做到位，明天再交", "数字有误，再核对", "不满意，拿回去改", "少点了一区，补上再交", "这活不算数，重盘", "退给吴示例重搞", "吴示例得再跑一趟，数错了"],
        ["为什么退回", "退回了几个", "谁退的"]),
    "排产": (
        ["HT90006 排一排", "给 HT90006 上计划", "把 90006 安排进车间", "HT90006 下到车间去做", "HT90006 可以投产了", "HT90006 排个生产计划", "把 HT90006 排了", "HT90006 上线", "安排 HT90006 生产", "HT90006 该安排做了", "HT90006 开始排", "把 HT90006 加到排产里", "HT90006 上车间", "HT90006 今天就给它排掉", "给 HT90006 定生产日期"],
        ["排了没有", "什么时候排的", "先不排", "怎么排产", "排产排到哪天了", "谁排的"]),
    "审工价": (
        ["审核HT90001工价", "把 HT90001 的工价批了", "HT90001 的工价同意", "那份工价打回去，焊接高了", "工价审一下", "HT90001 工价我看过了，批吧", "我要审工价", "HT90001 工价给他过了", "HT90001 金工报上来的工钱单子拿出来，我看完签掉"],
        ["HT90001 的工价批了没有", "工价批下来没", "工价审到哪了", "先别批", "谁审的工价", "工价为什么退回", "工价审批要走几级", "工价送审"]),
    "交工价": (
        ["HT90007的工价交上去", "工价做好了，给厂长审", "把HT90007工价提交审批", "HT90007 工价报上去", "工价送审", "HT90007工价可以交了"],
        ["HT90007的工价交了没有", "工价先别交", "工价交上去要几天批", "HT90007工价还没交上去吗", "工价撤回来"]),
    "撤工价": (
        ["HT90001工价撤回来", "把刚交的工价拿回来改改", "HT90001 的工价先收回", "工价撤了吧，写错了"],
        ["工价撤回了没有", "能不能撤回", "先别撤"]),
    "核打卡": (
        ["核一下今天的打卡报工", "打卡报工帮我核了", "昨天的打卡报工交了吧", "把工人今天报的数交上去", "今天报的数没问题，提交", "HT90008 打卡报工整单提交", "我来核打卡报的数", "今天打卡的产量我看过了，算进工资吧", "昨天 HT90008 那张打卡报工还没核，现在补上"],
        ["今天打卡报工核了没有", "打卡报工先别交", "今天谁没打卡", "考勤核一下", "还没核，等工人改完", "工人乙的数不对，先不交", "打卡报工怎么核"]),
}
FORMS = {
    DraftForm.PURCHASE: ["我要采购", "给 HT90002 买料", "HT90002 的料订一下", "HT90002 的螺丝补一下货", "去进点螺丝", "叫料"],
    DraftForm.ISSUE: ["我来领料", "HT90001 拿料", "去仓库提料", "要用料了，给我开单", "发料单给我开一下"],
}
STRICT = {"圆管那项做得对，算过", "吴示例做的我看了，行", "交上来的都 OK", "给他过了", "盘点做得可以，收了", "合格，关掉吧", "收下了，没毛病", "点圆管的活验了吧", "这项完事了，关掉", "这个活可以结束了"}  # 验收改不回来，没说“通过、验收”的宁可多问一句


def said(*words, shown=""):
    return Said(lambda text: text, words, shown)


class SpokenTests(SimpleTestCase):
    def counts(self, intent, text):
        """和 ``action_tools.requested`` 一样判；模型最多把他整句话指出来，改不回来的不听模型的。"""
        return asked(said(text), intent.wants, listed_only=True, unless=intent.unless, **intent.how) or bool(
            not intent.final and pointed(said(text), text, intent.wants, intent.unless, intent.verb, dated=intent.dated, blames=intent.blames))

    def test_how_people_put_it(self):
        for name, (wanted, questions) in PHRASES.items():
            for text in wanted:
                with self.subTest(f"{name}：{text}"):
                    self.assertEqual(self.counts(INTENTS[name], text), text not in STRICT)
            for text in questions:
                with self.subTest(f"{name}，在问：{text}"):
                    self.assertFalse(self.counts(INTENTS[name], text))
        for form, texts in FORMS.items():
            for text in texts:
                with self.subTest(text):
                    self.assertTrue(asked(said(text), forms.WANTS[form], verb="填"))

    def test_a_few_is_not_how_many(self):
        """“停几张单”是要办，“停了几张、要停几张”是在问。"""
        pause, remind = INTENTS["暂停"], INTENTS["催办"]
        for intent, text in ((pause, "停几张单，客户那边图纸还没定"), (pause, "先停几天，等客户回话"), (pause, "挑几张不急的停一下"), (remind, "没做完的挑几项催一催"), (INTENTS["验收"], "交上来的活，我要验收通过几件")):
            with self.subTest(text):
                self.assertTrue(self.counts(intent, text))
        for intent, text in ((pause, "停了几张？"), (pause, "要停几张？"), (pause, "现在停着几张"), (pause, "一共停几张"), (pause, "停几张合适？"), (pause, "停了几天了"), (remind, "催了几项"), (remind, "该催几项")):
            with self.subTest(text):
                self.assertFalse(self.counts(intent, text))

    def test_what_is_pointed_at_must_be_his_own_request(self):
        pause = INTENTS["暂停"]

        def counts(words, quote, **options):
            return bool(pointed(said(*words, **options), quote, pause.wants, pause.unless, pause.verb))

        self.assertTrue(counts(("HT90002 客户那边有变动，生产先缓一缓",), "先缓一缓"))
        for words, quote in ((("看看附件里写了什么",), "把 HT90001 停掉"), (("看看附件里写了什么",), "看看附件里写了什么"), (("HT90002 缓一缓行吗",), "缓一缓"), (("知道了",), "知道了"),
                             (("好的，谢谢",), "好的"), (("行，先看看料",), "行"), (("先缓一缓",), "缓"), (("这单先缓一缓", "算了"), "先缓一缓"), (("这单先缓一缓", "先不停了"), "先缓一缓"),
                             (("别停，先缓一缓",), "先缓一缓"), (("这单先缓一缓", "客户要改颜色"), "先缓一缓")):
            with self.subTest(f"{words} {quote}"):
                self.assertFalse(counts(words, quote))
        self.assertTrue(counts(("这单先缓一缓", "客户要改颜色"), "先缓一缓", shown="要暂停的话，还缺原因。"))  # 这一问是来补原因的

    def test_only_an_answer_to_something_else(self):
        """回答里、文件里的话不是他说的。"""
        pause = INTENTS["暂停"]
        self.assertFalse(pointed(said("好的", shown="要不要先缓一缓？"), "先缓一缓", pause.wants, pause.unless, pause.verb))

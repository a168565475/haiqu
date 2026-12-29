"""这句话是不是叫它现在就办。

话里有“暂停、通过”这类词还不够：在问、说以前、说以后、假设、转述别人、反话、说不要、只是评论，都不算。
只看话的样子，不猜意思；拿不准就不算，让模型反问他一句。改不回来的（验收通过、通过开发信）另要像一句干脆的吩咐。
"""
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import accumulate

from apps.outreach.countries import COUNTRY_NAMES
from apps.outreach.search_options import PRODUCT_NAMES

from .memory import plain

CLAUSE = re.compile(r"(?<=[，,。；;！!？?\n])")
MUST, ONCE, MANY = "MUST", "ONCE", "MANY"  # 一段要出现一次、可有可无、可以有好几段
SHORT, LONG = 30, 120  # 一句干脆的吩咐最多几个字；一小句超过多少字就不再细看
SENTENCE = re.compile(r"(?<=[。！!？?\n；;])")


# 国家、获客的品类、厂里常说的料和部件；库里有的料名、人名、厂名见 names.py
_GOODS = ("不锈钢", "不织布", "靠背", "靠垫", "靠枕", "连接件", "连接板", "连接管", "总成", "会议桌", "会议椅", "过滤网", "被套", "停车架")
_KNOWN = tuple(name for name in (*(chinese for _, chinese in COUNTRY_NAMES.values()), *PRODUCT_NAMES.values(), *_GOODS) if len(name) >= 2)


def without_names(text: str, names: Iterable[str] = ()) -> str:
    """认得的名字换成一个记号：肯尼亚的“肯”、越南的“越”、不锈钢的“不”，不是在说别的意思。"""
    found = sorted({name for name in (*_KNOWN, *names) if name in text}, key=len, reverse=True)
    return re.sub("|".join(map(re.escape, found)), "Xy", text) if found else text


def _any(*words: str) -> re.Pattern:
    return re.compile("|".join(words))


# ── 在问 ──

_ASKS = _any("要不要", "该不该", "是不是", "为什么", "为啥", "有没有", "了吗", "[了过]没(?!问题|事|毛病|意见|错|动静|反应|消息|下文|结果|影子|.{1,5}的)", "(?<![都也还])没有$", "哪些", "哪几", "哪项", "什么时候", "多久", "哪天了", "在哪家", "怎么", "谁")  # 在问情况或商量，不是要办
_SAME = re.compile(r"(?<!不)([^\W\d_不没]{1,2})不\1|([停排发喷催改换派行要能可好过通])没\2")  # 停不停、行不行、合适不合适
_HOW_MANY = re.compile("算几|(了|着|有|共|还|差|已经)[^的]{0,6}几(?![封张个件项单条家组批](没|都|不(?!合)|挺|还行|可以))|(?<!通)过几(?!天|日|周|个月)|[到出]来?几|(?<!我)(要|该|能|得|可以).{0,4}几[张个项件单条次回](啊|呀|呢)?$|第几|几(点|号|时)|几[张个项件单条].{0,3}(合适|够|才)")
# 指出来的那几个字没有固定说法可对，所在的那一句只要像在问、在查，就不算
_LOOKING = re.compile("什么|多少|哪|吗|呢|谁|怎|没有$|有没|不是说|^(请)?(你)?(帮我|给我|替我)?(再)?(看|查|列|找|读|念|讲|说说|告诉|打开|导出|算|总结|翻译)")
_QUESTION = _any(_ASKS.pattern, "吗", "(?<![什那怎这多要])么$", "^(?!.*[着在等还正急可才]).*呢$", "(?<![都也还])没$", "不$", "是否", "能否", "可否", "(?<!没)什么", "多(少|长|大|高|远|晚|早|快)", "(?<!没)啥", "几时", "咋", "怎样", "会怎", "如何", "为何", "干嘛", "干吗",
                 "哪(?!怕|能|有这|都)", "来着$", "还是(不|先不|继续)", "(该|要|是).{0,8}还是", "还是.{1,12}(合适|好|划算|快|稳妥|省事|靠谱)$", "算不算", "有没", "(是|对)吧$", "好使不", "几(张|个|项|件|单|条|次|回|家|封|组|天)(才|合适|够)")
_LOOKS = re.compile("^(请|你|麻烦|先|再|帮我|给我|替我|帮忙|我)*(看(?!着|过|了|完)|查|列|读|念|讲讲|说说|说一下|说下|告诉我|打开|导出|算(?!了|他|她|它|过|合格|完)|总结|翻译|统计|问(一下|下|个|问)|请教|咨询|想(知道|问|了解|看)|了解|打听|教|演示|解释)")
_FINDS_OUT = re.compile("^(去|再|先|顺便|要|帮我)?(查|问|数|核|点|盘|看|备注|写|注明)")
_ERRAND = re.compile("(让|叫|派|喊|找|请|安排|麻烦|通知|催|提醒|去|备注|帮我|给我|替我).{0,14}?(问|查|看|点|数|核|确认|了解|打听|弄清|搞清|算|盘|报|回|说|找|搜|写|注明|标明|填)|要.{0,4}(写明|写清|注明|标明|问清|查清|弄清)|^(去|再|顺便)?(问问|问一?下)")  # “让他去问清楚哪天到、去点一下还差多少”：后面是要他查的内容
_SEVERAL = re.compile("有几(个|张|件|条|家|封|组|批|样|种)(?=.{2})")
_GO_ON = re.compile("(^|，)(都|全|一起|顺便)?(帮|麻烦|请|给我|把)")
_REPORT_BACK = re.compile("^.{0,6}(完|好|了|后|之后|以后)(就|再)?(告诉我|跟我说|回我|报给我|跟我讲|给我)|^(顺便|然后|再|另外|回头)(帮我|给我|也)?(看|查|告诉|跟|问|数|统计)")  # “发完告诉我一共几封”
_TAG = re.compile("(你?看|你说|这样)?(是|对|行|好|可以|成|中|要得)(吗|么|吧|不|不(是|对|行|好|可以))|可不可以|没问题吧|怎么样|如何")  # 单独一个尾巴，跟着前一小句看
# “能帮我停一下吗、麻烦停一下好吗”是客气；只有“能停吗”的是在问
_POLITE = _any("帮", "替我", "给我", "麻烦", "劳烦", "劳驾", "辛苦", "请(?!问|假|示|教)")
_POLITE_HEAD = re.compile("^(那|你|请问|请)*(能不能|能否|可不可以|可否|能|可以|方便)")
_POLITE_TAIL = re.compile("(好吗|行吗|可以吗|好不好|行不行|可不可以|可以不|好不|行不|成吗|吗)$")

# ── 说的是以前 ──

_PAST = _any("已经?(?!经?(可以|能))", "早就", "早已", "早先", "先前", "当初", "刚刚", "刚才", "刚(?!好|刚)", "昨天", "昨晚", "昨日", "昨儿", "前天", "大前天", "头天", "上个?(周|星期|礼拜|月|季度)", "今早", "(上午|早上|中午|下午)(?!再|去|来|把|让|叫|给|派|找|要|安排|前|之前)", "(上午|早上|中午|下午)(?=.*了$)",
             "那会儿?", "那天", "那次", "那时", "那阵子?", "后来", "原来(?!的|那)", "本来", "上次", "上回", "前几天", "前阵子?", "前两天", "当时", "去年", "最近", "这几天", "(?<![天号一二三四五六日午点底末])(之前|以前)", "手滑", "手快", "不小心", "误(点|标|操作|发|停|退)")
_DONE = _any("了", "过(?!来|去|几天)", "完", "的$")
_OF = _any("的", "那", "这", "说", "写")  # “昨天说的那张”：昨天只是用来说是哪张
_TELLS = _any("帮", "给我", "请", "麻烦", "吧$", "赶紧", "(?<!手)快(?!要|到)", "马上", "立刻", "现在就", "直接")  # 有这些字，说的是现在要办
_NUMBER = "[一二两三四五六七八九十百几半\\d]|好多|不少|很多|好几"
_BECAUSE = re.compile("是(因为|为了|由于)")
_HAPPENED = re.compile(  # 紧跟在那个词后面：停过一次、催了三回、搜完了、改好了、是因为缺料
    f"^((去|来)?过(?!来|去|几天|一遍|一下)|(掉|出去|过|回去|走)?了.{{0,2}}({_NUMBER})|到({_NUMBER})+(家|个|张|件|条|封|位|批)|(出来|回来)(?!吧|嘛|呀|啊|哈|$)|[完好成到](了|他|她|才|以后|之后|就|再)|是(因为|为了|由于)|着(?!吧|$)|在)")
_AGAIN = re.compile("(正在|一直|还在|天天|整天|老是|老要|老得|老|总是?|经常|常常|往往|从来|动不动|每次都?|每回都?|(那|上|下|第.)(次|回)|每(天|周|月|年|次|回|个月)).{0,3}$|(?<!还)(?<!你)(好|难)$|又.{0,2}$|还(?!是|有|没|剩).{0,2}$|被.{0,8}$|(让|叫).{1,5}给$|(?<![周期统唯])一$|(?<!现)在$|有[一二两三四五六七八九十几半\\d]+(家|个|张|件|项|封|次|回|成|批).{0,2}$")
_BARE = re.compile("^(过|掉|出去|完|好|回去|走|进去|上|下来)*了(呀|啊|哦)?$")  # “都通过了”：是已经通过，还是要通过，分不清
_PERFORMS = _any("算", "认", "给(?!我)", "把", "帮", "吧", "收", "先", "可以", "能", "该", "不", "别", "要")
_I_DID = re.compile("^(.{0,8}[，,])?(我|我们|咱们?)(自己|这边|这里|都)?(在.{1,6}|把.{1,10}|给.{1,6})?$")

# ── 说的是以后、还没拿定主意 ──

_LATER = _any("打算", "(我们?|正|在|都)(还|正|也|是|在)*(准备|计划|想着|琢磨|寻思|盘算)", "考虑", "(?<![了掉下住])再(说|看|议|定|决定|考虑|商量|研究)", "我.{0,2}再(查|想|等|问|看|核|确认|盘|量|数|点)", "我(会|当面|亲自|自己)", "时候再", "可能", "也许", "说不定", "估计", "估摸", "恐怕",
              "搞不好", "没准", "八成", "大概率", "有点想", "倾向", "下(次|回|批)", "迟早", "早晚", "将来", "总有一天", "暂时不(?!要)", "看情况", "视情况", "得看", "要看", "取决于", "找时间", "抽空", "抽时间", "有机会", "不着急", "心里没底")
_THEN = re.compile("((?<![给帮替])我们?(.{0,4}[午天上周早晚点])?|等我.{1,12}|咱们?|了|到|行|后|时候|的话|回来|完|齐|好|有.{1,4}|先.{1,12})再(?!说)")  # “不到我再停”；“再催一下”不是
_VAGUE = re.compile("(过(两|几)(天|周)|过阵子?|回头|改天|改日|晚点|晚些|迟点|迟些|以后|有空|到时候?|到点|节后|年后|过完.{1,6}).{0,6}(再|才|一起|统一)|再(弄|搞|办|讲)$")  # 没有准日子的以后，派活、改时间也不算
_SOMEDAY = re.compile("(明天|后天|明早|明晚|明儿|下周.?|下个?星期.?|下个?礼拜.?|下个?月|过(两|几|一)?(天|周|阵子?|个月)|晚点|晚些|晚一点|回头|改天|改日|以后|到时候?|月底|月初|年后|年底|年前|节后|周[一二三四五六日]|有空|等.{1,16}?)(我们?|咱们?)?(再|才|就)")
_UNSURE = _any("^(但|不过|可|其实)?(是)?(我(自己|们|这边|这里)?)?(也|还|都|现在|暂时|目前)*(没|没有)(想好|想清楚|决定|定下来|定|考虑好|看|看过|看完|拿定主意|同意|答应|点头|松口|拍板)(呢|啊)?$", "拿不定", "(我|自己|咱们?).{0,4}没有?(拿定|想好|想清楚|考虑好)", "拿不准", "犹豫(?!的)", "纠结", "两头为难", "左右为难",
               "再决定", "([^\\W\\d])不\\1.{0,2}没定",  "(我们?|自己).{0,4}(在想|在考虑|商量)", "(先|想|要).{0,4}自己.{0,3}(看|过)(一)?(遍|下)", "没说(要|让)", "不一定(要|真)", "我.{0,4}(得|要|先|去).{0,3}(问|请示|跟).{0,4}(老板|经理|厂长|主管|领导)", "不(晓得|知道|清楚|确定)(是不是|真的|要不要|该不该)", "想一想", "想想(看|再)", "走一步看一步", "我来?定$", "不过.{0,2}先(听|看|问|等)")

# 明早一上班就、今晚下班后再、明天再：紧接着才是要办的那个词。派活、改时间说的“明天”是要办的内容，只有“明天再”才算以后
_A_DAY = "(?:明天|明早|明晚|明儿|今晚|后天|大后天|下周.?|下个?星期.?|下个?礼拜.?|周[一二三四五六日]|礼拜[一二三四五六日天]|星期[一二三四五六日天])"
_TILL_THEN = re.compile(f"{_A_DAY}.{{0,8}}(?:再|就|才)(?:把.{{0,12}}|给.{{0,8}}|先|要)?$")
_TILL_THEN_AGAIN = re.compile(f"{_A_DAY}.{{0,8}}再(?:把.{{0,12}}|给.{{0,8}})?$")
_NOT_TODAY = re.compile(f"(?<![到至])(?:^|[^到至让叫派请喊]){_A_DAY}.{{0,8}}再(?!说|看|议|定)")  # 没有认得的词时看整句：“等明天再停90001”

# 吩咐完又犹豫：“验收通过吧，我再想想”。只看吩咐后面的几小句；说的是别的事（“别的我再想想”）不算
_THINKS = "(?:想想|想一想|想一下|再想|想清楚|考虑(?:考虑|一下|下)?|琢磨(?:琢磨|一下|下)?|掂量(?:掂量|一下|下)?|斟酌(?:斟酌|一下|下)?|合计(?:合计|一下)?|寻思(?:寻思)?|盘算(?:盘算|一下)?|权衡(?:一下)?|(?:想|考虑|琢磨|掂量|斟酌|合计|寻思)(?:他)?(?:[一两几半]|\\d+)个?(?:晚上?|宿|天|会儿?|阵子?))"
_HIS_SIDE = "(?:算了|不过|但是?|可是?|嗯|哎|唉|要不|还是|那|先|回头|晚点|待会儿?|等会儿?|等下|今晚|明天|明早|明晚|后天|下?周[一二三四五六日]|下周|早上|上午|中午|下午|晚上|下班后?|过两天|让|容|给|叫|咱们?|我们?|自己|这(?:事|个|件事?|张单?|批|几[封件])|还|也|得|要|想|有点|再|好好|仔细|多|慢慢|认真)*"
_WAVERS = re.compile(f"^{_HIS_SIDE}{_THINKS}(?:吧|了|呢|啊|哈|先)?(?:再(?:说|定|决定|告诉你|回你))?(?:吧)?$|^{_HIS_SIDE}再(?:定|决定|定夺|拿主意)(?:吧)?$|^{_HIS_SIDE}你?先?(?:别急|不忙|别忙|别着急)(?:吧|啊|哈|哦)?$|^先不急(?:吧|啊|哈)?$")
# 改不回来的从严，看句子的样子，不看是哪个动词：吩咐完，他自己又要“再……、回去……”，或者说自己没把握，都算没拿定
_ELSE = "另|别的|其他|其它|其余|剩|下一|下批|新|打样|安排|派|休息|的$"  # 说的是别的几件，或者接着要办的别的事
_WAVERS_FINAL = re.compile(f"{_WAVERS.pattern}|{_THINKS}|^(?!(?:再|回去)(?:跟|和|给).{{0,6}}(?:说|道|发|报)){_HIS_SIDE}(?:(?:[回到去][^，]{{1,4}})?再(?!拖|不|晚)|回去)(?!.*(?:{_ELSE}|(?:过|好|完)了$|[看核查点数]过$))|^{_HIS_SIDE}(?:看看|看一看|看一下|看一眼|看一遍|过一遍|看吧|看情况|说|说吧|议|定|定吧|商量|问问)(?!.*(?:{_ELSE}))"
                           "|^等我|没.{0,3}(?:数$|底|谱|把握)|不太?踏实|不太?放心|不敢|说不好|说不准|不太?确定|不太?肯定|[吃拿把]不准|别急|不急|不忙|不着急")

# ── 假设 ──

_IF = _any("真(的)?(要|给|把|派|停|改|退|催|标|发|搜|让)", "再(这么|那么|这样|那样)", "如果", "要是", "假如", "假使", "假设", "若是", "如若", "倘若", "万一", "一旦", "只要", "除非", "哪怕", "就算(?!完|了|过|合格|通过)", "即使", "即便", "否则", "不然", "比如", "例如", "比方", "设想", "换作", "换成(我|你)", "碰到", "遇到", "凡是", "再不.{1,8}就",
           "(对得上|没错|没问题|合格|可以|没毛病|行)(的话)?(你|我)?就", "(到|齐|好|完|定|来|回|有|付|签)了(你|我|咱们?)?就(?!行|好)")
_SO = re.compile("(?<!这)(?<!那)(?<!今天)(?<!明天)(?<!现在)就(可以|能|会|得|该|要|只能)")  # “客户签了字当天就可以恢复”
_IF_POLITE = re.compile("(如果|要是)?(你)?(可以|方便|行|有空|没问题|能)的话")
_THEN_WHAT = re.compile("^.{0,12}的话|^.{0,8}(以后|之后)$|^.{0,3}?(之后|以后|的时候|(?<!最)前(?!面|天|排|头|台)|之前)|^.{0,8}(会|才能|才会|才行|等于|意味|说明|影响|导致)")

# ── 转述别人的话 ──

_OTHERS = "(客户|客人|老外|买家|对方|人家|经理|厂长|老板|主管|领导|上面|同事|大家|有人|他们?|她们?|采购|跟单|业务员?|仓库|质检|品检|财务|会计|车间主任|计划员|外协厂|供应商|班长|组长|师傅)"
_TOLD = _any(f"{_OTHERS}.{{0,6}}的$", "听说", "据说", "的(意思|意见|说法|看法|要求|想法|建议)是", "提议|反馈|传话|传达|带话|在传|传言", "有人(?!手)", "(?<!我)想让.{1,12}$", "^(就)?(让|叫|要|催|求|逼|劝)我们?",
             f"(?<![给跟让叫找帮替去催问退新])(?<!提醒){_OTHERS}(那边|那里|这边)?(在.{{1,5}}(里|上))?(也|都|就|又|一直|非|刚|昨天|今天|正|在|还)*$",
             f"{_OTHERS}(那边|那里|这边)?(也|都|就|又|一直|非|刚|昨天|今天)*(让|叫|要|想|催|同意|答应|嫌|吵着?|问)",
             "(催|跟|找|求|逼|劝|叫|让|喊|问|告诉|通知|嘱咐|交代|提醒)我们?(?!的)",
             "((?<=[跟和给对向]我)|(?<!我)(?<!我们)(?<!再))(说|讲|提(?!前|交|醒|高|供|个醒)|(?<!的)要求|建议|希望|觉得|认为|主张|提出|反映|嚷|嘀咕|喊着|吵着|闹着|来电|发消息)(?!一声|一下|清|明(?!年|天|早|晚)|好的|定)",
             "我们?(个人|自己)?(觉得|感觉|认为|看)(?!.*吧$)", "(群里|邮件里?|微信里?|系统|会上|电话里|合同|单子)(上|里)?(说|写|提示|显示|讲|定)")
_TELLING = re.compile(f"(给|帮|替|找|催|问|提醒)[^说讲，]{{0,8}}{_OTHERS}$|^(你|去|再|请|麻烦|帮我|替我|赶紧|现在|顺便)*(跟(?!单)|和|给|对|向|同(?!事|行)|找)(?!我).{{1,8}}(说|讲|提)|(按|照|按照|听|依).{{1,8}}(说|要求|意思|吩咐|交代|建议)的?")
_THEIRS = re.compile("是.{1,8}(的意思|说的|定的|要求的|交代的|让的|提的)|(的意思)$")
_SPEAKS = re.compile("(说|讲|表示|意思是|回复|通知|提|提到|交代|商量|反映)(了|过)?$")

# ── 说不要 ──

_NOT = re.compile("(?<!特)(?<!分)(?<![有是]个)(别|莫|慢着|且慢|不忙|不要|不用|(?<!能)不能|不可以|甭|勿|不该|不应该|不许|不准|用不着|犯不着|没必要|没法|没办法|不好(?!意思)|不便|不想|不愿|不肯|不敢|不值得|不同意|不赞成|不支持|不建议|不需要|无需|先不(?!急)|暂不|不必|不急着|舍不得|不算|算不上|谈不上|没说|没让|没叫|没有?要|不是(要|叫|让|说)"
                  "|(取消|撤销|撤回|解除|免)了?)(?!忘|漏|的|人|处|家|管|落下|耽误|磨|等|拖)")
_FORBID = re.compile("^.{0,8}?(别|不用|甭|先不|不必|用不着)(?!急(?!着)|忘|漏|的|人|处|再?拖|磨|让|耽误|管|停着|再?等|再?理|再?问|客气|担心|怕)")  # “别退吴示例的，我自己改了”
_NOT_AFTER = re.compile("(别|不要|不用|甭|莫)(急着|再)?(发|建|弄|办|动|做|搞|催|去|派|改|换|开|排|标|退|搜|找|写|通过|验|收|放)?(出去)?(了|啦)?$|先别[^\\W\\d]{1,2}$|^.{0,4}就算了")  # “那张单先别建、提醒先别发”
_CANNOT = re.compile("^不(了|得|动|成|下|起|上|过)")

# ── 反话、抱怨、评论 ──

_IRONY = _any("早知道", "还不是(一样|得|要)", "早该", "本该", "哪能", "不至于", "怎么可能", "怎么行", "凭什么", "凭啥", "开什么玩笑", "开玩笑", "厉害了", "真行$", "完美", "垃圾箱", "个个都", "个(鬼|屁|头|毛线?)", "那真(是|的)", "(跟|像).{1,10}似的", "想得美", "想得.{0,2}美", "做梦", "才怪", "难道", "岂", "亏(你|他|她)", "笑话", "搞笑", "逗我", "别逗", "谁说(要|的)", "未免", "太(随便|草率|儿戏|离谱)", "胡闹", "瞎搞", "瞎弄", "说得轻巧",
              "想啥呢", "至于吗", "哪有这", "有这样的", "这也叫", "这也能", "也(敢|配|好意思)", "这也.{0,6}那也", "不都一样", "有(什么|啥)用", "过家家", "辞职", "生怕", "真有(眼光|本事|你的)", "当摆设", "干脆.*(算|好|得)了", "好意思", "早干嘛", "脑子", "服了", "无语", "气死", "烦死", "累死", "折腾", "受不了", "受够",
              "头(疼|大)", "没完没了", "呵呵", "骗谁", "糊弄", "应付", "省省吧", "拉倒", "合着", "敢情", "看着就烦", "白(跑|干|忙|搭)", "喝西北风", "跑光", "再.{1,3}下去", "(?P<three>[^\\W\\d])(?P=three)(?P=three)", "(?P<to>[^\\W\\d])来(?P=to)去", "(?P<says>[^\\W\\d])就(?P=says)(?!行|好)", "(你|可)真(?!的)", "真(会|聪明|行啊|能干|厉害|棒)", "你行你", "眼光", "说不定", "反而", "最省事", "我来(跟|找|问)", "供着", "你是?想.{1,10}(吧|啊|吗)$")
_HABIT = _any("从来", "一向", "向来", "历来", "通常", "一般", "平时", "往往", "经常", "常常", "每次", "每回", "容易", "难免", "自动", "系统会", "多半", "基本上?", "讲究", "主要", "多数", "大多", "大都", "大部分", "有些", "(?<!所)有的")
_REMARK = re.compile("^.{0,8}(最|很|太|特别|挺|蛮|越来越|比较|真)(?!快|早)")
_TIRED = re.compile("^.{0,2}得(?!到|了|再)|^.{0,6}(也|都)(不|没|做不|干不|搞不|来不|一样)|^了.{0,8}(也|还是?|都|就)(不|没|是|能)|^来.{0,2}去|^.{0,2}(最(?!前|早|后|晚|近|先|上|急|高)|是(?!不是|哪|谁|什么|否))")
_NO_USE = re.compile("跟没.{1,6}(一个?样|差不多|区别)|就跟.{1,12}一个?样")  # “催了跟没催一个样”
_KIND = re.compile("^(这|那)个?(按钮|键|功能|页面|菜单|流程|标准)|^(率|键|按钮|功能|页面|菜单|原因|记录|流程|次数|期间|名单|消息(?=.)|标准|规则|制度|比例|.{0,4}那几?天(?=.)|当天|中(?!午)|时(?!间)|.{0,6}(这|那)(件|个)?事(?=.{2}))")  # 说的是这类事：通过率、暂停期间
_NOUN = re.compile("^(回|去|掉|过|了|出)*的(事|活)|^(他|她|我|你)们?的(事|活)|^.{0,8}的事(?!别|抓|赶|快|了|吧).{2}|^.{0,4}的(事|活)(先|不|还|怎|再|等|归|由|早|真|也|基本)|^(掉|过)?了(?!吧|啊|呀|这|那|它|他|她|就行|就好|再说|先|谢|给|把|$)[^\\W\\d_].|^.{0,3}(也|都)(?!行|可以|给|帮|要)|^(了|过|掉|着|完|好|出去|过去|出来|回来|到|来|去|上|下来)*的(?!话|了|吧|时候|标)(?=.)")  # 停掉的那几张
_TOPIC = re.compile("^(塑|粉|漆|产|单子?|工单?|活|客户|货)*((的|这|那)(件|个|些)?(事情?|活儿?)$|不(急|用|忙)|(这|那)个?(事情?|活儿?|按钮|键|功能|页面|流程)(?!.{0,4}(抓|赶|快|你))|(这|那)(?=.*(也|就|还|真|太|很|不|没))|(我|咱们?)(?!要)|也(?!行|可以|给|帮|要)|还|又|归|由|太|很|真)")  # “喷塑的事、排产不急、外发单我上午建过一张”：拿它起个头，说的是别的
_ORDERS = re.compile("^我说|把|帮|给我|麻烦|请|先|赶紧|马上|立刻|直接|一下(?!子)|掉|吧$")
_LIKE_AN_ORDER = re.compile("给|去|来|再|现在|今天|明天|\\|(上|好|出去|出来|起来|下去|走|了|啊|呀|嘛|哈|啦)*$|\\|[^的了过着得在也就都是还又]")  # 单个字对上的（喷、排、找）：有吩咐的字、放在最后，或者后面跟着要办的东西
_THEN_IT = re.compile("^(?!.{0,8}(今天|明天|后天|今晚|明早|现在|马上|立刻))[^，]{0,10}(就(?!写|说|按|行|好|是|要).{0,3}(会|能|得|多|少|没|不|完|坏|乱|惨|废|赶|急)|(全|都)得|来不及)|^.{0,10}(上不去|下不来|起不来|不过来)")  # “再拖一天，后面全得改”“返工一次，人工就多花一倍”：说的是后果
# 吩咐里不大会有的字：“最怕停、是经理安排的、又才改过”；整段修饰（还没交活的几个人）和几个固定说法不算
_ALOUD = re.compile("刚才|越.{1,2}越|^[^是就]{1,14}的(?=.)|还是|所有|没问题|总共|还?没(.{1,4}(的|完|好)|交|回|到|弄|做)|对比|每一?(个|件|项|张|家|天|周)|最(后|新|近|急|早|晚|迟)|为了|会议|会上|不急|要得|得(再|重|去|赶)|不合适|连同|难度|得空|会儿")
_FAULTS = re.compile("[没不太很最比难]")  # 标不合适、退回，说的就是哪里不好：“跟我们不搭”
_STRAY = re.compile("[没不还肯终竟居又才只怎难是最真会很太越被靠比总凡得]|的份|多花|(才|不)轮|轮(不|得)到")

# ── 改不回来的：去掉公司名、单号、客气话，剩下的只能是“哪几样”和几个虚字 ──

_FILLER = "那|就|你|请|麻烦|劳烦|帮我|帮忙|替我|给我|能不能|能|可以|把|将|也|都|全部?|统统|今天|一起|一并|一次性|批量|一律|统一|直接|先|现在|马上|赶紧|给他|给她|给它|给|审核|确认|点个?|打个?|算|我要|我|同意|的|一下|下"
_ANY = r"[^\W\d_没不还想肯终竟居又才只怎难是]"  # 这些字一出现，多半不是在说哪一样
_THINGS = rf"{_ANY}{{0,10}}?((那|这|剩下?|其他|所有)?[一二两三四五六七八九十几\d]*(个|项|件|条|份|封|组|批|些|家|单|几)((?!.{{0,5}}[他她我]){_ANY}{{1,6}}?)?|活|工作|信|报告|清单|东西|任务|样品?|照片|图纸?|表格?|单子|记录|数据|色卡|盘点|列表里?|的)"
_WORK = r"[^\W\d_没不还想肯终竟居又才只怎难是就了着后第要归会咱你他她块能该我怕觉已底次望当被都专越总每有再留到让叫讲问听靠因如若比最很太真负得应须敢愿希争凭除按]"  # 活可以叫任何名字（弯管、开料、样品拍照），只是不能带着“能、该、我、已、都”这类字
_DONE_NOW = re.compile("(过|掉|完|出去|走|回去)?[了啦咯喽](?!吧|呗|嘛|哈)")
_WITH_HANDS = re.compile("我(?!要|想|同意|确认|批准)[^的，]{0,8}(把|将|给)")  # “我刚把那几封放行”：是他自己动手，不是叫它办
_INSIDERS = re.compile("^(那个?|这个?|新来的?|副|老)?(我|咱|经理|厂长|老板|主管|领导|同事|采购|跟单|业务|仓库|质检|品检|财务|会计|车间主任|主任|总监|计划员|班长|组长|师傅|实习生|文员)")
_REASON = re.compile("看|核|查|对|(?<![零一二两三四五六七八九十\\d])点|数|量|试|确认|同意|没意见|没问题|放心|满意|着?急|催|要|等|说|觉得|写|问|认|可以|ok", re.I)
_WHO_DID = re.compile("(点|按|批|给|签|选|审|打)的$|([他她]|(?<![帮给替])我).{0,3}(点|按|批|签)了$|亲自")  # “我前天点的通过”“他自己点了放行”
_LEADS = re.compile("把(?!关|握)|(?<!即)将|劳驾|拜托|辛苦|赶[紧快]|马上|现在就|直接|帮我|帮忙|给我|替我|麻烦|劳烦|请(?!假|示|问|教|客)")
_SOMEONE = re.compile(f"({_OTHERS}|他|她|人家|Xy)(那边|自己)?(已经|早就|昨天|前天|上周|刚才?|今天|当天|也|都|就|又|才)*$")
_SUMS = re.compile("汇总|总装|总成|总表|总账|说明书|展会|\\d{1,2}月(\\d{1,2}[号日])?(?=写|生成|出|那|的)|\\d{1,2}[号日](?=写|生成|出|那|的)")  # “考勤汇总”的“总”不是“总是”，“展会”的“会”不是“会不会”
_YET_TO_DO = re.compile("还?没(审|批|看|发|验|处理|审核|验收|通过)过?的")  # “剩下没审的”说的是哪几样
_SET_FOR = re.compile("(晚[点些]|晚一点|回头|改天|改日|迟[点些]|稍后|待会儿?|等会儿?|等一?下|过(两|几)天|下个?(周|星期|礼拜|月)|周[一二三四五六日天]|星期.|礼拜.|[\\d一二三四五六七八九十]+号|[初月年]底|月初|年前|节前|明[天早晚儿]|后天|晚上|下午|傍晚|中午|夜里|早上|上午)(统一|一起|一并|来|去|再)?$")  # “圆管周五验收”：说的是哪天
_LEAD_IN = "你|那|就|那就|先|能|能不能|可以|都|赶紧|赶快|快|现在就?|马上|立刻|今天|顺便|直接|好的?|行"
_ASKED_WITH = "帮我|帮忙|麻烦你?|劳烦|请你?|替我|给我|给|把|将"
_NAME = r"[^\W\d_没不还想肯终竟居又才只怎难是就了后第要归管会咱你他她块]"
_WHICH = rf"第[一二三四五六七八九十\d]+(批|封|组|件|个|项)|{_NAME}{{1,6}}(那|这){_NAME}{{1,10}}|{_NAME}{{0,8}}的({_NAME}{{1,10}})?|{_NAME}{{0,6}}(那|这|剩下?|其他|所有|全部|[一二两三四五六七八九十几\d])+(个|项|件|条|份|封|组|批|些|家|单)({_NAME}{{1,6}})?"  # 通过冯示例交的订舱单、发出去那几封
_DONE_WITH = "一下|了|掉|过|出去|吧|给他|给她"
_SOFTENED = f"{_DONE_WITH}|呀|啊|哦|哈|呗|嘛|就行|就好|好了|得了"
_SEND_THEM = "(让(它|他)们?|然后|并|再)?(发|发送|发走|发出去|发掉)吧?"
_LOOKS_BACK = re.compile("^(那|都|这)?(是|已经|早就|昨|前天|前几天|上(周|次|个|回)|去年|当时|原来|结果)")  # “把那封放行，是前天的事了”
_NOT_YET = re.compile("^(但|不过|可)?(也)?(得|要|先)?(等|到时|以后|回头|晚点|改天|明天|后天|下周).{0,14}(再|才)(说|定|决定|议|商量|讨论|$|(看|办|弄|处理|批|通过|放行?|发|验收?|审核?)(出去)?(吧|了)?$)|的话$|^(但|不过|可)?(先|再)?(等等|缓缓|放一放|放着)|^(哦|唉|哎|嗯)?(还是)?(算了|(不用|不要)(了|吧|$)|先不|(先)?别(弄|办|通过|验|发|放|点|动))")
_VERDICT = re.compile("没有?问题|合格|都ok|可以", re.I)  # 只是评价，不等于叫它通过
_HANGING = re.compile("(别|不要?|不用|不能|没|想|要|把|给|让|叫|说|讲|再|打算|准备|的|是)$")
_CODES = re.compile(r"[a-z]{1,8}-?\d[\d-]*|\d{4,}[\d-]*|[a-zà-ÿ][a-zà-ÿ&.']*", re.I)


@dataclass(frozen=True)
class Piece:
    """一小句：``raw`` 原样，``text`` 去掉标点，``before``、``after`` 同一句话里它前面、后面的几小句，``asked_after`` 后面跟着一问，``asked_near`` 同一句话里别的地方在问。

    ``breaks`` 是他用空格代替逗号断开的地方。
    """

    raw: str
    text: str
    before: str = ""
    after: str = ""
    asked_after: bool = False
    asked_near: bool = False
    breaks: tuple[int, ...] = ()


@dataclass(frozen=True)
class Hit:
    """那个词落在哪一小句的哪里。``dated`` 日期是要办的内容，``final`` 改不回来，``blames`` 本来就是说哪里不好，``pausing`` 本来就会说“别做”。"""

    piece: Piece
    start: int
    end: int
    dated: bool
    final: bool
    blames: bool = False
    pausing: bool = False

    @property
    def words(self) -> str:
        return self.piece.text

    @property
    def ahead(self) -> str:
        return self.words[:self.start]

    @property
    def near(self) -> str:
        """空格断开的，只看紧挨着的这一截：“布没到 90001 给我停掉”。"""
        return self.words[max([0, *(at for at in self.piece.breaks if at <= self.start)]):self.start]

    @property
    def rest(self) -> str:
        after = self.words[self.end:min([len(self.words), *(at for at in self.piece.breaks if at >= self.end)])]
        return _POLITE_TAIL.sub("", after) if _POLITE.search(self.words) else after


def pieces(text: str) -> list[Piece]:
    found: list[Piece] = []
    for sentence in SENTENCE.split(text):
        parts: list[str] = []
        for clause in CLAUSE.split(sentence):
            if not plain(clause):
                if parts:
                    parts[-1] += clause
            elif parts and (_TAG.fullmatch(plain(clause)) or _SPEAKS.search(plain(parts[-1]))):
                parts[-1] += clause
            else:
                parts.append(clause)
        texts = [plain(part) for part in parts]
        asks = [index for index, (part, text) in enumerate(zip(parts, texts)) if questions(Piece(part, text))]
        left_open = max((index for index in asks if not _FINDS_OUT.search(texts[index])), default=-1)
        for index, (part, text) in enumerate(zip(parts, texts)):
            found.append(Piece(part, text, "，".join(texts[:index]), "，".join(texts[index + 1:]), left_open > index, bool(asks) and asks != [index], _breaks(part)))
    return found


def _breaks(clause: str) -> tuple[int, ...]:
    """空格断开的地方，按去掉标点以后的位置算。前一截太短、话没说完的（“先别 停”）不算断开。"""
    found, at = [], 0
    for part in clause.split():
        name = part[:1].isascii() and part[:1].isalpha() and clause[:clause.find(part)].rstrip()[-1:].isascii()  # 英文公司名中间的空格
        if at and not name and not _HANGING.search(before) and len(_CODES.sub("", before)) >= 4:
            found.append(at)
        at += len(plain(part))
        before = plain(clause)[:at]
    return tuple(found)


def asking(clause: str, *, looking: bool = False) -> bool:
    """这一小句是在问。“几”两头都用：“停几张单”是要办，“停了几张、要停几张、停几张？”是在问。

    ``looking`` 更严，用在没有固定说法可对的时候：只要像在问、在查就算。
    """
    words = plain(clause)
    return bool(_ASKS.search(words) or _SAME.search(words) or ("几" in words and (_HOW_MANY.search(words) or re.search("[？?]", clause))) or (looking and _LOOKING.search(words)))


def _core(text: str) -> str:
    """客气话去掉头尾，再看里面是不是在问。"""
    return _POLITE_TAIL.sub("", _POLITE_HEAD.sub("", text)) if _POLITE.search(text) else text


def questions(piece: Piece) -> bool:
    if _REPORT_BACK.search(piece.text):
        return False
    text = _core(piece.text)
    if _SEVERAL.search(text) and _GO_ON.search(piece.after):
        text = _SEVERAL.sub("", text)  # “有几个部位要送出去喷，帮我把单建了”：几个就是好几个，不是在问
    if text == piece.text and re.search("[？?]", piece.raw):
        return True
    errand = _ERRAND.search(text)
    return _wonders(text) and not (errand and not _wonders(text[:errand.end()]) and not text.endswith("吗"))


def _wonders(text: str) -> bool:
    return bool(_QUESTION.search(text) or _SAME.search(text) or ("几" in text and _HOW_MANY.search(text)))


def _is_question(hit: Hit) -> bool:
    looks, errand = _LOOKS.match(hit.words), _ERRAND.search(hit.words)
    # “派吴示例去看看，布到了没”是要他去看；派活的话，“问准了，螺丝哪天到”“记个活，数清楚有多少支”问的也是活的内容
    to_find_out = hit.dated and (re.search("问|打听|[数算查核]", hit.words[hit.start:hit.end]) or re.search("(问|打听|[数算查核点看]).{0,2}(清|准|明|一?下|出)", hit.piece.after))
    left_open = hit.piece.asked_after and not _ORDERS.search(hit.words) and not re.search("[看查问数核]", hit.rest) and not to_find_out
    looked_up = errand and hit.start >= errand.end() and _wonders(_core(hit.words))  # “让吴示例查一下 90001 停了没”：停是要查的事
    return questions(hit.piece) or left_open or bool(looked_up) or bool(looks and hit.start >= looks.end())


def _is_if(hit: Hit) -> bool:
    return bool(_IF.search(_IF_POLITE.sub("", f"{hit.piece.before}，{hit.words[:hit.start + 2]}")) or _SO.search(hit.near) or _THEN_WHAT.search(_SUMS.sub("清单", hit.rest) if hit.final else hit.rest) or hit.words.endswith("的时候")
                or (hit.ahead.endswith("再") and re.match(".{0,8}(就|可|会|都)", hit.rest)) or (not _ORDERS.search(hit.words) and (_THEN_IT.search(hit.piece.after) or (hit.piece.after and re.fullmatch("一(张|个|件|条|封)(单|活|信|工作)?", hit.rest)))))  # “恢复一张单，车间得重新领料”


def _is_told(hit: Hit) -> bool:
    return bool(_TOLD.search(_TELLING.sub("", hit.ahead)) or _THEIRS.search(hit.words))


def _was_done(hit: Hit) -> bool:
    """那个词后面是光秃秃的“了”：“通过了、给他过了、发掉了”。后面跟着“吧、呗、嘛、哈”的是在吩咐；“算他完成了”“我认了”说的是现在就算。"""
    word = hit.words[hit.start:hit.end]
    after = f"了{hit.rest}" if word.endswith("了") else hit.rest
    return bool(_DONE_NOW.match(after) or (word.endswith("验收") and re.match("好[了啦]", after))) and not word.startswith(("算", "认"))


def _by_himself(hit: Hit) -> bool:
    """做这件事的是他自己：“我当天就给通过了”。“我写的那几封”“帮我、给我”里的“我”不算。"""
    return bool(re.search("(?<![帮给替让叫跟问找])我", re.sub("(?<![帮给替让叫跟问找])我们?[^把将给]{0,8}?的(?=.)", "", hit.ahead)))


def _told_to(hit: Hit) -> bool:
    """有“把、帮我、麻烦、赶紧”带着，而且前面没有说是谁做的：“把那几件验收了”是吩咐，“车间主任把那几件验收了”不是。"""
    lead = _LEADS.search(hit.words[:hit.end])  # “把德国那批发了”整段是一个词
    if lead is None or _SOMEONE.search(hit.words[:lead.start()]) or re.search("(?<!给)Xy$", hit.ahead):
        return False
    if lead[0] in ("把", "将") and not re.search("你|赶[紧快]|马上|立刻|现在", hit.words[:lead.start()]) and any(map(_tells_a_story, hit.piece.before.split("，"))):
        return False  # “我们上周三熬到九点，把那二十几封全发出去了”
    who = _CODES.sub("", hit.words[:lead.start()])
    when = next(reversed(list(_PAST.finditer(who))), None)
    if when is not None and not re.search("[那这的]", who[when.end():]):
        return False  # “文员昨天已经帮我把那件验收了”
    if not re.search("把(?!关|握)|(?<!即)将", hit.words[:hit.end]):
        return True  # 没有“把”的，前面说的是要办哪几样：“圆管盘点给我验收了”
    return _spells(who, (f"{_FILLER}|{_LEAD_IN}|劳驾|辛苦你?|拜托你?|顺手|(上班|下班|开会|饭)前", MANY))


def _tells_a_story(earlier: str) -> bool:
    """前一小句在讲谁做了什么、什么时候做的。“我看过了”“经理同意了”“客户在催”是办这件事的理由，不算。"""
    when = next(reversed(list(_PAST.finditer(earlier))), None)
    return "趁" in earlier or bool(when and not re.search("[那这的]", earlier[when.end():]) and not _REASON.search(earlier)) or bool(_INSIDERS.search(earlier) and not _REASON.search(earlier))


def _is_past(hit: Hit) -> bool:
    if hit.final and ((_by_himself(hit) and (_was_done(hit) or _WITH_HANDS.search(hit.words[:hit.end]))) or _WHO_DID.search(hit.ahead)):
        return True
    if _BECAUSE.search(hit.rest) or _AGAIN.search(_SUMS.sub("清单", hit.near) if hit.final else hit.near) or (re.match(f"(?!一(次|回|遍))({_NUMBER})+(次|回|遍)", hit.rest) and not re.search("[再先多]", hit.near)) or _HAPPENED.search(hit.rest) or (_I_DID.search(hit.ahead) and re.match("(掉|出去|回去|完|好)?(了|过)(?!.*吧$)", hit.rest)):
        return not (_ORDERS.search(hit.words) and hit.rest.startswith("着"))
    if re.match(f"({_NUMBER})+(家|个|张|件|条|封)", hit.rest) and _PAST.search(hit.piece.before) and "了" in hit.piece.before and not re.search("把|帮|麻烦|请|先|吧$", hit.words):
        return True  # “昨天清了一遍线索，标掉十几家”
    if hit.words[:hit.end].endswith("一") and re.match("(天|周|个月|小时)(?!吧|等).{2,}", hit.rest):
        return True  # “停一天线厂里要亏好几千”
    if hit.rest and re.fullmatch("的(呀|啊|呢)?", hit.rest) and not _TELLS.search(hit.words):
        return True
    when = next((found for found in _PAST.finditer(hit.words) if found.end() <= hit.start), None)
    if when is None or _TELLS.search(hit.words[when.start():]) or "把" in hit.ahead[:when.start()]:
        return False
    between = hit.ahead[when.end():]
    done = f"{between}|{hit.rest}" if hit.final else hit.words[when.end():]  # “通过”里的“过”不是“做过”
    return bool(_DONE.search(done) or when[0].startswith("已") or not _OF.search(between)) and not ("把" in between and _OF.search(between.split("把")[0]))


def _is_later(hit: Hit) -> bool:
    if re.search("(^|，)等.{1,14}(回来|完|好|到|齐|了|以后|之后)$", hit.piece.before) and not re.search("先|现在|马上|赶紧", hit.words):
        return True  # “等他休假回来，让他自己把那几封通过了”
    if hit.final and _THEN.search(hit.ahead):
        return True
    if (_TILL_THEN_AGAIN if hit.dated else _TILL_THEN).search(hit.ahead):
        return True
    return bool(_LATER.search(hit.words[:hit.end]) or (re.search("先|等", hit.piece.before) and re.match("再|然后|接着", hit.near)) or _LATER.search(hit.rest) or re.match("(的话)?再(?!交|报|给|说|催|点|跟)", hit.rest) or _VAGUE.search(hit.words) or re.search(f"{_THEN.pattern}(给|跟|让|把|去|叫)?.{{0,4}}$", hit.ahead)
                or (not hit.dated and _SOMEDAY.search(hit.ahead + hit.words[hit.start:hit.end])))


def _is_not(hit: Hit) -> bool:
    return bool(re.search("别(急|忙)着", hit.ahead) or any(hit.start - len(hit.near) <= found.start() < hit.start for found in _NOT.finditer(hit.words)) or _CANNOT.search(hit.rest) or (not hit.pausing and _NOT_AFTER.search(hit.rest)) or (re.search("(?<!要)不$", hit.ahead) and hit.words[hit.start] != "急"))


def _is_remark(hit: Hit) -> bool:
    return bool(_HABIT.search(hit.words) or _NO_USE.search(f"{hit.words[hit.start:]}，{hit.piece.after}") or (re.match("一(次|回)(?!吧|啊|呀|再).{2,}", hit.rest) and not re.search("[再先多给]", hit.near)) or (not hit.dated and _REMARK.search(hit.rest)) or _TIRED.search(hit.rest) or _KIND.search(hit.rest) or (hit.final and re.match("(这|那)个?[栏格]", hit.rest)) or (_NOUN.search(hit.rest) and not (hit.final and hit.rest.startswith("了") and _told_to(hit))))  # “给我验收了冯示例那件”


def _is_unclear(hit: Hit) -> bool:
    if hit.final and _was_done(hit) and not _told_to(hit):
        return True  # “打样验收通过了”“给他过了”：说的多半是已经通过
    if not hit.final and not _ORDERS.search(hit.words) and (_TOPIC.search(hit.rest) or (hit.end - hit.start == 1 and not _LIKE_AN_ORDER.search(f"{hit.near}|{hit.rest}"))):
        return True
    return bool(_BARE.match(hit.rest) and not _PERFORMS.search(hit.words[:hit.end]) and not (hit.final and _told_to(hit))) or (not _crisp(hit) if hit.final else _strays(hit))


def _strays(hit: Hit) -> bool:
    """前后还有别的意思：“王示例最怕活被退回来”。派工作说的是要他做什么，后面随便写。"""
    near = hit.near.removesuffix("不") if hit.words[hit.start] == "急" else hit.near
    return any(_wanders(_core(part), hit.blames) for part in ((near,) if hit.dated else (near, hit.rest)))


def _wanders(text: str, blames: bool) -> bool:
    text = _ALOUD.sub("", _CODES.sub("", text))
    return bool(_STRAY.search(_FAULTS.sub("", text) if blames else text))


def _crisp(hit: Hit) -> bool:
    """干脆的吩咐：“圆管那项验收通过吧、Alpenhof 那组放行、待审核的都通过”。"""
    if _VERDICT.fullmatch(hit.words[hit.start:hit.end]) and not hit.ahead.endswith("算"):
        return False
    if any(map(_undoes, hit.piece.after.split("，"))) or (re.match(f"({_NUMBER})+(个|项|件|条|封|组|家)", hit.rest) and not re.search("吧$|先|再|我要", hit.words)):
        return False  # “把那封放行，是前天的事了”“发出去四封”
    ahead, rest = (_CODES.sub("", _core(_SUMS.sub("清单", _YET_TO_DO.sub("", part)))) for part in (hit.near, hit.rest))
    after = _spells(rest, (_DONE_WITH, MANY), (_WHICH, ONCE), (_SOFTENED, MANY)) or bool(re.fullmatch(_SEND_THEM, rest))
    if _spells(ahead, (_LEAD_IN, MANY), (rf"({_ASKED_WITH}){_ANY}{{0,18}}", MUST)):
        return after or bool(re.fullmatch(rf"(一下|掉|了)?{_ANY}{{0,14}}", rest))
    return after and _spells(ahead, (_FILLER, MANY), (rf"{_THINGS}|{_WORK}{{1,18}}", ONCE), (_THINGS, ONCE), (_FILLER, MANY)) and not _SET_FOR.search(hit.near) and not re.search("[能待等再]$", hit.near)  # “闭着眼都能通过”“待发送”


def _undoes(later: str) -> bool:
    """吩咐后面跟的这一小句把它收回去了：说是以前的事、加了条件、说到时候再办、说不要了、说会坏事。别的话（“记一下”“写得可以”）不影响。"""
    return bool(_LOOKS_BACK.search(later) or _IF.search(_IF_POLITE.sub("", later)) or _NOT_YET.search(later) or re.search("就(麻烦|糟|完|惨|坏|白|出事)", later))


def _spells(text: str, *steps: tuple[str, str]) -> bool:
    """这几个字能不能按 ``steps`` 一段接一段拼出来。写成一整条正则会反复回头，三十个字就能卡住，所以一步步往前推。"""
    if len(text) > SHORT:
        return False
    reached = {0}
    for pattern, how in steps:
        part, passed = re.compile(pattern, re.I), set() if how == MUST else set(reached)
        edge = reached
        while edge:
            edge = {end for start in edge for end in range(start + 1, len(text) + 1) if part.fullmatch(text, start, end)} - passed
            passed |= edge
            if how != MANY:
                break
        reached = passed
    return len(text) in reached


# 按先后看，说出来的是第一个对上的：好照着反问他
_REASONS: tuple[tuple[str, Callable[[Hit], bool]], ...] = (
    ("在问", _is_question), ("在说如果", _is_if), ("在转述别人的话", _is_told), ("在说以前", _is_past), ("在说以后", _is_later), ("说不要", _is_not), ("在评论", _is_remark), ("分不清是不是现在要办", _is_unclear))
_THIS_ONE = re.compile("^(这|那)(家|条|件|个|几)|(打|画|划).{0,2}叉")
_IN_PASSING = {"在评论", "分不清是不是现在要办"}


def why_not(text: str, wants: re.Pattern, *, dated: bool = False, final: bool = False, blames: bool = False) -> str | None:
    """叫它现在办的，返回空；不是的，返回像在做什么。没有提到这件事的返回 None。"""
    found = pieces(text)
    hits = [Hit(piece, start, end, dated, final, blames, bool(wants.search("别做"))) for piece in found for start, end in _spans(wants, piece.text)]
    if not hits:
        return None
    if final and any(map(questions, found)):
        return "在问"
    if any(_UNSURE.search(piece.text) or _HOLD_ON.search(piece.text) for piece in found):
        return "还没拿定主意"
    if any(_IRONY.search(piece.text) for piece in found):
        return "不赞成"
    reasons = [_REASONS[-1][0] if len(hit.words) > LONG else next((label for label, matches in _REASONS if matches(hit)), "") for hit in hits]
    if any(not reason and (_ORDERS.search(hit.words) or "在问" not in reasons) for hit, reason in zip(hits, reasons)):
        if _wavers_after(found, [hit for hit, reason in zip(hits, reasons) if not reason], final):
            return "还没拿定主意"
        return ""  # 前面刚问过这件事的，后面要真有吩咐的样子：“又搜新的？手上三百家都没人跟”
    return next(reason for reason in reasons if reason)


def _wavers_after(found: list[Piece], hits: list[Hit], final: bool) -> bool:
    """吩咐说完，后面又有一小句在犹豫。犹豫完又吩咐了一遍的（“我想想……还是停了吧”）看最后那遍；改不回来的不管，犹豫过就算。

    用空格代替逗号的，断开以后那一截也看。
    """
    last, wavers = hits[0 if final else -1], _WAVERS_FINAL if final else _WAVERS
    later = [piece.text for piece in found[next(index for index, piece in enumerate(found) if piece is last.piece) + 1:]]
    later += [last.words[at:] for at in last.piece.breaks if at >= last.end]
    return any(wavers.search(text) for text in later)


def said_after(text: str, wants: re.Pattern, *, dated: bool = False, final: bool = False, blames: bool = False) -> list[str]:
    """第一处吩咐说完以后还跟着的每一小句，原样；用空格断开的、并进前一小句的反问（“……，没问题吧”）也算。没有吩咐的返回空。"""
    found = pieces(text)
    for index, piece in enumerate(found):
        for start, end in _spans(wants, piece.text):
            hit = Hit(piece, start, end, dated, final, blames)
            if len(hit.words) <= LONG and not any(matches(hit) for _, matches in _REASONS):
                glued = accumulate(len(plain(clause)) for clause in CLAUSE.split(piece.raw))
                breaks = sorted({at for at in piece.breaks if at >= end} | {at for at in glued if start < at < len(hit.words)})
                return [hit.words[at:until] for at, until in zip(breaks, [*breaks[1:], len(hit.words)])] + [later.raw for later in found[index + 1:]]
    return []


def said_before(text: str, wants: re.Pattern, *, dated: bool = False, final: bool = False, blames: bool = False) -> list[str]:
    """第一处吩咐前面的每一小句，原样；同一小句里用空格断开的也算。没有吩咐的返回空。"""
    found = pieces(text)
    for index, piece in enumerate(found):
        for start, end in _spans(wants, piece.text):
            hit = Hit(piece, start, end, dated, final, blames)
            if len(hit.words) <= LONG and not any(matches(hit) for _, matches in _REASONS):
                glued = accumulate(len(plain(clause)) for clause in CLAUSE.split(piece.raw))
                edges = [0, *sorted({at for at in (*piece.breaks, *glued) if 0 < at <= start})]
                return [earlier.raw for earlier in found[:index]] + [hit.words[at:until] for at, until in zip(edges, edges[1:])]
    return []


def _spans(wants: re.Pattern, text: str) -> list[tuple[int, int]]:
    """紧挨着的并成一段：“验收通过”是一个词。"""
    spans: list[tuple[int, int]] = []
    for match in wants.finditer(text):
        if match.end() == match.start():
            continue
        if spans and spans[-1][1] == match.start():
            spans[-1] = (spans[-1][0], match.end())
        else:
            spans.append(match.span())
    return spans


def requests(text: str, wants: re.Pattern, unless: re.Pattern | None, *, dated: bool = False, final: bool = False, blames: bool = False) -> bool:
    """有一小句是明说现在要办的。"""
    if unless is not None and unless.search(plain(text)):
        return False
    return why_not(text, wants, dated=dated, final=final, blames=blames) == ""


# “我去车间看看、我拿笔算算”：他说自己要去做什么，不是叫它办；“撤了刚才那句”是收回
_MYSELF = re.compile("^(那|行|好|算了|嗯|先|哦)*我(自己|这边|先|再|现在|待会儿?|等会儿?|等下|一会儿?|马上|直接|还是)*(去|拿|用|打个?|查|看(?!行|可以|还是)|问|算|跑|找|写|弄|来(弄|处理|搞|跟|盯)|(得|要)?先?(接|吃|喝|开会|歇|休息|忙|收拾|送|陪|抽|洗|签|出门|出去)|再?对|下去|过去|回去|上去|出去|联系|处理|搞定|跟他|跟她|给他打|给她打)")
_TAKE_BACK = re.compile("撤(了|回|掉|销)?(刚才|刚刚|上一?句|那句|前面)|(刚才|刚刚|上一?句|前面)(那句|那条|说的|的)?.{0,4}(不算|作废|撤|收回|当没)|当我没(说|讲)|^我?(说|发|打)错了$|收回(刚才|那)")


def about_himself(text: str) -> bool:
    """他说自己要去做什么。"""
    return any(_MYSELF.search(piece.text) for piece in pieces(text))


def takes_back(text: str) -> bool:
    return bool(_TAKE_BACK.search(plain(text)))


_HOLD_ON = re.compile("^(晚点|回头|明天|下周|改天)(吧|再说|弄|看)|^(等一?下|等会儿?|等等|慢着|且慢|先等等?|哦)|看错了|没事了|弄错了")
_ASIDE = re.compile("^(唉|哎|诶|咦|哦|对了|说起来|话说|等一?下|等会儿?|等等|慢着|且慢|先等等?|先放|不.{1,2}了)|看错了|没事了|弄错了")
_ORDINAL = "第[一二三四五六七八九十\\d]+(个|项|件|组|封)?"


def adds_to_it(text: str, *, final: bool = False) -> bool:
    """上一次回答正等他补，这一问是不是在补。改不回来的，只认他说是哪几样。"""
    said = pieces(text)
    if about_himself(text) or takes_back(text) or any(questions(piece) or _ASIDE.search(piece.text) for piece in said):
        return False
    return not final or _spells(_CODES.sub("", plain(text)), (f"{_FILLER}|{_THINGS}|{_ORDINAL}", MANY))


def only_background(quoted: list[Piece], wants: re.Pattern, reason: str, *, blames: bool = False) -> bool:
    """那个词只在背景那半句里带到，指出来的是另外半句，而且那半句有吩咐的样子：“椅架得喷，帮我开个单”“产品不对口，这家打个叉”。"""
    return bool(reason in _IN_PASSING and quoted and not any(wants.search(piece.text) for piece in quoted) and any(_ORDERS.search(piece.text) or (blames and _THIS_ONE.search(piece.text)) for piece in quoted))


def says_no(piece: Piece) -> bool:
    return bool(_FORBID.search(piece.text))


def wanders(piece: Piece, blames: bool = False) -> bool:
    """这一句里有吩咐里不大会有的字，多半是在说别的。"""
    return _wanders(piece.text, blames)


def off_the_point(text: str) -> bool:
    """整段话是拿不定主意、在说反话、说平时怎样，或者让它等一等。"""
    return any(_UNSURE.search(piece.text) or _IRONY.search(piece.text) or _HABIT.search(piece.text) or _HOLD_ON.search(piece.text) for piece in pieces(text))


def not_asking_for(piece: Piece) -> bool:
    """没有固定说法可对的那一句：只要像在问、说以前、说打算、假设、转述、评论，就不算。"""
    text = _core(piece.text)
    whole = Hit(Piece(piece.raw, text, piece.before, piece.after), len(text), len(text), True, False)
    return bool(asking(text if text != piece.text else piece.raw, looking=True) or questions(piece) or _is_if(whole) or _is_told(whole) or _is_past(whole) or _LATER.search(text) or _THEN.search(text) or _VAGUE.search(text) or _NOT_TODAY.search(text) or _HABIT.search(text)
                or re.search(f"过.{{0,2}}[次回]|因为|由于|听听|被|根本|不(知道|晓得|清楚)|老是|总是|天天|整天|着$|按原来|了.{{0,3}}({_NUMBER})(张|个|家|次|回|遍|封|组|天|件|项|单)|(最|很|太|挺|蛮|特别|越来越).{{1,4}}(的|了)?$", text))

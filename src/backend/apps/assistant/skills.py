"""业务沟通的做法：旧业务助手的场景改成“技能”。平时只给模型看一行名字，用到了才载入做法，员工不用先选。

内容不另抄一份：场景、方法、八大模型都取自 ``outreach.assistant``。激活沉睡客户要填表、出海报，留在原页面，这里只带路。
"""
import re
from dataclasses import dataclass

from rest_framework.exceptions import ValidationError

from apps.outreach.assistant import library, reactivation, service
from apps.outreach.assistant.scenarios import BY_ID, CARDS

from .draft_check import check
from .library_tools import without_prices
from .tool_queries import Found

PERMISSION = "outreach.add_assistantthread"
MOST = 12_000  # 一次最多载入多少字
ONE_METHOD = 3500
FACTS = 4500
SENT_BACK = 2  # 退回几次以后，过不了也给他看
KINDS = {"EMAIL": "邮件", "WHATSAPP": "WhatsApp", "PLATFORM": "平台聊天"}


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    gives: str
    web: bool


SKILLS = {card.id: Skill(card.id, card.label, card.get, BY_ID[card.id].web) for card in CARDS if card.id != reactivation.SCENARIO}

WRITING = """写给客户的话
- 我们的事实只能来自 facts 和资料库里允许对外说的；没有写的不要编，写成“会跟您确认”。同行的情况、方法里的例子都不是我们的事实。
- 用对方国家合适的语言，不确定就用英文。先回应他的问题，再说下一步，结尾只问一件事。像真人写的，不要套话，不要落款。
- 不写价格、折扣、保证。对方问价，就说整理好报价单给他，由业务员自己填。
- 不写“方便寄一款对口样品供您评估吗”；可以说有 2026 年的专利产品，或产品目录和报价表，可以发给他参考。
- 说到配合欧美客户交付：亚马逊客户用 "and coordinate delivery with US/EU Amazon buyers."；连锁商超用 "and coordinate delivery with US/EU chain super-market customers."；不确定就两种都写。
- 背调里的风险、股东、规模和业务员备注，不能写进去，也不要暗示。
- 写好了用 show_draft 放出来，不要把整封信写在回答里；回答只说为什么这么写、下一步做什么、还缺什么。"""


def listed() -> str:
    """给模型看的一行一个。"""
    return "\n".join(f"  {skill.id}：{skill.name}（{skill.gives}）" for skill in SKILLS.values())


def rules(tools=()) -> str:
    writes = "write_letters" in tools
    whom = ("只说写封开发信、给哪几家写开发信，用 write_letters 备好确认卡，写的是标准五封，他审核了才发" if writes
            else "只说写封开发信、给某家写封开发信，用 open_page 带他去“获客客户列表”")
    return f"""业务沟通
- 他要回客户的信、跟进、谈判、催款、找客户、写开发信这类事时，先用 use_skill 载入对应的做法，再照着做。不用问他要哪个场景，你自己选；对得上两个的，选离他眼前这件事最近的。
{listed()}
- 说到某家客户时，先用 lead_detail、lead_mails 看情况和来往邮件，再动手；他贴了原文的，以原文为准。看不到这家的，照他说的做。
- 开发信一律用审定的模板，经人审核才发，你不代写：
  - 说到开发信的底稿、模板、群发、出一版新的，用 open_page 带他去“开发信模板”。
  - {whom}。
  - 问开发信发没发出去、又没点名是哪家的，用 open_page 带他去“开发信发送记录”。
  - 只有他点了名是哪一家客户，又明说模板不合适、要单独写一封，才用 outreach 这种做法：先用 lead_detail 看这家，再写草稿。
- 激活停了很久的老客户，要填表、出海报，一律用 open_page 带他去“获客业务助手”；没点名是哪一家的也带他去，另外只讲怎么做，不放草稿。
- 你发不了信，也不改客户资料。不要说已经发了；请他自己复制去发。"""


def use_skill(actor, args) -> Found:
    skill, about = SKILLS[args["skill"]], args["about"].strip()
    scenario = BY_ID[skill.id]
    parts, loaded = [f"【要做什么】{scenario.prompt}"], []
    methods = library.select(scenario.task, f"{scenario.title} {about}") if scenario.methods else []
    room = MOST - len(WRITING)
    if scenario.deal:
        stages = library.deal_text(scenario.deal, about, scenario.phrases)
        parts.append(stages[:room // 2])
        loaded += [library.deal_ref(stage)["id"] for stage in scenario.deal]
    for row in methods:
        text = library.method_digest(row["id"], ONE_METHOD)
        if sum(map(len, parts)) + len(text) > room:
            break
        parts.append(f"[方法 {row['id']}：{row['title']}]\n{text}")
        loaded.append(row["id"])
    if scenario.task == "inquiry_reply":
        parts.append(f"[询盘回复主指令]\n{library.inquiry_guide()[:max(room - sum(map(len, parts)), 0)]}")
    facts, refs = service.knowledge(f"{scenario.title} {about}", service.KB_ALWAYS + (service.KB_DEAL if scenario.deal else ()))
    more = [f"{row['id']} {row['title']}" for row in methods if row["id"] not in loaded]
    return Found({"skill": skill.name, "loaded": loaded, "how_to": without_prices("\n\n".join(parts))[:room], "writing": WRITING, "facts": without_prices(facts)[:FACTS],
                  "facts_from": [ref["title"] for ref in refs], "more_methods": more,
                  "note": "how_to 是做法，里面的例子、数字、公司名都不是我们的，不能照抄进草稿"
                          + ("" if not skill.web else "；这件事要查网上的公开资料：有 search_web 就用它，没有的直说没有查，写明该怎么查")}, total=1)


def read_method(actor, args) -> Found:
    number = args["id"].strip().upper()
    try:
        row, text = library.method(number), library.method_digest(number)
    except KeyError:
        raise ValidationError(f"没有编号是 {number} 的方法，只能用 use_skill 给过的编号。") from None
    return Found({"id": number, "title": row["title"], "text": without_prices(text), "note": "里面的例子和数字都不是我们的"}, total=1)


_COLD_LETTER = re.compile(r"开发信|开发邮件|开发函|群发|cold\s*(?:e-?)?mail", re.I)
_NO_ANSWER = re.compile(r"(?:没有?人?|无人?|未|不见|不肯|不愿意?|不|从不)(?:再|来|给我们?|有)?(?:回(?:复|信|音|应|过|我们?|他|她)?|来信)")  # “没人回复”不是在回信
_REPLYING = re.compile(r"来信|(?:帮|替)(?:我们?|忙)?回|(?:怎么|如何|该)回(?!复?率)|回(?:他|她|一封)|封回信|收到.{0,10}回[复信]|回[复信]?.{0,8}说")


def _asks_for_a_cold_letter(asked: str) -> bool:
    """这句话是要写开发信，不是回客户的信。拿不准时算要写：顶多先看一下是哪家客户再写。"""
    return bool(_COLD_LETTER.search(asked)) and not _REPLYING.search(_NO_ANSWER.sub("，", asked))


def _knows_whom(actor) -> None:
    """不走模板的开发信只给点了名的一家写：这一问里要先看过这家，不能凭空写一封通用的。不管载入的是哪种做法。"""
    asked = actor.said.words[-1] if actor.said else ""
    alone = any(tool == "use_skill" and used.get("skill") == "outreach" for tool, used in actor.earlier)
    if (alone or _asks_for_a_cold_letter(asked)) and not any(tool in ("lead_detail", "lead_mails") for tool, _ in actor.earlier):
        raise ValidationError("开发信用审定的模板，你不代写通用的。他点了名是哪家、又说模板不合适的，先用 lead_detail 看这家再写；"
                              "没点名的，用 open_page 带他去“开发信模板”（要改底稿、群发）或“获客客户列表”（给客户写）。")


def show_draft(actor, args) -> Found:
    _knows_whom(actor)
    text, subject = args["text"].strip(), args.get("subject", "").strip()
    checked = check(f"{subject}\n{text}")
    if checked.must_fix and not (args.get("final") and actor.refused.count("show_draft") >= SENT_BACK):
        raise ValidationError(f"草稿还没有放出来，先改：{'；'.join(checked.must_fix)}。改好再放一次；退回来两次还过不了，才填 final。")
    look_at = list(checked.look_at)
    if any(tool == "use_skill" and used.get("skill") == "outreach" for tool, used in actor.earlier):
        look_at.insert(0, "这不是审定的模板，发之前自己把关")
    draft = {"kind": KINDS[args["kind"]], "language": args["language"].strip()[:20], "subject": subject, "text": text, "meaning": args.get("meaning", "").strip(),
             "must_fix": list(checked.must_fix), "look_at": look_at}
    return Found({"shown": True, "look_at": draft["look_at"], "still_wrong": draft["must_fix"],
                  "how": "草稿已经放在回答下面，他自己复制去发。不要在回答里再写一遍；look_at 里的几处要提醒他核对。不要说已经发了"},
                 total=1, action={"title": "草稿", "path": "", "now": False, "draft": draft})

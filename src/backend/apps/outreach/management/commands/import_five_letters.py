"""把旧 CRM 的「五封开发信」锁定版（skill_assets/outreach_five_locked_*.json）导成一套开发信模板（草稿）。

只做格式转换，不改原文的意思：
- [Name] → {{contact_name}}，[Brand] → {{brand}}，[xx] → {{sender_name}}；
- 两处「要有证据」的方括号 → {{product_category}} / {{buyer_need}}；
- 结尾的 Best regards, 后面补落款 {{sender_name}} / {{sender_company}}；
- 第 1、2 封补一封「询问版」（找不到证据时发）：只把带证据空的那一句换成不需要证据的说法，其余同标准版。

导入后是草稿：要有人在「获客 → 开发信模板」里看过、审定、启用，才会用来写信。
"""
import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.outreach import templates as template_rules
from apps.outreach.models import LetterVariant, TemplateLetter, TemplateSet

SIMPLE = {"[Name]": "{{contact_name}}", "[Brand]": "{{brand}}", "[xx]": "{{sender_name}}"}
EVIDENCE = {
    "[verified product category or specific SKU]": "{{product_category}}",
    "[specific concept and verified buyer need]": "{{buyer_need}}",
}
# 询问版：标准版里带证据空的句子 → 不需要证据的句子（我方补写，审定时请确认）。
EXPLORATORY_SENTENCES = {
    "I’m reaching out because {{brand}} offers {{product_category}}.":
        "I’m reaching out to see whether folding outdoor furniture is something {{brand}} carries or plans to add.",
    "For {{brand}}, one direction worth exploring is {{buyer_need}}.":
        "For {{brand}}, one direction worth exploring is a folding-furniture concept built around a specific need of your buyers.",
}
SIGN_OFF = "Best regards,\n{{sender_name}}\n{{sender_company}}"


def convert(text: str) -> str:
    for old, new in {**SIMPLE, **EVIDENCE}.items():
        text = text.replace(old, new)
    return text


def with_sign_off(body: str) -> str:
    body = body.rstrip()
    body = re.sub(r"(?<=[.!?])(?=Best regards,$)", "\n\n", body)  # 原文第 5 封「Hitree.Best regards,」少了换行
    if not body.endswith("Best regards,"):
        raise CommandError("原文结尾不是 Best regards,，格式和预期不同，请先人工看一下。")
    return body[: -len("Best regards,")] + SIGN_OFF


def build_letters(data: dict) -> list[dict]:
    letters = []
    for step, item in enumerate(data["emails"], start=1):
        subject, body = convert(item["subject"]), with_sign_off(convert(item["body"]))
        leftover = template_rules.LEGACY_BRACKET_RE.findall(f"{subject}\n{body}")
        if leftover:
            raise CommandError(f"第 {step} 封还有不认识的方括号：{', '.join(leftover)}")
        emphasis = [sentence for sentence in item.get("emphasis_en", []) if sentence in body]
        letters.append({"step_number": step, "variant": LetterVariant.STANDARD, "subject": subject, "body": body,
                        "emphasis": emphasis})
        needs = set(template_rules.placeholders_in(subject + body)) & template_rules.EVIDENCE_PLACEHOLDERS
        if needs:
            exploratory = body
            for old, new in EXPLORATORY_SENTENCES.items():
                exploratory = exploratory.replace(old, new)
            if set(template_rules.placeholders_in(subject + exploratory)) & template_rules.EVIDENCE_PLACEHOLDERS:
                raise CommandError(f"第 {step} 封的询问版还有需要证据的空，原文可能变了。")
            letters.append({"step_number": step, "variant": LetterVariant.EXPLORATORY, "subject": subject,
                            "body": exploratory, "emphasis": [s for s in emphasis if s in exploratory]})
    return letters


class Command(BaseCommand):
    help = "把旧 CRM 的五封开发信（JSON）导成一套开发信模板草稿。"

    def add_arguments(self, parser):
        parser.add_argument("file", help="outreach_five_locked_*.json 的路径")
        parser.add_argument("--template-version", default="", help="模板版本号，默认 hitree-<原文版本日期>")

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["file"])
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CommandError(f"读不了 {path}：{exc}") from exc
        source_version = str(data.get("version", ""))
        version = options["template_version"] or "hitree-" + (re.sub(r"\D", "", source_version) or "import")
        if TemplateSet.objects.filter(version=version).exists():
            raise CommandError(f"模板版本 {version} 已存在，没有重复导入。")
        offsets = data.get("day_offsets")
        if len(data.get("emails", [])) != len(offsets or []):
            raise CommandError("封数和发送间隔对不上。")
        template_set = TemplateSet.objects.create(
            version=version, name=f"五封开发信（{source_version}）", day_offsets=offsets,
            notes=(f"从旧 CRM 导入：{data.get('source', '')}（{source_version}，sha256 {str(data.get('source_sha256', ''))[:12]}）。"
                   "第 1、2 封的询问版是导入时补写的，审定时请确认。"),
        )
        for letter in build_letters(data):
            TemplateLetter.objects.create(template_set=template_set, language_code="en", **letter)
        issues = template_rules.check_template_set(template_set)
        if template_rules.has_errors(issues):
            raise CommandError("模板检查不通过：" + "；".join(i.message for i in issues if i.level == "error"))
        warnings = [i.message for i in issues if i.level == "warning"]
        self.stdout.write(f"已导入 {version}：{template_set.letters.count()} 封（草稿，未审定、未启用）。"
                          + (f" 提醒：{'；'.join(warnings)}" if warnings else ""))

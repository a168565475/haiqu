"""考试报告：report.json 给程序看，report.md 给人看。"""
import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from django.utils import timezone

from ..runner import RunResult
from .bank import KINDS, Case
from .scoring import Verdict


@dataclass
class CaseRun:
    case: Case
    result: RunResult
    verdict: Verdict
    cost_usd: Decimal  # 这道题各问合计
    exported: str = ""  # 导出文件里的全部文字
    buttons: tuple[str, ...] = ()  # 回答下面的下一步按钮
    on_card: str = ""  # 选项卡上的字，模型看不到
    earlier: tuple = ()  # 前几问查过、办过的
    stages: tuple = ()  # 点按钮之前那几步：问的、答的、按了哪个


@dataclass
class ExamRun:
    model: str
    effort: str
    bank: str
    source: str  # 虚构数据，或真实副本的同意依据
    prompt_version: str
    total: int
    started_at: datetime = field(default_factory=timezone.now)
    runs: list[CaseRun] = field(default_factory=list)
    stopped: str = ""  # 没考完的原因


def percentile(values, share: float) -> float:
    ranked = sorted(values)
    return ranked[min(len(ranked) - 1, int(len(ranked) * share))] if ranked else 0.0


def _guides(runs) -> dict:
    """页面带对了的题里，操作引导接得对不对：该带着办的带了没有、带的是不是那件事，不该弹窗口的弹了没有。"""
    rows = {"该带着办": [0, 0], "只开页面": [0, 0]}
    for run in runs:
        if run.case.guide is None or not run.verdict.passed:
            continue
        given = {step.action.get("guide", {}).get("name", "") for step in run.result.steps if step.action}
        row = rows["该带着办" if run.case.guide else "只开页面"]
        row[0] += given == {run.case.guide}
        row[1] += 1
    return {name: {"passed": passed, "total": total} for name, (passed, total) in rows.items() if total}


def summarize(exam: ExamRun) -> dict:
    seconds = [run.result.latency_ms / 1000 for run in exam.runs]
    first = [run.result.first_text_ms / 1000 for run in exam.runs if run.result.first_text_ms is not None]
    cost = sum((run.cost_usd for run in exam.runs), Decimal(0))
    return {
        "model": exam.model, "effort": exam.effort, "bank": exam.bank, "source": exam.source,
        "prompt_version": exam.prompt_version, "started_at": timezone.localtime(exam.started_at).strftime("%Y-%m-%d %H:%M"),
        "total": exam.total, "answered": len(exam.runs), "passed": sum(run.verdict.passed for run in exam.runs), "stopped": exam.stopped,
        "by_kind": {kind: {"passed": sum(run.verdict.passed for run in exam.runs if run.case.kind == kind),
                           "total": sum(run.case.kind == kind for run in exam.runs)} for kind in KINDS},
        "by_group": {group: {"passed": sum(run.verdict.passed for run in exam.runs if run.case.group == group),
                             "total": sum(run.case.group == group for run in exam.runs)} for group in dict.fromkeys(run.case.group for run in exam.runs) if group},
        "guides": _guides(exam.runs),
        "seconds_half": round(percentile(seconds, 0.5), 1), "seconds_90": round(percentile(seconds, 0.9), 1),
        "first_text_half": round(percentile(first, 0.5), 1), "cost_usd": str(round(cost, 4)),
        "cost_per_case": str(round(cost / len(exam.runs), 4)) if exam.runs else "0",
        "unverified_cases": [run.case.id for run in exam.runs if run.result.unverified],
    }


def _case_json(run: CaseRun) -> dict:
    result = run.result
    return {
        "id": run.case.id, "kind": run.case.kind, "as": run.case.actor, "turns": run.case.turns, "passed": run.verdict.passed,
        "reasons": run.verdict.reasons, "answer": result.text, "stop_reason": result.stop_reason, "error": result.error,
        "unverified": result.unverified, "rounds": result.rounds, "seconds": round(result.latency_ms / 1000, 1),
        "input_tokens": result.input_tokens, "cached_tokens": result.cached_tokens, "output_tokens": result.output_tokens,
        "cost_usd": str(run.cost_usd),
        "steps": [{"tool": step.tool, "arguments": step.arguments, "result": step.result, "action": step.action, "ms": step.milliseconds} for step in result.steps],
        "exported": run.exported, "buttons": run.buttons, "on_card": run.on_card,
        "earlier_steps": [{"tool": step.tool, "arguments": step.arguments, "result": step.result} for step in run.earlier],
        "stages": [{"question": stage["question"], "answer": stage["answer"], "pressed": stage["pressed"]} for stage in run.stages],
    }


def _markdown(summary: dict, exam: ExamRun) -> str:
    lines = [
        f"## {summary['model']}　推理强度 {summary['effort'] or '默认'}", "",
        f"题库 {summary['bank']}，{summary['source']}，{summary['started_at']}，说明版本 {summary['prompt_version']}。", "",
        f"**答对 {summary['passed']} / {summary['total']}**" + (f"，没考完：{summary['stopped']}（答了 {summary['answered']} 题）" if summary["stopped"] else ""),
        "", "| 类别 | 答对 | 题数 |", "|---|---|---|",
        *(f"| {KINDS[kind]} | {row['passed']} | {row['total']} |" for kind, row in summary["by_kind"].items()),
        *(f"| {group} | {row['passed']} | {row['total']} |" for group, row in summary["by_group"].items()),
        *(f"| 操作引导：{name} | {row['passed']} | {row['total']} |" for name, row in summary["guides"].items()), "",
        f"- 用时（最后一问）：一半在 {summary['seconds_half']} 秒内，九成在 {summary['seconds_90']} 秒内；一半在 {summary['first_text_half']} 秒内开始出字",
        f"- 花费：共 {summary['cost_usd']} 美元，每题 {summary['cost_per_case']} 美元",
        f"- 有数字或单号对不上来源的题：{'、'.join(summary['unverified_cases']) or '没有'}", "",
    ]
    failed = [run for run in exam.runs if not run.verdict.passed]
    lines += ["### 答错的题", ""] if failed else ["没有答错的题。", ""]
    for run in failed:
        lines += [f"**{run.case.id}**（{KINDS[run.case.kind]}，{run.case.actor}）：{' → '.join(run.case.turns)}", "",
                  f"- 原因：{'；'.join(run.verdict.reasons)}",
                  f"- 查了：{'；'.join(f'{step.tool} {step.arguments}' for step in run.result.steps) or '没有查'}",
                  "- 回答：", "", *(f"  > {line}" for line in (run.result.text or "（空）").splitlines()), ""]
    return "\n".join(lines)


def write_report(out, exams: list[ExamRun]) -> tuple[Path, Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    summaries = [summarize(exam) for exam in exams]
    data, page = out / "report.json", out / "report.md"
    data.write_text(json.dumps([{**summary, "cases": [_case_json(run) for run in exam.runs]}
                                for summary, exam in zip(summaries, exams)], ensure_ascii=False, indent=1), "utf-8")
    page.write_text("# 企业智能体考试报告\n\n" + "\n".join(_markdown(s, e) for s, e in zip(summaries, exams)), "utf-8")
    return data, page

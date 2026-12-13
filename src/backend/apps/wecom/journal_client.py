"""企业微信汇报。只查询提交日和模板周期，原始响应不写库。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from django.views.decorators.debug import sensitive_variables

from .client import WeComClient, WeComError, _check_result, _valid_text


SHANGHAI = ZoneInfo("Asia/Shanghai")


def invalid_source():
    return WeComError("JOURNAL_INVALID", "企业微信返回的汇报数据不完整，请重新读取。")


def period(date):
    start = int(datetime.combine(date, time.min, SHANGHAI).timestamp())
    return {"starttime": start, "endtime": start + 86400 - 1}


def objects(rows):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise invalid_source()
    return rows


def member_id(member):
    if not isinstance(member, dict) or not _valid_text(member.get("userid"), 64):
        raise invalid_source()
    return member["userid"]


class JournalText(HTMLParser):
    """特殊的「汇报」模板只提供富文本。浏览器仅接收纯文本。"""
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def label(values):
    texts = objects(values)
    return next((item["text"] for item in texts if item.get("lang") == "zh_CN" and item.get("text")),
                texts[0].get("text", "") if texts else "")


def field_value(control, value):
    if control in ("Text", "Textarea", "Number", "Money"):
        return value.get({"Number": "new_number", "Money": "new_money"}.get(control, "text"), "")
    if control == "Selector":
        options = objects(value.get("selector", {}).get("options", []))
        return "、".join(label(item.get("value", [])) for item in options)
    if control == "Table":
        return "\n".join("　".join(f"{col['title']}：{col['text']}" for col in fields(row.get("list", [])))
                         for row in objects(value.get("children", [])))
    if control == "Date" and value.get("date"):
        date = value["date"]
        stamp = int(date["s_timestamp"])
        if date["type"] == "minute":
            return f"{stamp // 3600:02}:{stamp % 3600 // 60:02}"
        fmt = {"month": "%Y-%m", "day": "%Y-%m-%d"}.get(date["type"], "%Y-%m-%d %H:%M")
        return datetime.fromtimestamp(stamp, SHANGHAI).strftime(fmt)
    if control == "DateRange" and value.get("date_range"):
        dates = value["date_range"]
        return " 至 ".join(datetime.fromtimestamp(int(dates[key]), SHANGHAI).strftime("%Y-%m-%d %H:%M")
                          for key in ("new_begin", "new_end"))
    if control == "Location":
        return value.get("location", {}).get("address", "")
    if control == "Formula":
        return value.get("formula", {}).get("value", "")
    if control in ("File", "WedriveFile", "Doc"):
        key = {"File": "files", "WedriveFile": "wedrive_files", "Doc": "docs"}[control]
        count = len(objects(value.get(key, [])))
        return f"{count} 个附件，请在企业微信中查看" if count else ""
    if control in ("Date", "DateRange"):
        return ""
    return "请在企业微信中查看此项"


def fields(contents):
    result = []
    for field in objects(contents):
        if field.get("control") == "Tips":
            continue
        try:
            title = label(field.get("title", []))
            text = field_value(field["control"], field.get("value") or {})
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError, OSError):
            raise invalid_source() from None
        if not isinstance(title, str) or not isinstance(text, (str, float, int)):
            raise invalid_source()
        result.append({"title": title or "未命名字段", "text": str(text)})
    return result


def content(info):
    if info.get("sys_journal_data"):
        if not isinstance(info["sys_journal_data"], str):
            raise invalid_source()
        parser = JournalText()
        parser.feed(info["sys_journal_data"])
        parser.close()
        return [{"title": "汇报内容", "text": "".join(parser.parts).strip()}]
    form = info.get("apply_data")
    if not isinstance(form, dict):
        raise invalid_source()
    return fields(form.get("contents"))


class WorkJournalClient(WeComClient):
    @sensitive_variables()
    def read(self, endpoint, payload):
        result = self._post_read("oa/journal/" + endpoint, payload)
        if result["errcode"] == 301065:
            raise WeComError("JOURNAL_PERMISSION", "企业微信未授权此应用读取汇报，请联系管理员检查「汇报 → API」。")
        _check_result(result)
        return result

    @sensitive_variables()
    def records(self, date, cursor):
        window = period(date)
        page = self.read("get_record_list", {**window, "cursor": cursor, "limit": 20})
        ids = page.get("journaluuid_list")
        if not isinstance(ids, list) or len(ids) > 20 or not all(_valid_text(item, 256) for item in ids):
            raise invalid_source()
        if page.get("endflag") not in (0, 1):
            raise invalid_source()
        next_cursor = None
        if not page["endflag"]:
            next_cursor = page.get("next_cursor")
            if type(next_cursor) is not int or not cursor < next_cursor < 2 ** 32:
                raise invalid_source()

        @sensitive_variables()
        def detail(record_id):
            info = self.read("get_record_detail", {"journaluuid": record_id}).get("info")
            if (not isinstance(info, dict) or info.get("journal_uuid") != record_id
                    or type(info.get("report_time")) is not int
                    or not window["starttime"] <= info["report_time"] <= window["endtime"]
                    or (info.get("template_id") not in (None, "") and not _valid_text(info["template_id"], 256))
                    or not _valid_text(info.get("template_name"), 1024)):
                raise invalid_source()
            return {"id": record_id, "submitted_at": info["report_time"], "user_id": member_id(info.get("submitter")),
                    "template": info["template_name"], "template_id": info.get("template_id") or "",
                    "fields": content(info)}

        # 列表只给单号；按小批次并行读取详情，员工绑定在主线程统一查询。
        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(pool.map(detail, dict.fromkeys(ids))), next_cursor

    @sensitive_variables()
    def statistics(self, date, template_id):
        response = self.read("get_stat_list", {**period(date), "template_id": template_id})
        result = []
        for cycle in objects(response.get("stat_list")):
            start, end = cycle.get("cycle_begin_time"), cycle.get("cycle_end_time")
            if (cycle.get("template_id") != template_id or type(start) is not int or type(end) is not int
                    or not 0 < start < end < 2 ** 32):
                raise invalid_source()
            submitted, late = [], []
            for row in objects(cycle.get("report_list")):
                person = member_id(row.get("user"))
                submitted.append(person)
                items = objects(row.get("itemlist"))
                if not items or any(item.get("flag") not in (0, 1) for item in items):
                    raise invalid_source()
                if any(item["flag"] for item in items):
                    late.append(person)
            missing = [member_id(row.get("user")) for row in objects(cycle.get("unreport_list"))]
            result.append({"start": start, "end": end, "submitted": submitted, "late": late, "missing": missing})
        return result

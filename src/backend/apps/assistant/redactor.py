"""发给模型前的统一出口：客户名换成“客户#1”这样的代号，手机号、邮箱、证件号遮掉；显示时再换回来。

认不出的情况要告诉客户：打错字、档案里没有的简称、只有一个字的中文名和纯数字的名字，写在句子里会原样发出。
"""
import re
from collections.abc import Iterable, Mapping

# 从全称去掉这些后缀，得到常见的简短写法。
_COMPANY_SUFFIX = re.compile(
    r"(?:[\s,，.]*(?:股份有限公司|有限责任公司|有限公司|集团公司|集团|公司"
    r"|co\.?,?\s*ltd\.?|company|corporation|corp\.?|limited|ltd\.?|llc|inc\.?|gmbh(?:\s*&\s*co\.?\s*kg)?|s\.?\s?r\.?\s?l\.?"
    r"|s\.?p\.?a\.?|s\.?a\.?|b\.?v\.?|a/s|ag|oy|ab|pty\.?))+\s*$", re.IGNORECASE)
_CONTACTS = (
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "[邮箱]"),
    (re.compile(r"(?<![0-9A-Za-z])\d{17}[0-9Xx](?![0-9A-Za-z])"), "[证件号]"),
    (re.compile(r"(?<![0-9A-Za-z-])1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?![0-9A-Za-z-])"), "[电话]"),
    (re.compile(r"(?<![0-9A-Za-z-])0\d{2,3}[\s-]?[2-9]\d{6,7}(?![0-9A-Za-z-])"), "[电话]"),
    (re.compile(r"(?<![0-9A-Za-z])\+\d{1,3}[\s-]?\(?\d[\d\s()-]{6,}\d"), "[电话]"),
)
_CODE = re.compile(r"客户\s*#\s*(\d+)")
_MIN_LENGTH, _MIN_DERIVED = 2, 4
_LOOSE = 6  # 英文名这么长就不要求前后隔开：PO 号里常把客户名和数字、字母连着写
_CUSTOMER_FIELD = "customer"  # 这个字段整个就是客户名，再短也要换


def _lower(text: str) -> str:
    # 逐字转小写并保持长度不变，位置才能和原文对上。
    return "".join(low if len(low := char.lower()) == 1 else char for char in text)


class Redactor:
    """``customers`` 是（客户标识，这个客户的各种写法）；第一种写法用来显示。

    ``codes`` 是会话里已经分配过的代号（客户标识 → 编号），传回来才能保证隔天接着聊时代号不变。
    """

    def __init__(self, customers: Iterable[tuple[str, tuple[str, ...]]] = (), codes: Mapping[str, int] | None = None):
        self.codes: dict[str, int] = dict(codes or {})
        self._display: dict[str, str] = {}
        self._index: dict[str, list[tuple[str, str]]] = {}
        self._exact: dict[str, str] = {}
        seen = set()
        for key, names in customers:
            names = [name.strip() for name in names if name and name.strip()]
            if not names:
                continue
            self._display[key] = names[0]
            for name in names:
                self._exact.setdefault(_lower(name), key)
            derived = [_COMPANY_SUFFIX.sub("", name).strip() for name in names]
            for name in [*names, *(short for short, full in zip(derived, names) if short != full and len(short) >= _MIN_DERIVED)]:
                low = _lower(name)
                if len(low) < _MIN_LENGTH or low.isdigit() or low in seen:
                    continue
                seen.add(low)
                self._index.setdefault(low[:2], []).append((low, key))
        for entries in self._index.values():
            entries.sort(key=lambda entry: -len(entry[0]))
        self._keys = {number: key for key, number in self.codes.items()}

    @classmethod
    def from_database(cls, codes: Mapping[str, int] | None = None) -> "Redactor":
        from apps.customers.models import CustomerAccount, CustomerTransactionEntity

        names: dict[str, list[str]] = {}
        for pk, *values in CustomerAccount.objects.order_by("created_at", "pk").values_list(
                "pk", "short_name", "account_name", "english_name"):
            names[str(pk)] = values
        for pk, *values in CustomerTransactionEntity.objects.values_list("customer_account_id", "legal_name", "english_legal_name"):
            names.setdefault(str(pk), []).extend(values)
        return cls(((key, tuple(values)) for key, values in names.items()), codes)

    def mask(self, value):
        if isinstance(value, str):
            return self._mask_text(value)
        if isinstance(value, Mapping):
            return {self.mask(key): self._mask_customer(item) if key == _CUSTOMER_FIELD and isinstance(item, str) else self.mask(item)
                    for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.mask(item) for item in value]
        return value

    def unmask(self, value):
        if isinstance(value, str):
            return _CODE.sub(lambda found: self._display.get(self._keys.get(int(found[1]), ""), found[0]), value)
        if isinstance(value, Mapping):
            return {key: self.unmask(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.unmask(item) for item in value]
        return value

    def _mask_customer(self, name: str) -> str:
        key = self._exact.get(_lower(name.strip()))
        return self._code(key) if key else self._mask_text(name)

    def _mask_text(self, text: str) -> str:
        for pattern, label in _CONTACTS:
            text = pattern.sub(label, text)
        low, pieces, start, position = _lower(text), [], 0, 0
        while position < len(low) - 1:
            found = self._match(low, position)
            if found is None:
                position += 1
                continue
            name, key = found
            pieces += [text[start:position], self._code(key)]
            position = start = position + len(name)
        return "".join([*pieces, text[start:]]) if pieces else text

    def _match(self, low: str, position: int):
        for name, key in self._index.get(low[position:position + 2], ()):
            end = position + len(name)
            if not low.startswith(name, position):
                continue
            before, after = low[position - 1] if position else "", low[end] if end < len(low) else ""
            if name.isascii() and len(name) < _LOOSE:
                # 短英文名：两边不能是字母；只有两三个字的，连数字也不行，免得把型号、规格当成客户。
                blocked = str.isalpha if len(name) > 3 else str.isalnum
                if (before.isascii() and blocked(before)) or (after.isascii() and blocked(after)):
                    continue
            return name, key
        return None

    def _code(self, key: str) -> str:
        if key not in self.codes:
            self.codes[key] = max(self.codes.values(), default=0) + 1
            self._keys[self.codes[key]] = key
        return f"客户#{self.codes[key]}"

"""模型调用接口。

获客模块只通过 ``LLMClient.complete_json`` 调用模型：请求必须带 JSON Schema，
返回值必须是已解析的 dict。具体供应商（DeepSeek、OpenAI、Claude 等）在 M3 实现，
测试一律使用 ``FakeLLMClient``。
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

# 账号没钱了，接口在不同时候给的几种代码。认得出才会自动换下一个 Key，漏一个就会一直报“没有答完”。
QUOTA_CODES = frozenset({"insufficient_quota", "credit_balance_exhausted", "billing_hard_limit_reached"})


@dataclass(frozen=True)
class LLMFile:
    """随问题一起交给模型读的文件：PDF 或图片（聊天截图）。"""

    filename: str
    mime_type: str
    data: bytes

    def data_url(self) -> str:
        import base64

        return f"data:{self.mime_type};base64,{base64.b64encode(self.data).decode('ascii')}"


@dataclass(frozen=True)
class LLMRequest:
    task: str
    system: str
    user: str
    schema: dict[str, Any]
    prompt_version: str
    max_tokens: int = 4000
    files: tuple[LLMFile, ...] = ()


@dataclass(frozen=True)
class LLMResponse:
    data: dict[str, Any]
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0  # 输入里命中缓存的部分（已含在 input_tokens 里），按缓存价计
    latency_ms: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    """模型调用失败。``code`` 用于记录与重试判断，不含密钥或客户数据。"""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class WebSearchOptions:
    """联网搜索（M5-T7）：模型先上网搜，再按 JSON Schema 输出。``raw`` 里返回 search_calls（搜索次数）和 sources（看过的网址）。"""

    blocked_domains: tuple[str, ...] = ()
    country: str = ""
    price_per_call: Decimal | None = None  # 美元 / 次，只用来估算花费
    seconds: float | None = None  # 最多等多久，到了就取消；不填按默认的 10 分钟
    read_first: str = ""  # 对方的官网：给了就先直接读它。OpenAI 自己会打开，用不上


class LLMClient(Protocol):
    def complete_json(self, request: LLMRequest) -> LLMResponse: ...


class WebSearchClient(Protocol):
    def search_json(self, request: LLMRequest, options: WebSearchOptions) -> LLMResponse: ...


def missing_required_keys(schema: dict[str, Any], data: dict[str, Any]) -> list[str]:
    """只检查顶层 required 字段；完整校验在调用方按业务规则进行。"""

    return [key for key in schema.get("required", []) if key not in data]

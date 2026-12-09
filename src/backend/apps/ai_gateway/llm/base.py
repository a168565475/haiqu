"""模型调用接口。

获客模块只通过 ``LLMClient.complete_json`` 调用模型：请求必须带 JSON Schema，
返回值必须是已解析的 dict。具体供应商（DeepSeek、OpenAI、Claude 等）在 M3 实现，
测试一律使用 ``FakeLLMClient``。
"""
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class LLMRequest:
    task: str
    system: str
    user: str
    schema: dict[str, Any]
    prompt_version: str
    max_tokens: int = 4000


@dataclass(frozen=True)
class LLMResponse:
    data: dict[str, Any]
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    """模型调用失败。``code`` 用于记录与重试判断，不含密钥或客户数据。"""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class LLMClient(Protocol):
    def complete_json(self, request: LLMRequest) -> LLMResponse: ...


def missing_required_keys(schema: dict[str, Any], data: dict[str, Any]) -> list[str]:
    """只检查顶层 required 字段；完整校验在调用方按业务规则进行。"""

    return [key for key in schema.get("required", []) if key not in data]

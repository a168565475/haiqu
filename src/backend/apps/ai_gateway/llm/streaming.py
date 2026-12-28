"""流式对话的收发：限时、重试、断线都在这里。请求怎么拼、回答怎么读，由各家的适配器给。"""
import http.client
import json
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .base import LLMError
from .chat import ChatRequest, ChatResponse

RETRY_DELAYS = (1.0, 4.0)
_now = time.monotonic
# 读一条：给出要显示的文字（没有就是空的），答完时给出结果。
Take = Callable[[dict[str, Any]], str | ChatResponse]


def stream(client, request: ChatRequest, *, path: str, payload: dict[str, Any], reader: Callable[[], Take],
           on_text: Callable[[str], None] | None = None) -> ChatResponse:
    """没出文字前遇到临时错误会重试；出过文字就不重试，避免拼出两份回答。``reader`` 每次重试都新建，上一次收到一半的不带过来。"""
    http_request = urllib.request.Request(
        f"{client.base_url}{path}", data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {client.api_key}", "Content-Type": "application/json"},
    )
    started = _now()
    first_text_ms = None
    last_error = LLMError("UNKNOWN")
    for attempt in range(len(RETRY_DELAYS) + 1):
        if attempt:
            client._sleep(RETRY_DELAYS[attempt - 1])
        try:
            left = request.timeout - (_now() - started)
            if left <= 0:
                raise LLMError("TIMEOUT", f"{client.company} 太久没有答完。")
            take = reader()
            with client._open(http_request, timeout=min(client.timeout, left)) as response:
                for line in response:
                    if _now() - started > request.timeout:
                        raise LLMError("TIMEOUT", f"{client.company} 太久没有答完。")
                    if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
                        continue
                    taken = take(json.loads(line[5:]))
                    if isinstance(taken, ChatResponse):
                        return replace(taken, latency_ms=int((_now() - started) * 1000), first_text_ms=first_text_ms)
                    if taken:
                        if first_text_ms is None:
                            first_text_ms = int((_now() - started) * 1000)
                        if on_text:
                            on_text(taken)
            last_error = LLMError("STREAM_INTERRUPTED", f"{client.company} 的回答中途断了。")
        except urllib.error.HTTPError as exc:
            last_error, temporary = client._http_error(exc)
            if not temporary:
                raise last_error from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, http.client.HTTPException) as exc:
            last_error = client._unreachable(exc)
        except ValueError:
            raise LLMError("BAD_RESPONSE", f"{client.company} 返回的内容不是 JSON。") from None
        if first_text_ms is not None:
            raise LLMError("STREAM_INTERRUPTED", f"{client.company} 的回答中途断了。")
    raise last_error

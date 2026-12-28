"""获客可以整块换成 DeepSeek（M11，D43），由他们自己切：不用上网搜的都交给它，要上网搜的只有 OpenAI 能做，照旧走 OpenAI。

型号和思考强度也由他们选（D46），默认是考过的 Flash + 低。拿两批共 24 家假客户考过：填空、发前检查、回信分类两遍都稳；另外三样写错过事实或译错过，能用，但要在业务员审核的地方提醒。
"""
from .llm.base import LLMClient, LLMError, LLMRequest, LLMResponse
from .models import AIModule, AISettings, LLMProvider

# 这些错说明 OpenAI 那边现在用不了，要跟人说清楚为什么换了 DeepSeek 还是搜不了
SEARCH_DOWN = {"NOT_CONFIGURED", "QUOTA_EXCEEDED", "AUTH_FAILED", "KEY_DECRYPT_FAILED"}

# 只在这一份是 DeepSeek 写的时候给业务员看，跟着这一份存，之后换回 OpenAI 也还在
CAUTIONS = {
    "REPLY_DRAFT": "这份是 DeepSeek 写的，试用时出过把起订量、产品细节说错的情况。发之前把数字和产品说法对一遍；不是英文的，请懂的人看过。",
    "SUPER": "这套是 DeepSeek 写的，试用时出过把产品细节说错的情况。通过之前，把信和海报里的数字、材质、配件对着产品规格看一遍。",
    "TRANSLATE": "译文是 DeepSeek 翻的，试用时出过翻错。看不懂就选“发英文版”，或请懂的人看过。",
    "TEMPLATE": "现在用 DeepSeek 翻，试用时出过翻错，审定前请懂的人看过。",
}


def on_deepseek() -> bool:
    return AISettings.load().write_provider == LLMProvider.DEEPSEEK


def config(only_key=None):
    """写信用的 DeepSeek：型号、思考强度照获客自己选的，花费按选的型号算。"""
    from .services import DEEPSEEK_MODELS, deepseek_config

    chosen = AISettings.load()
    model = chosen.write_model if chosen.write_model in DEEPSEEK_MODELS else next(iter(DEEPSEEK_MODELS))  # 以后停用了哪个型号，也不至于整个写不了
    return deepseek_config(AIModule.OUTREACH, model, chosen.write_effort, only_key)


def caution(name: str) -> str:
    """现在写这一样，要不要带提醒；用 OpenAI 时是空的。"""
    return CAUTIONS[name] if on_deepseek() else ""


class WritingClient:
    """不用上网、也没带文件的交给 DeepSeek；要上网搜的、要看 PDF 和图片的它做不了，照旧交给 OpenAI。

    两家的 Key 用到才读，一家没有 Key 不挡另一家。
    """

    def __init__(self, usual, writer):
        self._usual, self._writer = usual, writer

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        if request.files:
            return self._openai("看 PDF 和图片", lambda client: client.complete_json(request))
        return self._writer().complete_json(request)

    def search_json(self, request, options) -> LLMResponse:
        return self._openai("上网搜", lambda client: client.search_json(request, options))

    def _openai(self, what: str, call) -> LLMResponse:
        try:
            client: LLMClient = self._usual()
            return call(client)
        except LLMError as exc:
            if exc.code not in SEARCH_DOWN:
                raise
            raise LLMError(exc.code, f"{what}只有 OpenAI 能做，换成 DeepSeek 也不行。{exc}") from exc

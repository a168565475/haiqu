"""获客用哪家由他们自己在「AI 模型」里选（M11）：写信、检查、翻译这些选一家（D43），上网搜的另选一家（D47）。默认都是 OpenAI。

写信的型号和思考强度也由他们选（D46），默认是考过的 Flash + 低。拿两批共 24 家假客户考过：填空、发前检查、回信分类两遍都稳；
另外三样写错过事实或译错过，能用，但要在业务员审核的地方提醒。上网搜 DeepSeek 只有 Flash 能做。看 PDF 和图片还只接了 OpenAI。
"""
from .llm.base import LLMClient, LLMError, LLMRequest, LLMResponse
from .models import AIModule, AISettings, LLMProvider

# 上网搜官方写明只有 Flash 能用；思考强度单独定，不跟着写信的变，不然写信调高了，搜一次的十几步也跟着变慢变贵
SEARCH_MODEL, SEARCH_EFFORT = "deepseek-flash", "low"
# 这些错说明 OpenAI 那边现在用不了，要跟人说清楚去哪儿换
OPENAI_DOWN = {"NOT_CONFIGURED", "QUOTA_EXCEEDED", "AUTH_FAILED", "KEY_DECRYPT_FAILED"}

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


def searches_on_deepseek() -> bool:
    return AISettings.load().search_provider == LLMProvider.DEEPSEEK


def caution(name: str) -> str:
    """现在写这一样，要不要带提醒；用 OpenAI 时是空的。"""
    return CAUTIONS[name] if on_deepseek() else ""


def search_config(only_key=None):
    """上网搜用的 DeepSeek：型号、思考强度固定，和写信的共用 Key。"""
    from .services import deepseek_config

    return deepseek_config(AIModule.OUTREACH, SEARCH_MODEL, SEARCH_EFFORT, only_key)


class WritingClient:
    """写信的、上网搜的各交给选的那一家；要看 PDF 和图片的只接了 OpenAI。

    两家的 Key 用到才读，一家没有 Key 不挡另一家。``writer``、``searcher`` 不给的就是 OpenAI。
    """

    def __init__(self, usual, writer=None, searcher=None):
        self._usual, self._writer, self._searcher = usual, writer, searcher

    def complete_json(self, request: LLMRequest) -> LLMResponse:
        if request.files:
            return self._openai("看 PDF 和图片只有 OpenAI 能做，换成 DeepSeek 也不行。", lambda client: client.complete_json(request))
        return (self._writer or self._usual)().complete_json(request)

    def search_json(self, request, options) -> LLMResponse:
        if self._searcher:
            return self._searcher().search_json(request, options)
        return self._openai("上网搜现在用的是 OpenAI，可以在「AI 模型」里换成 DeepSeek。", lambda client: client.search_json(request, options))

    def _openai(self, why: str, call) -> LLMResponse:
        try:
            client: LLMClient = self._usual()
            return call(client)
        except LLMError as exc:
            if exc.code not in OPENAI_DOWN:
                raise
            raise LLMError(exc.code, f"{why}{exc}") from exc

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.ai_gateway.llm.base import LLMError, LLMRequest
from apps.ai_gateway.llm.openai import OpenAIClient
from apps.ai_gateway.registry import LoggedLLMClient

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "greeting": {"type": "string"}},
    "required": ["ok", "greeting"],
    "additionalProperties": False,
}


class Command(BaseCommand):
    help = "检查 OpenAI 连通：列出账号可用的模型；配置了型号时再发一句测试（不含任何客户资料）。"

    def add_arguments(self, parser):
        parser.add_argument("--model", default="", help="临时指定型号测试，不改配置")
        parser.add_argument("--list", action="store_true", help="只列出可用模型")

    def handle(self, *args, **options):
        model = options["model"] or settings.OUTREACH_OPENAI_MODEL or "unset"
        try:
            client = OpenAIClient(model=model)
            models = client.list_models()
        except LLMError as exc:
            raise CommandError(f"[{exc.code}] {exc}") from None
        self.stdout.write(f"连接正常，账号可用模型 {len(models)} 个：")
        for name in models:
            self.stdout.write(f"  {name}")
        if options["list"] or model == "unset":
            if model == "unset":
                self.stdout.write("还没有配置 OUTREACH_OPENAI_MODEL；挑一个上面的型号，用 --model 试一下。")
            return
        request = LLMRequest(task="connection_check", system="You are a connectivity test. Reply in JSON.",
                             user="Say hello in one short sentence.", schema=SCHEMA, prompt_version="check-1", max_tokens=200)
        try:
            response = LoggedLLMClient(client, "openai").complete_json(request)
        except LLMError as exc:
            raise CommandError(f"[{exc.code}] {exc}") from None
        self.stdout.write(f"测试调用成功：模型 {response.model}，耗时 {response.latency_ms} 毫秒，"
                          f"用量 输入 {response.input_tokens} / 输出 {response.output_tokens} tokens，回答：{response.data['greeting']}")

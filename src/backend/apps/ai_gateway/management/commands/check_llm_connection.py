from django.core.management.base import BaseCommand, CommandError

from apps.ai_gateway.services import test_connection


class Command(BaseCommand):
    help = "检查 OpenAI 连通（与「AI 模型设置」页面的「测试连接」按钮相同）：列出可用型号，已选型号时发一句不含客户资料的测试。"

    def handle(self, *args, **options):
        result = test_connection()
        if result["models"]:
            self.stdout.write(f"账号可用模型 {len(result['models'])} 个：{', '.join(result['models'])}")
        if not result["ok"]:
            raise CommandError(f"[{result['error_code']}] {result['error']}")
        self.stdout.write(f"测试调用成功：模型 {result['model']}，耗时 {result['latency_ms']} 毫秒，"
                          f"用量 输入 {result['input_tokens']} / 输出 {result['output_tokens']} tokens，回答：{result['reply']}")

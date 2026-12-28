"""ai_gateway 数据表：模型设置（页面上填，Key 加密存）；模型调用记录（只记用量和结果，不存提示词和客户资料）。"""
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel


class LLMCallLog(TimeStampedModel):
    provider = models.CharField(max_length=30)
    model = models.CharField(max_length=100, blank=True)
    task = models.CharField(max_length=100)
    prompt_version = models.CharField(max_length=50, blank=True)
    succeeded = models.BooleanField(default=False)
    error_code = models.CharField(max_length=50, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cached_tokens = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    api_key = models.ForeignKey("AIKey", null=True, blank=True, on_delete=models.SET_NULL, related_name="calls")
    # 按调用时「AI 模型设置」里填的单价估算（美元）；没填单价时为空。
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    # 联网搜索次数（M5-T7，按次计费）；普通调用为 0。
    search_calls = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "outreach_llm_call_log"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["created_at"], name="outreach_llm_call_time_idx")]

    def __str__(self):
        return f"{self.task} {self.model} {'OK' if self.succeeded else self.error_code}"


class LLMProvider(models.TextChoices):
    FAKE = "fake", "假模型（只用于测试）"
    OPENAI = "openai", "OpenAI"
    DEEPSEEK = "deepseek", "DeepSeek"  # 企业智能体可以整个换过去；获客也能换，要上网搜的除外，见 writing.py


class AIModule(models.TextChoices):
    """各用各的 Key 和地址，互不借用。"""

    OUTREACH = "outreach", "获客"
    ASSISTANT = "assistant", "企业智能体"


class AISettings(TimeStampedModel):
    """获客用的，全系统一份；企业智能体没有单独设置时也用这里的 Key 和地址。页面上填的值优先；某项没填时用服务器环境变量（OUTREACH_LLM_PROVIDER 等）。"""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    provider = models.CharField(max_length=20, choices=LLMProvider.choices, blank=True)
    # 获客用哪家：默认照旧；选 DeepSeek 时，不用上网搜的都交给它，见 writing.py。要上网搜的一直用上面那一家
    write_provider = models.CharField(max_length=20, choices=[("openai", "OpenAI"), ("deepseek", "DeepSeek")], default="openai", db_default="openai")
    # 选 DeepSeek 时用的型号和思考强度，和企业智能体的分开存。默认就是考过的那一套
    write_model = models.CharField(max_length=100, default="deepseek-flash", db_default="deepseek-flash")
    write_effort = models.CharField(max_length=20, default="low", db_default="low")
    # 上网搜（找客户、背调、找联系人、智能体上网查）用哪家，和写信的分开选
    search_provider = models.CharField(max_length=20, choices=[("openai", "OpenAI"), ("deepseek", "DeepSeek")], default="openai", db_default="openai")
    openai_model = models.CharField(max_length=100, blank=True)
    openai_base_url = models.CharField(max_length=250, blank=True)
    # 推理强度：空 = 用型号默认；其余原样传给 OpenAI 的 reasoning_effort。
    reasoning_effort = models.CharField(max_length=20, blank=True)
    # 单价（美元 / 每 100 万 tokens），只用来估算花费。
    input_price_per_m = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    output_price_per_m = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    # 客户回信交给 AI 判断意向、写中文摘要（M4）。要客户书面同意把回信内容发给模型后才能打开。
    classify_replies = models.BooleanField(default=False)
    # 官网核验的分级标准（M5，B11）：空 = 用系统默认标准。
    grading_rules = models.TextField(blank=True)
    updated_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        db_table = "outreach_ai_settings"
        constraints = [models.CheckConstraint(condition=Q(singleton=True), name="outreach_ai_settings_singleton")]
        verbose_name = "AI 模型设置"

    def __str__(self):
        return "AI 模型设置"

    @classmethod
    def load(cls) -> "AISettings":
        obj, _ = cls.objects.get_or_create(singleton=True)
        return obj


class AIKey(TimeStampedModel):
    """API Key，每个模块、每家供应商可以有多个：按顺序用，额度用完或 Key 失效时自动换本模块同一家的下一个，不会换到另一家去。"""

    module = models.CharField(max_length=20, choices=AIModule.choices, default=AIModule.OUTREACH, db_default=AIModule.OUTREACH)
    provider = models.CharField(max_length=20, choices=LLMProvider.choices, default=LLMProvider.OPENAI, db_default=LLMProvider.OPENAI)
    name = models.CharField(max_length=100)
    # Fernet 密文（OUTREACH_MAILBOX_FERNET_KEYS），明文永不入库、永不从接口返回。
    api_key_encrypted = models.TextField()
    api_key_hint = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    priority = models.IntegerField(default=0)
    # 余额：OpenAI 没有用普通 Key 查余额的接口，由人从 OpenAI 后台抄录；系统按之后的调用估算剩余。
    balance_usd = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    balance_recorded_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=50, blank=True)
    last_error_at = models.DateTimeField(null=True, blank=True)
    created_by_employee = models.ForeignKey(
        "organizations.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        db_table = "outreach_ai_key"
        ordering = ["priority", "created_at"]
        constraints = [models.CheckConstraint(condition=Q(module__in=AIModule.values), name="outreach_ai_key_module_valid")]
        verbose_name = "AI API Key"

    def __str__(self):
        return f"{self.name}（{self.api_key_hint}）"

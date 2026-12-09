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
    latency_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "outreach_llm_call_log"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["created_at"], name="outreach_llm_call_time_idx")]

    def __str__(self):
        return f"{self.task} {self.model} {'OK' if self.succeeded else self.error_code}"


class LLMProvider(models.TextChoices):
    FAKE = "fake", "假模型（只用于测试）"
    OPENAI = "openai", "OpenAI"


class AISettings(TimeStampedModel):
    """全系统一份。页面上填的值优先；某项没填时用服务器环境变量（OUTREACH_LLM_PROVIDER 等）。"""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    provider = models.CharField(max_length=20, choices=LLMProvider.choices, blank=True)
    # Fernet 密文（OUTREACH_MAILBOX_FERNET_KEYS），明文永不入库、永不从接口返回。
    openai_api_key_encrypted = models.TextField(blank=True)
    openai_api_key_hint = models.CharField(max_length=20, blank=True)
    openai_model = models.CharField(max_length=100, blank=True)
    openai_base_url = models.CharField(max_length=250, blank=True)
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

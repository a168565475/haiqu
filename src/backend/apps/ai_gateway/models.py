"""ai_gateway 数据表：模型调用记录（只记用量和结果，不存提示词和客户资料）。"""
from django.db import models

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

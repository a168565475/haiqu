from django.core.management.base import BaseCommand, CommandError

from apps.assistant_api.journal_delivery import manage_journal_token
from apps.wecom.client import CACHE_ERRORS
from apps.wecom.credentials import CredentialError


class Command(BaseCommand):
    help = "签发或吊销总经理工作日报只读凭据。签发后只能在 ERP 本人页面领取。"

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["issue", "revoke"])
        parser.add_argument("employee_code")

    def handle(self, action, employee_code, **options):
        try:
            return manage_journal_token(employee_code, action)
        except (*CACHE_ERRORS, CredentialError):
            raise CommandError("安全交付服务暂时不可用，请检查缓存与加密配置。") from None

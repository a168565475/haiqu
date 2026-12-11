import hashlib
import secrets

from django.db import models
from django.utils import timezone

READ = 'assistant:factory:read'
ACT = 'assistant:factory:act'
PLAN_CREATE = 'assistant_api.create_powder_coating_plan'


class AssistantToken(models.Model):
    employee = models.OneToOneField('organizations.Employee', on_delete=models.CASCADE)
    role = models.ForeignKey('organizations.RoleProfile', on_delete=models.PROTECT)
    digest = models.CharField(max_length=64, unique=True, editable=False)
    can_act = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(default=timezone.now)

    class Meta:
        permissions = [('create_powder_coating_plan', '通过 Muse 新建管材喷塑委外总单')]

    @property
    def scopes(self):
        return [READ, ACT] if self.can_act else [READ]

    @staticmethod
    def hash_secret(secret):
        return hashlib.sha256(secret.encode('ascii')).hexdigest()

    @classmethod
    def issue(cls, employee, role, *, can_act=False):
        secret = secrets.token_urlsafe(48)
        cls.objects.update_or_create(employee=employee, defaults={
            'digest': cls.hash_secret(secret), 'role': role, 'revoked_at': None,
            'issued_at': timezone.now(), 'can_act': can_act,
        })
        return secret

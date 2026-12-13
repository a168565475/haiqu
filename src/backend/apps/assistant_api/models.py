import hashlib
import secrets

from django.db import models
from django.utils import timezone

READ = 'assistant:factory:read'
ACT = 'assistant:factory:act'
JOURNAL_READ = 'assistant:manager:work-journals:read'
PLAN_CREATE = 'assistant_api.create_powder_coating_plan'


class AssistantToken(models.Model):
    FACTORY = 'factory'
    JOURNAL = 'manager_journal'
    employee = models.ForeignKey('organizations.Employee', on_delete=models.CASCADE, related_name='assistant_tokens')
    purpose = models.CharField(max_length=20, default=FACTORY, db_default=FACTORY)
    role = models.ForeignKey('organizations.RoleProfile', on_delete=models.PROTECT)
    digest = models.CharField(max_length=64, unique=True, editable=False)
    can_act = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(default=timezone.now)

    class Meta:
        permissions = [('create_powder_coating_plan', '通过 Muse 新建管材喷塑委外总单')]
        constraints = [
            models.UniqueConstraint(fields=['employee', 'purpose'], name='assistant_employee_purpose_unique'),
            models.CheckConstraint(condition=models.Q(purpose='factory') |
                                   models.Q(purpose='manager_journal', can_act=False),
                                   name='assistant_valid_token_purpose'),
        ]

    @property
    def scopes(self):
        if self.purpose == self.JOURNAL:
            return [JOURNAL_READ]
        return [READ, ACT] if self.can_act else [READ]

    @staticmethod
    def hash_secret(secret, purpose=FACTORY):
        # 与旧版厂长凭据摘要隔离，回退应用时也不会把日报 Token 当作厂长 Token。
        material = secret if purpose == AssistantToken.FACTORY else f'{purpose}:{secret}'
        return hashlib.sha256(material.encode('ascii')).hexdigest()

    @classmethod
    def issue(cls, employee, role, *, can_act=False, purpose=FACTORY):
        if purpose == cls.JOURNAL and (can_act or role.role_code != 'GENERAL_MANAGER'):
            raise ValueError('工作日报凭据只能绑定总经理岗位并保持只读。')
        secret = secrets.token_urlsafe(48)
        cls.objects.update_or_create(employee=employee, purpose=purpose, defaults={
            'digest': cls.hash_secret(secret, purpose), 'role': role, 'revoked_at': None,
            'issued_at': timezone.now(), 'can_act': can_act,
        })
        return secret


class SampleFollowUp(models.Model):
    sample = models.OneToOneField('samples.SampleRequest', on_delete=models.CASCADE, related_name='muse_follow_up')
    source_updated_at = models.DateTimeField()
    revision = models.PositiveIntegerField(default=0)
    assignee = models.ForeignKey('organizations.Employee', null=True, on_delete=models.SET_NULL, related_name='+')
    acknowledged_by = models.ForeignKey('organizations.Employee', null=True, on_delete=models.SET_NULL, related_name='+')
    acknowledged_at = models.DateTimeField(null=True)
    remind_at = models.DateTimeField(null=True)


class ActionReceipt(models.Model):
    actor = models.ForeignKey('organizations.Employee', on_delete=models.CASCADE)
    key = models.CharField(max_length=128)
    confirmation_hash = models.CharField(max_length=64)
    receipt = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['actor', 'key'], name='muse_actor_action_key_unique')]

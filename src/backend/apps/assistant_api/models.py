import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import UUIDPrimaryKeyModel

READ = 'assistant:factory:read'
ACT = 'assistant:factory:act'
JOURNAL_READ = 'assistant:manager:work-journals:read'
PLAN_CREATE = 'assistant_api.create_powder_coating_plan'


class AssistantToken(models.Model):
    FACTORY = 'factory'
    JOURNAL = 'manager_journal'
    BOM_IMPORT = 'bom_import'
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
                                   models.Q(purpose='manager_journal', can_act=False) |
                                   models.Q(purpose='bom_import', can_act=True),
                                   name='assistant_valid_token_purpose'),
        ]

    @property
    def scopes(self):
        if self.purpose == self.BOM_IMPORT:
            return ['bom:import:read', 'bom:import:draft']
        if self.purpose == self.JOURNAL:
            return [JOURNAL_READ]
        return [READ, ACT] if self.can_act else [READ]

    @staticmethod
    def hash_secret(secret, purpose):
        material = f'{purpose}:{secret}'
        return hashlib.sha256(material.encode('ascii')).hexdigest()

    @classmethod
    def issue(cls, employee, role, *, purpose, can_act=False):
        if purpose not in (cls.JOURNAL, cls.BOM_IMPORT):
            raise ValueError('厂长连接使用一次性 MCP 配对。')
        if purpose == cls.BOM_IMPORT and not can_act:
            raise ValueError('BOM 导入令牌仅用于导入工具和保存草稿。')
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


class MuseJournalCallback(UUIDPrimaryKeyModel):
    """运维核对真实 Muse 请求后登记完整地址，注册请求不能自行加入。"""
    uri = models.CharField(max_length=1024, unique=True)
    enabled = models.BooleanField(default=True)
    verified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        default_permissions = ()


class MuseJournalClient(UUIDPrimaryKeyModel):
    redirect_uris = models.JSONField()
    registered_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        default_permissions = ()


class MuseJournalGrant(UUIDPrimaryKeyModel):
    """每次同意独立授权，换证前后分别只留授权码摘要或访问凭据摘要。"""
    client = models.ForeignKey(MuseJournalClient, on_delete=models.PROTECT)
    employee = models.ForeignKey('organizations.Employee', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.ForeignKey('organizations.RoleProfile', on_delete=models.PROTECT)
    redirect_uri = models.CharField(max_length=1024)
    challenge = models.CharField(max_length=43)
    code_digest = models.CharField(max_length=64, unique=True, null=True, editable=False)
    authorized_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True)
    token_digest = models.CharField(max_length=64, unique=True, null=True, editable=False)
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        default_permissions = ()

    @property
    def scopes(self):
        return [JOURNAL_READ]

    @staticmethod
    def hash_secret(secret):
        return AssistantToken.hash_secret(secret, 'journal_oauth')


class MuseJournalBinding(UUIDPrimaryKeyModel):
    """正式、测试各一份。两位候选人由运维核定，后台只能选择用途，不能自填身份。"""
    # 保留原列供切换期间的旧版 ORM 读取。唯一性改由 testing 约束，不再切换已有行的用途。
    singleton = models.BooleanField(default=True, editable=False)
    manager_employee = models.ForeignKey('organizations.Employee', related_name='+', on_delete=models.SET_NULL, null=True)
    manager_user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='+', on_delete=models.SET_NULL, null=True)
    test_employee = models.ForeignKey('organizations.Employee', related_name='+', on_delete=models.SET_NULL, null=True)
    test_user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='+', on_delete=models.SET_NULL, null=True)
    testing = models.BooleanField(default=False, unique=True, editable=False)
    invite_digest = models.CharField(max_length=64, null=True, unique=True, editable=False)
    generated_at = models.DateTimeField(null=True)
    expires_at = models.DateTimeField(null=True)
    grant = models.OneToOneField(MuseJournalGrant, related_name='binding', null=True, on_delete=models.SET_NULL)
    revoked_at = models.DateTimeField(null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = 'Muse 工作日报授权'
        default_permissions = ()
        constraints = [
            models.CheckConstraint(condition=models.Q(singleton=True), name='muse_journal_single_binding'),
            # 等待 Muse 换证时保留邀请摘要。成功换证和吊销时在同一事务清除。
            models.CheckConstraint(condition=models.Q(invite_digest=None) | models.Q(
                revoked_at=None, generated_at__isnull=False, expires_at__isnull=False),
                name='muse_journal_link_window'),
        ]

    @property
    def employee(self):
        return self.test_employee if self.testing else self.manager_employee

    @property
    def user_id(self):
        return self.test_user_id if self.testing else self.manager_user_id


class FactoryMcpReader(models.Model):
    """独立只读连接。无需改动已有厂长凭据，也没有可提升写权限的列。"""
    employee = models.OneToOneField('organizations.Employee', primary_key=True, on_delete=models.CASCADE,
                                   related_name='factory_mcp_reader')
    role = models.ForeignKey('organizations.RoleProfile', on_delete=models.PROTECT, related_name='+')
    digest = models.CharField(max_length=64, unique=True, editable=False)
    revoked_at = models.DateTimeField(null=True)
    issued_at = models.DateTimeField(default=timezone.now)
    can_act = False

    @property
    def scopes(self):
        return [READ]

    class Meta:
        db_table = 'factory_mcp_reader'
        default_permissions = ()

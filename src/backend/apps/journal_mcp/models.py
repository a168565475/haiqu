import uuid

from django.conf import settings
from django.db import models


class JournalDevice(models.Model):
    """测试设备依附原授权，正式设备单独绑定已核验的总经理和岗位。"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grant = models.OneToOneField("assistant_api.MuseJournalGrant", null=True, on_delete=models.CASCADE, related_name="+")
    manager_binding = models.OneToOneField("assistant_api.MuseJournalBinding", null=True,
                                           on_delete=models.CASCADE, related_name="+")
    manager_employee = models.ForeignKey("organizations.Employee", null=True, on_delete=models.CASCADE, related_name="+")
    manager_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE, related_name="+")
    manager_role = models.ForeignKey("organizations.RoleProfile", null=True, on_delete=models.CASCADE, related_name="+")
    manager_generated_at = models.DateTimeField(null=True, editable=False)
    invite_digest = models.CharField(max_length=64, unique=True, null=True, editable=False)
    expires_at = models.DateTimeField(null=True)
    public_key = models.CharField(max_length=64, unique=True, null=True, editable=False)
    paired_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)
    revision = models.UUIDField(default=uuid.uuid4, editable=False)

    class Meta:
        default_permissions = ()
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(grant__isnull=False, manager_binding=None, manager_employee=None,
                             manager_user=None, manager_role=None, manager_generated_at=None)
                    | models.Q(grant=None, manager_binding__isnull=False, manager_employee__isnull=False,
                               manager_user__isnull=False, manager_role__isnull=False)
                ),
                name="journal_device_single_identity",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(invite_digest__isnull=False, expires_at__isnull=False, paired_at=None,
                             public_key=None, revoked_at=None)
                    | models.Q(invite_digest=None, expires_at=None, public_key__isnull=False,
                               paired_at__isnull=False, revoked_at=None)
                    | models.Q(invite_digest=None, expires_at=None, public_key=None, revoked_at__isnull=False)
                ),
                name="valid_journal_device_state",
            ),
        ]

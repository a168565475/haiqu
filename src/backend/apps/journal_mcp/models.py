import uuid

from django.db import models


class JournalDevice(models.Model):
    """只依附于既有日报授权。换绑、注销或旧授权失效后，设备也不能再读取。"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grant = models.OneToOneField("assistant_api.MuseJournalGrant", on_delete=models.CASCADE, related_name="+")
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
                    models.Q(invite_digest__isnull=False, expires_at__isnull=False, paired_at=None,
                             public_key=None, revoked_at=None)
                    | models.Q(invite_digest=None, expires_at=None, public_key__isnull=False,
                               paired_at__isnull=False, revoked_at=None)
                    | models.Q(invite_digest=None, expires_at=None, public_key=None, revoked_at__isnull=False)
                ),
                name="valid_journal_device_state",
            ),
        ]

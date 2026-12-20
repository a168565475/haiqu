from django.db import models

from .permissions import KNOWLEDGE_BASE_PERMISSIONS


class Knowledge(models.Model):
    """仅用于 Django 注册权限，知识库内容由看板服务维护。"""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = tuple(
            (code.split(".", 1)[1], f"知识库：{name}")
            for code, name in KNOWLEDGE_BASE_PERMISSIONS.items()
        )

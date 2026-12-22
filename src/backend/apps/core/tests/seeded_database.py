from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.core.management.sql import emit_post_migrate_signal


class SeededDatabaseMixin:
    """每个测试前回填迁移写入的初始数据，可与其他事务测试同跑。

    普通事务测试清库后，Django 会重建内容类型和权限（编号与初始数据不同），
    此时直接回填会报 django_content_type 重复键。先清空再回填；全部跑完后
    重建内容类型和权限，后面的事务测试看到的仍是普通清库后的状态。
    """

    serialized_rollback = True

    @classmethod
    def _fixture_setup(cls):
        for alias in cls._databases_names(include_mirrors=False):
            if ContentType.objects.using(alias).exists():
                call_command("flush", verbosity=0, interactive=False, database=alias,
                             reset_sequences=False, inhibit_post_migrate=True)
        super()._fixture_setup()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        for alias in cls._databases_names(include_mirrors=False):
            emit_post_migrate_signal(verbosity=0, interactive=False, db=alias)

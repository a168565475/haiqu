from django.apps import AppConfig


class ProcurementConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.procurement"
    verbose_name = "采购管理"

    def ready(self):
        from django.db.models.signals import post_delete
        from .models import PackagingPrintAttachment
        from .packaging_print_files import release_print_file
        from .tracking_hooks import connect_tracking_hooks

        connect_tracking_hooks()
        post_delete.connect(release_print_file, sender=PackagingPrintAttachment, dispatch_uid="procurement.release_packaging_print_file")

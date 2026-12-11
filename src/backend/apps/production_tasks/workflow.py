from django.conf import settings

from .models import ProductionTaskStatus


def new_task_status():
    return ProductionTaskStatus.DRAFT if settings.PRODUCTION_TASK_PMC_APPROVAL_ENABLED else ProductionTaskStatus.PENDING_VALIDATION


def schedulable_task_statuses():
    if settings.PRODUCTION_TASK_PMC_APPROVAL_ENABLED:
        return (ProductionTaskStatus.READY,)
    return (ProductionTaskStatus.PENDING_VALIDATION, ProductionTaskStatus.READY)

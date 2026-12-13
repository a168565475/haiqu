from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from .outsource_payable_models import outsource_payable_enabled


def protect_outsource_match(collector, field, rows, using):
    if outsource_payable_enabled(using=using) and rows:
        models.PROTECT(collector, field, rows, using)


protect_outsource_match.lazy_sub_objs = True


class OutsourceManualMatch(TimeStampedModel):
    manual_line = models.ForeignKey('finance.ManualPayableLine', on_delete=protect_outsource_match, related_name='outsource_matches')
    origin = models.ForeignKey('finance.OutsourcePayable', on_delete=protect_outsource_match, related_name='manual_matches')
    decision = models.CharField(max_length=12, choices=[('COVER','同一笔'),('INDEPENDENT','不同业务')])
    quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    amount = models.DecimalField(max_digits=22, decimal_places=2, default=0)
    deduct_from_manual = models.BooleanField(default=False)
    reviewed_basis = models.JSONField()
    reviewed_by_id = models.UUIDField()

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=['origin', 'manual_line'], name='out_manual_review_pair'),
            models.CheckConstraint(condition=(Q(decision='COVER', quantity__gt=0, amount__gte=0) |
                                              Q(decision='INDEPENDENT', quantity=0, amount=0)), name='out_manual_review_values'),
        ]

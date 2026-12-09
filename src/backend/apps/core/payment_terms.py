from django.db import models


class PaymentCycle(models.TextChoices):
    # Existing clients and historical records use MONTHLY for the one-month term.
    MONTHLY = "MONTHLY", "1 个月"
    THREE_MONTHS = "THREE_MONTHS", "3 个月"

    @classmethod
    def months_for(cls, cycle):
        return {cls.MONTHLY: 1, cls.THREE_MONTHS: 3, "": None}[cycle]

    @classmethod
    def for_months(cls, months):
        return {1: cls.MONTHLY, 3: cls.THREE_MONTHS, None: ""}[months]

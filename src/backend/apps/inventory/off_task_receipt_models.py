from django.db import models


class OffTaskReceiptSource(models.Model):
    """不在生产任务单里的成品入库来源。一次提交共用请求编号，摘要按原单号分开，记录页据此合成一行。"""
    receipt = models.OneToOneField('inventory.FinishedGoodsReceipt', primary_key=True,
        on_delete=models.PROTECT, related_name='off_task_source')
    request_id = models.UUIDField(db_index=True)
    payload_hash = models.CharField(max_length=64)
    receipt_date = models.DateField()

    class Meta:
        db_table = 'inventory_off_task_receipt_source'
        default_permissions = ()

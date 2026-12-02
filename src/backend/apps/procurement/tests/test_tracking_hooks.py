from contextlib import closing
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, transaction
from django.db.models.signals import post_save
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from psycopg import sql

from apps.boms.models import Bom
from apps.inventory.models import MaterialInbound
from apps.production_scheduling.models import ProductionSchedule
from apps.production_tasks.models import ProductionTask

from ..models import PurchaseGroup, PurchaseOrder, PurchaseReturn
from ..tracking_hooks import SUPPLIER_TRACKING_CHANNEL, wake_supplier_tracking_worker
from . import test_purchase_order_api as order_tests


class TrackingSignalRegistrationTests(SimpleTestCase):
    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_schedule_bom_and_procurement_wake_worker_without_synchronous_scan(self):
        task_id = uuid4()
        order = PurchaseOrder(production_task_id=task_id)
        for instance in (Bom(production_task_id=task_id), PurchaseGroup(production_task_id=task_id),
                         order, ProductionSchedule(production_task_id=task_id), PurchaseReturn(purchase_order=order)):
            with self.subTest(model=type(instance)), patch('django.db.transaction.on_commit') as on_commit, \
                    patch('apps.procurement.tracking_hooks.wake_supplier_tracking_worker') as wake:
                post_save.send(sender=type(instance), instance=instance, created=False, raw=False, using='default')
                wake.assert_called_once_with(task_id, using='default')
                on_commit.assert_not_called()

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_task_signal_wakes_worker_without_synchronous_scan(self):
        task = ProductionTask()
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake, \
                patch("django.db.transaction.on_commit") as on_commit:
            post_save.send(sender=ProductionTask, instance=task, created=False, raw=False, using="default")
        wake.assert_called_once_with(task.pk, using="default")
        on_commit.assert_not_called()

    @override_settings(PURCHASE_TRACKING_ENABLED=False)
    def test_disabled_feature_does_not_register_callback(self):
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake:
            post_save.send(sender=ProductionTask, instance=ProductionTask(), created=False, raw=False, using="default")
        wake.assert_not_called()

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_raw_fixture_loading_does_not_produce_reminder(self):
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake:
            post_save.send(sender=ProductionTask, instance=ProductionTask(), created=False, raw=True, using="default")
        wake.assert_not_called()


class TrackingCommitHookTests(TestCase):
    def setUp(self):
        order_tests.PurchaseOrderApiTests.setUp(self)
        self.task = order_tests.PurchaseOrderApiTests.make_task(self, "TRACK-HOOK")

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_task_change_wakes_worker(self):
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake:
            self.task.status = "IN_PRODUCTION"
            self.task.save(update_fields=["status", "updated_at"])
        wake.assert_called_once_with(self.task.pk, using="default")

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_task_save_does_not_run_tracking_after_commit(self):
        with patch("apps.procurement.tracking_runner.recompute_tracking") as recompute:
            with self.captureOnCommitCallbacks(execute=True):
                self.task.save(update_fields=["updated_at"])
                recompute.assert_not_called()
            recompute.assert_not_called()

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_purchase_receipt_wakes_worker_after_commit(self):
        with override_settings(PURCHASE_TRACKING_ENABLED=False):
            order = PurchaseOrder.objects.create(order_number="TRACK-HOOK-RECEIPT", production_task=self.task,
                                                 created_by_employee=self.employee)
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake, \
                patch("apps.procurement.tracking_runner.recompute_tracking") as recompute:
            with self.captureOnCommitCallbacks(execute=True):
                MaterialInbound.objects.create(inbound_number="TRACK-HOOK-RECEIPT", purchase_order=order,
                                               received_by_employee=self.employee)
                wake.assert_not_called()
            wake.assert_called_once_with(str(self.task.pk), using="default")
            recompute.assert_not_called()

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_inner_transaction_rollback_discards_refresh(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            with self.assertRaises(ValueError):
                with transaction.atomic():
                    self.task.save(update_fields=["updated_at"])
                    raise ValueError("主动回滚")
        self.assertEqual(callbacks, [])

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_followers_bulk_add_refreshes_task(self):
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake:
            with self.captureOnCommitCallbacks(execute=True):
                self.task.followers.add(self.employee)
            wake.assert_called_once_with(self.task.pk, using="default")

    @override_settings(PURCHASE_TRACKING_ENABLED=True)
    def test_followers_reverse_clear_keeps_removed_task_identity(self):
        with override_settings(PURCHASE_TRACKING_ENABLED=False):
            self.task.followers.add(self.employee)
        with patch("apps.procurement.tracking_hooks.wake_supplier_tracking_worker") as wake:
            with self.captureOnCommitCallbacks(execute=True):
                self.employee.followed_production_tasks.clear()
            self.assertTrue(wake.called)
            self.assertTrue(all(call.args == (self.task.pk,) for call in wake.call_args_list))


@override_settings(PURCHASE_TRACKING_ENABLED=True)
class TrackingWorkerWakeupTests(TransactionTestCase):
    def test_postgres_wakeup_arrives_only_after_commit(self):
        task_id = uuid4()
        with closing(connection.copy()) as listener:
            with listener.cursor() as cursor:
                cursor.execute(sql.SQL("LISTEN {}").format(sql.Identifier(SUPPLIER_TRACKING_CHANNEL)))
            with transaction.atomic():
                wake_supplier_tracking_worker(task_id)
                post_save.send(sender=Bom, instance=Bom(production_task_id=task_id), created=False, raw=False, using="default")
                post_save.send(sender=ProductionSchedule, instance=ProductionSchedule(production_task_id=task_id),
                               created=False, raw=False, using="default")
                self.assertEqual(list(listener.connection.notifies(timeout=0.04)), [])
            notifications = list(listener.connection.notifies(timeout=1, stop_after=1))
            self.assertEqual([notice.payload for notice in notifications], [str(task_id)])

            with transaction.atomic():
                post_save.send(sender=PurchaseGroup, instance=PurchaseGroup(production_task_id=task_id),
                               created=False, raw=False, using="default")
                purchase_return = PurchaseReturn(purchase_order=PurchaseOrder(production_task_id=task_id))
                post_save.send(sender=PurchaseReturn, instance=purchase_return,
                               created=False, raw=False, using="default")
                transaction.set_rollback(True)
            self.assertEqual(list(listener.connection.notifies(timeout=0.04)), [])

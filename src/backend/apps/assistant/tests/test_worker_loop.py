"""后台程序真的开线程、等数据库通知。要提交数据，所以单独用 TransactionTestCase。"""
import threading
import time
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from apps.ai_gateway.llm.chat import AssistantMessage, FakeChatClient
from apps.assistant import services, worker
from apps.assistant.models import AssistantSettings, Conversation, Turn
from apps.organizations.models import Employee


class WorkerLoopTests(TransactionTestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("assistant-loop")
        self.employee = Employee.objects.create(user=user, employee_code="ASSISTANT-LOOP", display_name="试用员工")
        AssistantSettings.load()
        AssistantSettings.objects.update(enabled=True)
        self.running = []

    def start(self, client, threads=2):
        instance = worker.Worker(threads=threads, client=client)

        def run():
            try:
                instance.run()
            finally:
                connection.close()

        thread = threading.Thread(target=run)
        thread.start()
        self.running.append((instance, thread))
        self.addCleanup(self.stop, instance, thread)
        return instance

    def stop(self, instance, thread):
        instance.stopping.set()
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_notify(%s, '')", [services.CHANNEL])
        thread.join(timeout=20)
        self.assertFalse(thread.is_alive())

    def wait(self, check, seconds=10):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.02)
        self.fail("等太久了")

    def test_new_question_wakes_the_worker_at_once(self):
        with patch.object(worker, "IDLE_CHECK", 60):  # 只能靠通知叫醒
            self.start(FakeChatClient([AssistantMessage("一"), AssistantMessage("二")]))
            time.sleep(1)
            for expected in ("一", "二"):
                started = time.monotonic()
                turn = services.ask(employee=self.employee, question="问")
                self.wait(lambda: Turn.objects.get(pk=turn.pk).status == "DONE")
                self.assertLess(time.monotonic() - started, 1.5)
                self.assertEqual(Turn.objects.get(pk=turn.pk).answer, expected)

    def test_questions_run_side_by_side_up_to_the_limit(self):
        gate, active, peak, lock = threading.Event(), [0], [0], threading.Lock()

        def slow(request):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            gate.wait(10)
            with lock:
                active[0] -= 1
            return AssistantMessage("好")

        with patch.object(services, "worker_alive", return_value=True):
            turns = [services.ask(employee=self.employee, question=f"第{i}问") for i in range(4)]
        self.start(FakeChatClient([slow] * 4), threads=2)
        self.wait(lambda: active[0] == 2)
        self.assertEqual(Turn.objects.filter(status="QUEUED").count(), 2)
        gate.set()
        self.wait(lambda: Turn.objects.filter(pk__in=[t.pk for t in turns], status="DONE").count() == 4)
        self.assertEqual(peak[0], 2)

    def test_only_one_worker_runs_and_leftovers_are_marked_at_start(self):
        with transaction.atomic():
            conversation = Conversation.objects.create(employee=self.employee, title="t", last_turn_at=timezone.now())
            left = Turn.objects.create(conversation=conversation, number=1, question="上次没答完的", status="RUNNING",
                                       lease_expires_at=timezone.now() + worker.LEASE)
        self.assertFalse(services.worker_alive())
        self.start(FakeChatClient([AssistantMessage("一")]))
        self.wait(services.worker_alive)
        self.wait(lambda: Turn.objects.get(pk=left.pk).status == "INTERRUPTED")
        second = FakeChatClient([AssistantMessage("不该是我答")])
        self.start(second)
        time.sleep(0.5)
        turn = services.ask(employee=self.employee, question="问")
        self.wait(lambda: Turn.objects.get(pk=turn.pk).status == "DONE")
        self.assertEqual((Turn.objects.get(pk=turn.pk).answer, second.calls), ("一", []))

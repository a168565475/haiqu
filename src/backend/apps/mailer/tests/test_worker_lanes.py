import threading
import time
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from apps.mailer import worker


def wait_until(check, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.01)
    return False


class LaneTests(SimpleTestCase):
    """常驻时每种任务各自一个（或几个）线程：慢的不挡快的，出错不停。"""

    def setUp(self):
        self._saved = list(worker._handlers)
        worker._handlers.clear()
        self.stop = threading.Event()
        self.threads = []

    def tearDown(self):
        self.stop.set()
        for thread in self.threads:
            thread.join(timeout=2)
        worker._handlers[:] = self._saved

    def start(self, interval=0.05):
        self.threads = worker.start_lanes(interval, self.stop)
        return self.threads

    def test_slow_task_does_not_hold_up_sending(self):
        release, slow_started, sent = threading.Event(), threading.Event(), []

        def slow_search(owner):
            slow_started.set()
            release.wait(3)
            return True

        worker.register_handler("search_companies", slow_search)
        worker.register_handler("send_queue", lambda owner: sent.append(owner) or False)
        self.start()
        self.assertTrue(slow_started.wait(2))
        self.assertTrue(wait_until(lambda: len(sent) >= 3))  # 搜索还卡着，发信照常一轮一轮跑
        self.assertFalse(release.is_set())
        release.set()

    def test_error_is_logged_and_the_lane_keeps_going(self):
        calls = []

        def flaky(owner):
            calls.append(owner)
            if len(calls) == 1:
                raise RuntimeError("boom")
            return False

        worker.register_handler("flaky", flaky)
        with self.assertLogs("apps.mailer.worker", level="ERROR") as logs:
            self.start()
            self.assertTrue(wait_until(lambda: len(calls) >= 3))
        self.assertIn("flaky", logs.output[0])
        self.assertTrue(all(t.is_alive() for t in self.threads))

    def test_two_threads_work_on_two_tasks_at_once(self):
        running, peak, lock, release = [0], [0], threading.Lock(), threading.Event()

        def generate(owner):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            release.wait(3)
            with lock:
                running[0] -= 1
            return True

        worker.register_handler("generate_sequences", generate, threads=2)
        threads = self.start()
        self.assertEqual([t.name for t in threads], ["outreach-generate_sequences-1", "outreach-generate_sequences-2"])
        self.assertTrue(wait_until(lambda: peak[0] == 2))
        release.set()

    def test_busy_lane_takes_the_next_task_without_waiting(self):
        queue = list(range(5))
        worker.register_handler("drain", lambda owner: bool(queue and queue.pop()))
        self.start(interval=30)
        self.assertTrue(wait_until(lambda: not queue, timeout=3))  # 有活接着干，不用每件等 30 秒

    def test_each_thread_has_its_own_owner_id(self):
        owners, lock = set(), threading.Lock()

        def record(owner):
            with lock:
                owners.add(owner)
            return False

        worker.register_handler("record", record, threads=3)
        self.start()
        self.assertTrue(wait_until(lambda: len(owners) == 3))

    def test_threads_must_be_positive(self):
        with self.assertRaises(ValueError):
            worker.register_handler("none", lambda owner: False, threads=0)


class WatchCommandTests(SimpleTestCase):
    def test_watch_starts_lanes_and_exits_when_a_thread_dies(self):
        dead = threading.Thread(target=lambda: None, name="outreach-send_queue")
        dead.start()
        dead.join()
        out = StringIO()
        with patch.object(worker, "start_lanes", return_value=[dead]) as start:
            with self.assertRaisesMessage(CommandError, "outreach-send_queue"):
                call_command("run_outreach_worker", "--watch", "--interval", "1", stdout=out)
        stop = start.call_args.args[1]
        self.assertTrue(stop.is_set())
        self.assertIn("STARTED 1 threads", out.getvalue())

    @patch("apps.mailer.management.commands.run_outreach_worker.process_tick", side_effect=KeyboardInterrupt)
    def test_serial_keeps_the_old_single_loop(self, tick):
        out = StringIO()
        with patch.object(worker, "start_lanes") as start:
            call_command("run_outreach_worker", "--watch", "--serial", stdout=out)
        start.assert_not_called()
        tick.assert_called_once()
        self.assertEqual(out.getvalue().strip(), "STOPPED")


class RegisteredLanesTests(SimpleTestCase):
    def test_every_task_has_its_lane(self):
        threads = {lane.name: lane.threads for lane in worker.lanes()}
        self.assertEqual(threads, {
            "send_queue": 1, "read_inbox": 1, "changyou_events": 1,
            "verify_companies": 2, "generate_sequences": 2, "search_companies": 4, "assistant": 2,
            "find_contacts": 1, "research_cards": 1, "find_pains": 1, "weekly_report": 1,
        })

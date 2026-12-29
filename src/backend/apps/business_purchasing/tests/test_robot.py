"""样品费发到钉钉群。钉钉是假的，不碰外网；地址和密钥是编的。"""
from datetime import timedelta
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.business_purchasing import dingtalk, robot
from apps.business_purchasing.models import BizPayment, BizRobot, BizRobotMessage

from .support import ROOT
from .test_money import TODAY, MoneyCase

WEBHOOK = "https://oapi.dingtalk.com/robot/send?access_token=" + "a1" * 32
SECRET = "SEC" + "b2" * 32


@override_settings(WECOM_FERNET_KEYS=[Fernet.generate_key().decode()])
class RobotTests(MoneyCase):
    def setUp(self):
        super().setUp()
        self.manager = self.person("主管", {"manage_bizsettings": "MODULE"})
        self.sent = []
        fake = patch.object(dingtalk, "_post", side_effect=self.answer)
        fake.start()
        self.addCleanup(fake.stop)
        self.result = {"errcode": 0}

    def answer(self, url, payload):
        if isinstance(self.result, Exception):
            raise self.result
        self.sent.append((url, payload))
        return self.result

    def configure(self, **changes):
        return self.post(self.manager, "robot/", {"enabled": True, "webhook": WEBHOOK, "secret": SECRET, **changes}, method="put")

    def sample(self, sample_no="ys1", **changes):
        done = self.post(self.follower, "samples/", {"sample_no": sample_no, "name": "躺椅[看](x)", "supplier": str(self.supplier.pk), "fee": "300", **changes})
        self.assertEqual(done.status_code, 201, done.data)
        return done.data["data"]["id"]

    def ask(self, pk):
        done = self.post(self.follower, f"samples/{pk}/payments/", {"note": "急"})
        self.assertEqual(done.status_code, 200, done.data)
        return str(BizPayment.objects.filter(sample=pk).first().pk)

    def texts(self):
        return [payload.get("actionCard", payload.get("markdown"))["text"] for _url, payload in self.sent]

    def test_secrets_are_kept_and_never_shown(self):
        self.assertEqual(self.configure(webhook="https://example.com/robot/send?access_token=" + "a" * 64).status_code, 400)
        self.assertEqual(self.configure(webhook="").status_code, 400)
        shown = self.configure()
        self.assertEqual((shown.data["data"]["enabled"], shown.data["data"]["configured"]), (True, True))
        saved = BizRobot.objects.get()
        for text in (str(shown.data), saved.webhook_ciphertext + saved.secret_ciphertext, str(list(AuditLog.objects.values_list("after_data", flat=True)))):
            self.assertNotIn("a1a1", text)
            self.assertNotIn("b2b2", text)
        # 只改开关，不用重填
        self.assertEqual(self.configure(enabled=False, webhook="", secret="").status_code, 200)
        self.assertEqual(self.configure(webhook="", secret="").data["data"]["enabled"], True)
        self.assertEqual(self.follower.get(f"{ROOT}robot/").status_code, 403)

    def test_applied_then_paid(self):
        self.configure()
        payment = self.ask(self.sample())
        self.assertEqual((BizPayment.objects.get().status, self.sent), ("APPROVED", []))
        self.assertEqual(robot.send_waiting(), 1)
        url, payload = self.sent[0]
        card = payload["actionCard"]
        self.assertTrue(url.startswith(WEBHOOK + "&timestamp="))
        self.assertIn("申请样品费 300.00 元", card["title"])
        for part in ("YS1 躺椅［看］(x)", "一号工厂有限公司", "申请人：跟单甲", "说明：急"):
            self.assertIn(part, card["text"])
        self.assertNotIn("0000111122223333", str(payload))
        self.assertIn("/business-purchasing/payments?status=APPROVED&q=YS1", card["singleURL"])
        self.act(self.finance, payment, "pay", paid_on=TODAY)
        self.assertEqual(robot.send_waiting(), 1)
        self.assertIn(f"付款日期：{TODAY}", self.texts()[-1])
        self.assertEqual(robot.send_waiting(), 0)

    def test_withdrawn_before_and_after_the_group_saw_it(self):
        self.configure()
        first, second, third = self.sample(), self.sample("ys2"), self.sample("ys3")
        self.act(self.follower, self.ask(first), "withdraw")
        self.assertEqual(robot.send_waiting(), 0)
        seen = self.ask(second)
        self.ask(third)
        self.assertEqual(robot.send_waiting(), 2)
        self.act(self.follower, seen, "withdraw")
        etag = self.follower.get(f"{ROOT}samples/{third}/")["ETag"]
        self.assertEqual(self.post(self.follower, f"samples/{third}/", etag=etag, method="delete").status_code, 204)
        self.assertEqual(robot.send_waiting(), 2)
        self.assertTrue(all("撤回了，不用付" in text for text in self.texts()[-2:]))
        self.assertIn("YS3", self.texts()[-1])

    def test_paid_before_it_was_sent_asks_nobody_to_pay_again(self):
        self.configure()
        payment = self.ask(self.sample())
        self.act(self.finance, payment, "pay", paid_on=TODAY)
        self.assertEqual(robot.send_waiting(), 1)
        self.assertIn("样品费已付", self.texts()[0])

    def test_busy_is_retried_and_refused_is_shown_with_a_resend(self):
        self.configure()
        payment = self.ask(self.sample())
        self.result = URLError("没有网")
        self.assertEqual(robot.send_waiting(), 0)
        self.assertEqual((BizRobotMessage.objects.get().status, robot.send_waiting()), ("PENDING", 0))
        BizRobotMessage.objects.update(next_attempt_at=timezone.now())
        self.result = {"errcode": 310000, "errmsg": WEBHOOK}
        robot.send_waiting()
        row = self.follower.get(f"{ROOT}payments/?status=APPROVED").data["data"][0]
        self.assertIn("加签", row["robot_error"])
        self.assertNotIn("oapi", row["robot_error"])
        self.assertIn("resend", row["allowed_actions"])
        self.result = {"errcode": 0}
        self.assertEqual(self.act(self.follower, payment, "resend").data["data"]["robot_error"], "")
        self.assertEqual(robot.send_waiting(), 1)
        self.assertEqual(self.act(self.follower, payment, "resend").status_code, 409)

    def test_unsure_is_not_sent_twice(self):
        self.configure()
        self.ask(self.sample())
        self.result = TimeoutError()
        robot.send_waiting()
        self.assertEqual(BizRobotMessage.objects.get().status, "FAILED")
        BizRobotMessage.objects.update(status="SENDING", updated_at=timezone.now() - timedelta(minutes=6))
        self.result = {"errcode": 0}
        self.assertEqual(robot.send_waiting(), 0)
        self.assertIn("不确定", BizRobotMessage.objects.get().error)

    def test_deleted_while_it_was_being_sent(self):
        self.configure()
        pk = self.sample()
        self.ask(pk)

        def deleted_meanwhile(url, payload):
            if not BizRobotMessage.objects.filter(event="WITHDRAWN").exists():
                etag = self.follower.get(f"{ROOT}samples/{pk}/")["ETag"]
                self.post(self.follower, f"samples/{pk}/", etag=etag, method="delete")
            return self.result

        with patch.object(dingtalk, "_post", side_effect=deleted_meanwhile):
            self.assertEqual(robot.send_waiting(), 2)
        self.assertEqual(list(BizRobotMessage.objects.values_list("event", "status", "payment")), [("APPLY", "SENT", None), ("WITHDRAWN", "SENT", None)])

    def test_off_or_not_filled_in_means_nothing_is_kept(self):
        self.ask(self.sample())
        self.configure(enabled=False)
        self.ask(self.sample("ys2"))
        BizRobot.objects.update(enabled=True, secret_ciphertext="")  # 本机同步正式站数据以后就是这样
        self.ask(self.sample("ys3"))
        self.assertEqual((BizRobotMessage.objects.count(), robot.send_waiting()), (0, 0))

    def test_orders_still_need_approval_and_stay_out_of_the_group(self):
        self.configure()
        self.apply(self.follower, self.signed(self.follower))
        self.assertEqual((BizPayment.objects.get().status, BizRobotMessage.objects.count()), ("PENDING", 0))

    def test_try_out(self):
        self.assertEqual(self.post(self.manager, "robot/test/").status_code, 400)
        self.configure(enabled=False)
        self.assertEqual(self.post(self.manager, "robot/test/").status_code, 200)
        self.assertEqual(len(self.sent), 1)
        self.result = HTTPError(WEBHOOK, 503, "x", {}, None)
        failed = self.post(self.manager, "robot/test/")
        self.assertEqual(failed.status_code, 409)
        self.assertNotIn("a1a1", str(failed.data))
        self.assertEqual(self.post(self.follower, "robot/test/").status_code, 403)


class SignTests(SimpleTestCase):
    def test_matches_a_known_signature(self):
        import base64
        import hashlib
        import hmac
        from urllib.parse import unquote_plus
        expected = hmac.new(b"SECabc", b"1700000000000\nSECabc", hashlib.sha256).digest()
        self.assertEqual(base64.b64decode(unquote_plus(dingtalk.sign("SECabc", 1700000000000))), expected)

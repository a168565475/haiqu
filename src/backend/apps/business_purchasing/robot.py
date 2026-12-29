"""样品费的事发到钉钉群：申请、付了、撤回。

先记下来，跟业务一起提交；再由通知后台发出去，钉钉不通也不耽误申请。
群里人多，不写收款账号。
"""
import re
from datetime import timedelta
from urllib.parse import urlencode

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.wecom.credentials import CredentialError, decrypt_secret, encrypt_secret

from . import dingtalk
from .models import BizPayment, BizRobot, BizRobotMessage, PaymentStatus, RobotEvent, RobotMessageStatus
from .permissions import enabled

BATCH = 10
RETRY_AFTER = (30, 60, 300, 900)  # 秒；一共发五次
ABANDONED = timedelta(minutes=5)
RESULT = ["status", "next_attempt_at", "error", "updated_at"]  # 发的这几秒里单子可能被删了，别把旧的关联写回去
TITLES = {RobotEvent.APPLY: "申请样品费", RobotEvent.PAID: "样品费已付", RobotEvent.WITHDRAWN: "样品费申请撤回了，不用付"}
MARKS = str.maketrans("[]<>*`#", "［］＜＞＊｀＃")


def current():
    return BizRobot.objects.first() or BizRobot()


def _ready(robot):
    return bool(enabled() and robot.enabled and robot.webhook_ciphertext and robot.secret_ciphertext)


def _plain(text):
    """人填的字里带着的格式符号换成全角，免得在群里变成链接或标题。"""
    return re.sub(r"\s+", " ", str(text)).translate(MARKS).strip()


def _link(sample):
    from apps.wecom.models import WeComConfig
    config = WeComConfig.objects.first() or WeComConfig()
    return f"{config.erp_origin.rstrip('/')}/business-purchasing/payments?{urlencode({'status': PaymentStatus.APPROVED, 'q': sample.sample_no})}"


def announce(payment, event, employee):
    """机器人没开就什么也不做。撤回时，申请那条还没发出去的，两条都不发。"""
    if not payment.sample_id or not _ready(current()):
        return
    if event == RobotEvent.WITHDRAWN:
        mine = BizRobotMessage.objects.filter(payment=payment, event=RobotEvent.APPLY)
        mine.filter(status=RobotMessageStatus.PENDING).delete()
        if not mine.exists():
            return
    sample = payment.sample
    lines = [("样品单", f"{sample.sample_no} {sample.name}"), ("供应商", payment.payee.get("name", ""))]
    if event == RobotEvent.APPLY:
        lines += [("申请人", employee.display_name), ("说明", payment.note)]
    elif event == RobotEvent.PAID:
        lines += [("付款日期", payment.paid_on), ("登记人", employee.display_name)]
    else:
        lines += [("撤回人", employee.display_name)]
    title = f"{TITLES[event]} {payment.amount:,.2f} 元"
    body = "\n\n".join((f"### {title}", *(f"{label}：{_plain(text)}" for label, text in lines if text)))
    BizRobotMessage.objects.create(payment=payment, event=event, title=f"{title} {_plain(sample.sample_no)}"[:200], body=body,
                                   link=_link(sample) if event == RobotEvent.APPLY else "")


def _claim():
    """取一条来发；申请那条轮到时已经付了或撤回了，就不发了，免得有人照着再付一次。"""
    now = timezone.now()
    BizRobotMessage.objects.filter(status=RobotMessageStatus.SENDING, updated_at__lt=now - ABANDONED).update(
        status=RobotMessageStatus.FAILED, error="发到一半程序停了，不确定发没发出去，请到群里看一眼", updated_at=now)
    while True:
        with transaction.atomic():
            message = BizRobotMessage.objects.select_for_update(skip_locked=True, of=("self",)).select_related("payment").filter(
                Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now), status=RobotMessageStatus.PENDING).first()
            if message is None:
                return None
            if message.event == RobotEvent.APPLY and (message.payment is None or message.payment.status != PaymentStatus.APPROVED):
                message.delete()
                continue
            message.status, message.attempts = RobotMessageStatus.SENDING, message.attempts + 1
            message.save()
            return message


def _deliver(robot, **content):
    try:
        webhook, secret = decrypt_secret(robot.webhook_ciphertext), decrypt_secret(robot.secret_ciphertext)
    except CredentialError:
        raise dingtalk.RobotError("机器人地址和密钥读不出来，请重新填") from None
    dingtalk.send(webhook, secret, **content)


def send_waiting():
    """通知后台每几秒叫一次。返回发出去几条。"""
    robot = current()
    if not _ready(robot):
        return 0
    sent = 0
    for _ in range(BATCH):
        message = _claim()
        if message is None:
            break
        try:
            _deliver(robot, title=message.title, text=message.body, link=message.link, link_text="去登记付款" if message.link else "")
        except dingtalk.RobotError as error:
            again = error.retry and message.attempts <= len(RETRY_AFTER)
            message.status = RobotMessageStatus.PENDING if again else RobotMessageStatus.FAILED
            message.next_attempt_at = timezone.now() + timedelta(seconds=RETRY_AFTER[message.attempts - 1]) if again else None
            message.error = error.message
            message.save(update_fields=RESULT)
            break  # 钉钉那边有问题，剩下的下一轮再说
        message.status, message.error, message.next_attempt_at = RobotMessageStatus.SENT, "", None
        message.save(update_fields=RESULT)
        sent += 1
    return sent


def failure(payment):
    """申请这条没发到群里的原因；发出去了、还在等着发的，返回空。"""
    messages = [row for row in payment.robot_messages.all() if row.event == RobotEvent.APPLY]
    return messages[-1].error if payment.status == PaymentStatus.APPROVED and messages and messages[-1].status == RobotMessageStatus.FAILED else ""


@transaction.atomic
def resend(request, payment, *, allowed):
    if not allowed:
        raise PermissionDenied("当前账号没有执行此操作的权限。")
    payment = BizPayment.objects.select_for_update().get(pk=payment.pk)
    if not failure(payment):
        raise Conflict("这条不用重发，请刷新页面看看。")
    payment.robot_messages.filter(event=RobotEvent.APPLY, status=RobotMessageStatus.FAILED).update(
        status=RobotMessageStatus.PENDING, attempts=0, next_attempt_at=None, error="", updated_at=timezone.now())
    write_audit_log(object_type="BIZ_PAYMENT", object_id=payment.pk, action="RESEND_TO_GROUP", actor_employee=request.employee, request=request, after_data={})


def payload():
    """地址和密钥不回显，只说填没填。"""
    robot = current()
    last = BizRobotMessage.objects.filter(status__in=[RobotMessageStatus.SENT, RobotMessageStatus.FAILED]).order_by("-updated_at").first()
    return {"enabled": robot.enabled, "configured": bool(robot.webhook_ciphertext and robot.secret_ciphertext),
            "last": last and {"title": last.title, "sent": last.status == RobotMessageStatus.SENT, "error": last.error, "at": last.updated_at}}


@transaction.atomic
def save(request, *, enabled, webhook="", secret=""):
    robot = BizRobot.objects.select_for_update().first() or BizRobot()
    webhook, secret = webhook.strip(), secret.strip()
    if webhook and not dingtalk.WEBHOOK.fullmatch(webhook):
        raise ValidationError({"webhook": "地址不对。要整段复制，以 https://oapi.dingtalk.com/robot/send?access_token= 开头。"})
    if secret and not dingtalk.SECRET.fullmatch(secret):
        raise ValidationError({"secret": "密钥不对，是“加签”下面 SEC 开头的那一串。"})
    try:
        if webhook:
            robot.webhook_ciphertext = encrypt_secret(webhook)
        if secret:
            robot.secret_ciphertext = encrypt_secret(secret)
    except CredentialError:
        raise Conflict("服务器还不能加密保存密钥，请联系管理员。") from None
    if enabled and not (robot.webhook_ciphertext and robot.secret_ciphertext):
        raise ValidationError({"enabled": "先填机器人的地址和密钥，再打开。"})
    robot.enabled = enabled
    robot.save()
    write_audit_log(object_type="BIZ_ROBOT", object_id=robot.pk, action="UPDATE", actor_employee=request.employee, request=request,
                    after_data={"enabled": enabled, "webhook_changed": bool(webhook), "secret_changed": bool(secret)})


def try_out():
    """设置页的“发一条试试”，马上就知道通不通。"""
    robot = current()
    if not (robot.webhook_ciphertext and robot.secret_ciphertext):
        raise ValidationError("先填机器人的地址和密钥，再试。")
    try:
        _deliver(robot, title="ERP 试发", text="ERP 试发：群里能看到这条，机器人就接好了。")
    except dingtalk.RobotError as error:
        raise Conflict(f"没发出去：{error.message}。") from None

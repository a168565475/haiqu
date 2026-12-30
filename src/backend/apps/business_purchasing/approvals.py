"""货款（定金、尾款）走客户自己的钉钉审批：ERP 发起，钉钉里批，这里把结果取回来。

- 申请时先记下来，由通知后台发；钉钉不通也不耽误申请。
- 发完没等到回答的，先去钉钉查有没有这张，没有再发，不会批两张。
- 结果每分钟去问一次，不用钉钉来找我们，所以不用开新网址、不用新依赖。
"""
import re
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.api.exceptions import Conflict
from apps.core.audit import write_audit_log
from apps.wecom.credentials import CredentialError, decrypt_secret, encrypt_secret

from . import approval_form
from .ding_api import DingApp, DingError
from .models import ApprovalStatus, BizApproval, BizApprovalForm, BizDingPerson, BizOrder, BizPayment, PaymentStatus
from .permissions import enabled
from .staff import business_staff

CHANNEL = "DINGTALK"
BATCH = 10
CHECK_EVERY = timedelta(seconds=60)
ABANDONED = timedelta(minutes=5)
RETRY_AFTER = (30, 60, 300, 900)  # 秒
SEARCH_BACK = timedelta(minutes=3)


def current():
    return BizApprovalForm.objects.first() or BizApprovalForm()


def _connected(form):
    return bool(form.client_id and form.secret_ciphertext and form.process_code)


def ready_form():
    """打开了、资料也全，才走钉钉；否则照旧在 ERP 里批。"""
    form = current()
    return form if enabled() and form.enabled and _connected(form) else None


def _app(form):
    try:
        return DingApp(form.client_id, decrypt_secret(form.secret_ciphertext))
    except CredentialError:
        raise DingError("应用密钥读不出来，请重新填") from None


def check_applicant(employee):
    if not BizDingPerson.objects.filter(employee=employee).exists():
        raise ValidationError("ERP 还不知道你是钉钉里的谁，请在采购设置的“钉钉审批”里点“从钉钉读取”，或者加上你的钉钉手机号，再申请。")


def submit(form, payment, order, book, employee):
    """跟付款申请一起存下来。order 要带着产品、购货单位。"""
    erp = approval_form.erp_values(order, payment, book, employee)
    values = approval_form.fill(form.fields, form.mapping, erp, order, payment)
    BizApproval.objects.create(payment=payment, process_code=form.process_code, applicant=employee, values=values)


# ---- 后台：发起 ----

def _person(app, employee):
    person = BizDingPerson.objects.filter(employee=employee).first()
    if person is None:
        raise DingError(f"{employee.display_name}还没跟钉钉里的人对上")
    if not person.ding_user and not person.mobile:  # 换过应用，以前读来的不能用了
        raise DingError(f"{employee.display_name}要重新从钉钉读取")
    if not person.ding_user:
        person.ding_user, person.ding_department = app.find_person(person.mobile)
        person.save(update_fields=["ding_user", "ding_department", "updated_at"])
    return person


def _same(detail, values):
    """钉钉里那张填的和我们发的一样不一样。金额会被它改写成 5 或 5.00，按数比。"""
    def plain(value):
        text = str(value or "").replace(",", "").strip()
        try:
            return str(float(text))
        except ValueError:
            return text
    theirs = {row.get("name"): plain(row.get("value")) for row in detail.get("formComponentValues") or []}
    return all(theirs.get(row["name"]) == plain(row["value"]) for row in values if not row["value"].startswith("["))


def _find(app, approval, person, values):
    """上次没等到回答的那张，钉钉里有没有。有别的对不上的，就让人去看，不自己拿主意。"""
    known = set(BizApproval.objects.exclude(instance_id="").values_list("instance_id", flat=True))
    unknown = [pk for pk in app.recent(approval.process_code, person.ding_user, approval.unsure_since - SEARCH_BACK) if pk not in known]
    for instance_id in unknown:
        if _same(app.instance(instance_id), values):
            return instance_id
    if unknown:
        raise DingError("上次不确定发没发到，钉钉里又有一张内容不一样的，请到钉钉看一眼，没有这笔再重发")
    return ""


def _save(approval, **changes):
    for name, value in changes.items():
        setattr(approval, name, value)
    # 发的这几秒里订单可能被删了，别把旧的关联写回去
    approval.save(update_fields=[*changes, "updated_at"])


def _wanted(approval):
    return approval.payment is not None and approval.payment.status == PaymentStatus.PENDING


def _claim():
    now = timezone.now()
    BizApproval.objects.filter(status=ApprovalStatus.SENDING, updated_at__lt=now - ABANDONED).update(
        status=ApprovalStatus.WAITING, unsure_since=F("updated_at"), updated_at=now)
    with transaction.atomic():
        approval = BizApproval.objects.select_for_update(skip_locked=True, of=("self",)).select_related("payment", "applicant").filter(
            Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now), status=ApprovalStatus.WAITING).first()
        if approval:
            _save(approval, status=ApprovalStatus.SENDING, attempts=approval.attempts + 1)
        return approval


def _start(app, approval):
    if not _wanted(approval) and not approval.unsure_since:
        return _save(approval, status=ApprovalStatus.FINISHED, error="")
    person = _person(app, approval.applicant)
    values = approval_form.rendered(approval.values, person.ding_user, person.ding_department)
    instance_id = _find(app, approval, person, values) if approval.unsure_since else ""
    if not instance_id:
        if not _wanted(approval):
            return _save(approval, status=ApprovalStatus.FINISHED, unsure_since=None, error="")
        _save(approval, unsure_since=timezone.now())  # 先记上：发完这一刻程序断了，下次也知道要先查
        instance_id = app.start(approval.process_code, person.ding_user, person.ding_department, values)
    _save(approval, instance_id=instance_id, status=ApprovalStatus.RUNNING, unsure_since=None, next_attempt_at=None, checked_at=timezone.now(), error="")


def _start_waiting(app):
    for _ in range(BATCH):
        approval = _claim()
        if approval is None:
            return
        searching = approval.unsure_since
        try:
            _start(app, approval)
        except DingError as error:
            again = (error.retry or error.unsure) and approval.attempts <= len(RETRY_AFTER)
            # 钉钉明说没收，就不是“不确定”了；查重时出的错还算不确定
            unsure = approval.unsure_since if error.unsure or searching else None
            _save(approval, status=ApprovalStatus.WAITING if again else ApprovalStatus.FAILED, error=error.message, unsure_since=unsure,
                  next_attempt_at=timezone.now() + timedelta(seconds=RETRY_AFTER[approval.attempts - 1]) if again else None)
            if error.retry or error.unsure:
                return  # 钉钉那边有问题，剩下的下一轮再说


# ---- 后台：取结果 ----

def _decider(detail, result):
    records = [row for row in detail.get("operationRecords") or [] if str(row.get("result")).upper() == result]
    last = records[-1] if records else {}
    person = BizDingPerson.objects.select_related("employee").filter(ding_user=last.get("userId") or None).first()
    return person and person.employee, str(last.get("remark") or "").strip()


@transaction.atomic
def _settle(approval, detail):
    """把钉钉的结果记到付款上。返回有没有结束。"""
    from .payments import record_decision
    status, result = detail.get("status"), str(detail.get("result") or "").lower()
    if status not in ("COMPLETED", "TERMINATED"):
        return False
    found = BizPayment.objects.filter(approval=approval).values_list("pk", "order_id").first()
    if found:
        BizOrder.objects.select_for_update().get(pk=found[1])
        payment = BizPayment.objects.select_for_update().get(pk=found[0])
        if payment.status == PaymentStatus.PENDING:
            if status == "TERMINATED":
                payment.status, payment.reason, action = PaymentStatus.WITHDRAWN, "在钉钉里撤销了", "WITHDRAW"
                payment.save()
            else:
                approved = result == "agree"
                employee, remark = _decider(detail, "AGREE" if approved else "REFUSE")
                record_decision(payment, approved=approved, employee=employee, reason="" if approved else (remark or "钉钉里没同意")[:500],
                                external_id=approval.instance_id)
                action = "APPROVE" if approved else "REJECT"
            write_audit_log(object_type="BIZ_PAYMENT", object_id=payment.pk, action=action, actor_employee=payment.decided_by, after_data={
                "status": payment.status, "amount": str(payment.amount), "order": str(payment.order_id), "reason": payment.reason, "from": "钉钉"})
    _save(approval, status=ApprovalStatus.FINISHED, checked_at=timezone.now(), error="")
    return True


def _check(app, approval):
    if _settle(approval, app.instance(approval.instance_id)):
        return
    if not _wanted(approval):  # 订单删了，钉钉里还在批：撤掉
        app.terminate(approval.instance_id, "ERP 里的订单删了")
        _save(approval, status=ApprovalStatus.FINISHED, checked_at=timezone.now(), error="")
    else:
        _save(approval, checked_at=timezone.now(), error="")


def _check_running(app):
    due = BizApproval.objects.select_related("payment").filter(status=ApprovalStatus.RUNNING).filter(
        Q(checked_at__isnull=True) | Q(checked_at__lte=timezone.now() - CHECK_EVERY)).order_by(F("checked_at").asc(nulls_first=True))
    for approval in due[:BATCH]:
        try:
            _check(app, approval)
        except DingError as error:
            _save(approval, checked_at=timezone.now(), error=error.message)
            if error.retry or error.unsure:
                return


def run():
    """通知后台每几秒叫一次。关掉以后，已经在钉钉里批的照样把结果取回来。"""
    form = current()
    if not enabled() or not _connected(form) or not BizApproval.objects.filter(
            status__in=[ApprovalStatus.WAITING, ApprovalStatus.SENDING, ApprovalStatus.RUNNING]).exists():
        return
    app = _app(form)
    _start_waiting(app)
    _check_running(app)


# ---- 撤回、重发 ----

def revoke(payment, why):
    """钉钉里那张先撤掉，再撤 ERP 里的；撤不掉就不让撤，免得那边批完了照样付钱。"""
    approval = BizApproval.objects.select_for_update().filter(payment=payment).first()
    if approval is None or approval.status == ApprovalStatus.FINISHED:
        return
    if approval.status == ApprovalStatus.SENDING:
        raise Conflict("正在发到钉钉，等几秒再试。")
    try:
        app = None
        if approval.unsure_since and not approval.instance_id:
            app = _app(current())
            person = _person(app, approval.applicant)
            approval.instance_id = _find(app, approval, person, approval_form.rendered(approval.values, person.ding_user, person.ding_department))
        if approval.instance_id:
            (app or _app(current())).terminate(approval.instance_id, why)
    except DingError as error:
        raise Conflict(f"{error.message}。也可以让申请人在钉钉里撤销，这里一分钟内会跟着变。") from None
    _save(approval, instance_id=approval.instance_id, status=ApprovalStatus.FINISHED, unsure_since=None, error="")


def revoke_for_delete(payment):
    """删订单：撤得掉就撤，撤不掉照样删，由后台接着撤。返回要告诉他的话。"""
    if payment.status != PaymentStatus.PENDING or payment.channel != CHANNEL:
        return ""
    try:
        with transaction.atomic():
            revoke(payment, "ERP 里的订单删了")
    except Conflict:
        BizApproval.objects.filter(payment=payment, status=ApprovalStatus.FAILED, unsure_since__isnull=False).update(
            status=ApprovalStatus.WAITING, attempts=0, next_attempt_at=None, updated_at=timezone.now())
        return "钉钉里那笔付款审批还没撤掉，系统会接着撤，也请到钉钉看一眼。"
    return ""


def resend(payment, order, book):
    """多半是设置改好了再发，所以照现在的对照表重新填；上次不确定发没发到的，内容不能变，要靠它去钉钉里找。"""
    approval = BizApproval.objects.select_for_update().filter(payment=payment, status=ApprovalStatus.FAILED).first()
    if approval is None or payment.status != PaymentStatus.PENDING:
        raise Conflict("这笔不用重发，请刷新页面看看。")
    if not approval.unsure_since:
        form = ready_form()
        if form is None:
            raise Conflict("钉钉审批没打开，请撤回以后重新申请。")
        erp = approval_form.erp_values(order, payment, book, approval.applicant)
        _save(approval, process_code=form.process_code, values=approval_form.fill(form.fields, form.mapping, erp, order, payment))
    _save(approval, status=ApprovalStatus.WAITING, attempts=0, next_attempt_at=None, error="")


def state(payment):
    """（页面上写什么，没发成的原因）；不是在钉钉里批的，返回空。"""
    approval = getattr(payment, "approval", None)
    if payment.channel != CHANNEL or payment.status != PaymentStatus.PENDING or approval is None:
        return "", ""
    if approval.status == ApprovalStatus.FAILED:
        return "没发成", approval.error
    return ("钉钉在批" if approval.status == ApprovalStatus.RUNNING else "发送中"), ""


# ---- 设置 ----

def payload():
    form = current()
    people = BizDingPerson.objects.select_related("employee").order_by("employee__display_name")
    failed = BizApproval.objects.exclude(error="").select_related("payment__order").order_by("-updated_at").first()
    return {
        "enabled": form.enabled, "client_id": form.client_id, "configured": bool(form.secret_ciphertext), "process_code": form.process_code,
        "form_name": form.form_name, "fields": form.fields, "mapping": form.mapping,
        "problems": approval_form.problems(form.fields, form.mapping),
        "sources": [{"key": key, "label": label} for key, (label, _kind) in approval_form.SOURCES.items()],
        "allowed": {component: approval_form.allowed_sources(component) for component in sorted(approval_form.FILLABLE)},
        "people": [{"employee_id": str(row.employee_id), "name": row.employee.display_name, "mobile": row.mobile, "found": bool(row.ding_user)} for row in people],
        "failure": failed and {"order_no": failed.payment.order.order_no if failed.payment else "", "error": failed.error, "at": failed.updated_at},
    }


def _audit(request, form, action, **data):
    write_audit_log(object_type="BIZ_APPROVAL_FORM", object_id=form.pk, action=action, actor_employee=request.employee, request=request, after_data=data)


@transaction.atomic
def save(request, *, enabled, client_id, secret, process_code, mapping):
    form = BizApprovalForm.objects.select_for_update().first() or BizApprovalForm()
    client_id, secret, process_code = client_id.strip(), secret.strip(), process_code.strip()
    if client_id != form.client_id:  # 换了公司，人的编号也不一样
        BizDingPerson.objects.update(ding_user="", ding_department="")
    if (client_id, process_code) != (form.client_id, form.process_code):
        form.fields, form.form_name, mapping, enabled = [], "", {}, False
    form.client_id, form.process_code = client_id, process_code
    if secret:
        try:
            form.secret_ciphertext = encrypt_secret(secret)
        except CredentialError:
            raise Conflict("服务器还不能加密保存密钥，请联系管理员。") from None
    form.mapping = approval_form.clean_mapping(form.fields, mapping)
    if enabled:
        if not _connected(form):
            raise ValidationError("先填应用的 Client ID、Client Secret 和模板编号，再打开。")
        if missing := approval_form.problems(form.fields, form.mapping):
            raise ValidationError(f"还不能打开：{missing[0]}")
    form.enabled = enabled
    form.save()
    _audit(request, form, "UPDATE", enabled=enabled, client_id=client_id, process_code=process_code, secret_changed=bool(secret), mapped=len(form.mapping))


def read_form(request):
    """从钉钉读审批单上有哪些格子。原来选好的，格子还在就留着。"""
    form = current()
    if not _connected(form):
        raise ValidationError("先填应用的 Client ID、Client Secret 和模板编号，保存后再读。")
    try:
        name, items = _app(form).read_form(form.process_code)
    except DingError as error:
        raise Conflict(f"没读到：{error.message}。") from None
    fields = approval_form.read_fields(items)
    if not fields:
        raise Conflict("读到了审批单，但上面没有格子，核对一下模板编号。")
    with transaction.atomic():
        form = BizApprovalForm.objects.select_for_update().get(pk=form.pk)
        kinds = {key: field["component"] for key, field, _table in approval_form._pairs(form.fields)}
        kept = {key: form.mapping[key] for key, field, _table in approval_form._pairs(fields)
                if key in form.mapping and kinds.get(key) == field["component"]
                and form.mapping[key].get("text", "") in ("", *field["options"], *([form.mapping[key].get("text", "")] if not field["options"] else []))}
        form.fields, form.form_name = fields, name[:200]
        form.mapping = approval_form.clean_mapping(fields, kept)
        if form.enabled and approval_form.problems(fields, form.mapping):
            form.enabled = False  # 审批单改过，填法对不上了，先关掉，免得发错
        form.save()
        _audit(request, form, "READ_FORM", fields=len(fields), enabled=form.enabled)


@transaction.atomic
def save_people(request, rows):
    wanted = {str(row["employee_id"]): row["mobile"] for row in rows}
    if len(wanted) != len(rows):
        raise ValidationError("同一个人填了两次。")
    mobiles = [mobile for mobile in wanted.values() if mobile]
    if len(set(mobiles)) != len(mobiles):
        raise ValidationError("有两个人的手机号一样。")
    known = {str(row.employee_id): row for row in BizDingPerson.objects.all()}
    # 从钉钉读来的人已经对上了，不用手机号
    if any(not mobile and not (pk in known and known[pk].ding_user) for pk, mobile in wanted.items()):
        raise ValidationError("自己添加的人要填钉钉手机号。")
    BizDingPerson.objects.exclude(employee_id__in=wanted).delete()
    for employee_id, mobile in wanted.items():
        row = known.get(employee_id)
        if row is None:
            BizDingPerson.objects.create(employee_id=employee_id, mobile=mobile)
        elif mobile and row.mobile != mobile:
            row.mobile, row.ding_user, row.ding_department = mobile, "", ""
            row.save()
    write_audit_log(object_type="BIZ_DING_PEOPLE", object_id=request.employee.pk, action="UPDATE", actor_employee=request.employee, request=request,
                    after_data={"count": len(wanted)})


def _plain(name):
    """“张三 Zora”“张三139…”都当张三；没有中文名的按字母比。"""
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", name))
    return chinese if len(chinese) >= 2 else re.sub(r"[\W\d_]", "", name).lower()


def read_people(request):
    """把钉钉里的人读出来，按姓名跟业务部的人对上。同名的不猜。返回没对上的人。"""
    form = current()
    if not (form.client_id and form.secret_ciphertext):
        raise ValidationError("先填应用的 Client ID、Client Secret，保存后再读。")
    try:
        everyone = _app(form).everyone()
    except DingError as error:
        raise Conflict(f"没读到：{error.message}。") from None
    names, staff = {}, {}
    for user, department, name in everyone:
        names.setdefault(_plain(name), []).append((user, department))
    for employee, *_ in business_staff():
        staff.setdefault(_plain(employee.display_name), []).append(employee)
    missing = []
    with transaction.atomic():
        for name, employees in staff.items():
            found = names.get(name, []) if name else []
            if len(employees) > 1 or len(found) != 1:
                why = "有同名的" if len(employees) > 1 or found else "钉钉里没有这个名字"
                missing += [f"{employee.display_name}：{why}" for employee in employees if not BizDingPerson.objects.filter(employee=employee).exclude(ding_user="").exists()]
                continue
            BizDingPerson.objects.update_or_create(employee=employees[0], defaults={"ding_user": found[0][0], "ding_department": found[0][1]})
        write_audit_log(object_type="BIZ_DING_PEOPLE", object_id=request.employee.pk, action="READ", actor_employee=request.employee, request=request,
                        after_data={"read": len(everyone), "missing": len(missing)})
    return missing


def find_people():
    """存完马上去钉钉核对。返回没找到的人和原因；连不上就不再一个个试。"""
    form = current()
    if not _connected(form):
        return []
    missing = []
    try:
        app = _app(form)
        for person in BizDingPerson.objects.filter(ding_user="").exclude(mobile="").select_related("employee"):
            try:
                person.ding_user, person.ding_department = app.find_person(person.mobile)
                person.save(update_fields=["ding_user", "ding_department", "updated_at"])
            except DingError as error:
                missing.append(f"{person.employee.display_name}：{error.message}")
                if error.retry or error.unsure:
                    break
    except DingError as error:
        missing.append(error.message)
    return missing

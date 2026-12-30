from django.http import FileResponse, HttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import HasActiveEmployee
from apps.organizations.models import Employee

from .. import approvals, deletion, files, orders, payments, phrases, records, reminders, review, robot, samples, selectors, settings_services, suppliers
from ..contract_pdf import build_contract_pdf
from ..contract_xlsx import build_contract_xlsx
from ..contracts import contract_filename, contract_snapshot, generate_contract, snapshot_images
from ..export import ORDER_COLUMNS, SAMPLE_COLUMNS, build_sheet
from ..lookup import find_or_404
from ..models import BizPhrase, BizReviewer, BizSample, BizSupplier, BuyerCompany, PaymentStatus, PaymentTerm, StaffAlias
from ..order_checks import contract_problems
from ..pinyin import search_pinyin
from ..permissions import (
    BUSINESS_PURCHASING_PERMISSIONS, CHANGE_ORDER, CHANGE_SUPPLIER, FOLLOW_ORDER, MANAGE_SETTINGS, PAY, VIEW_ORDER, VIEW_SUPPLIER,
    BusinessPurchasingEnabled, can, is_approver, sees_supplier, visible_orders, visible_samples,
)
from ..sample_sheet import build_sample_pdf, build_sample_xlsx, sample_filename
from ..staff import business_staff
from ..workbench import workbench
from . import output
from .masking import without_supplier
from .serializers import (
    RECORD_SERIALIZERS, AliasesWriteSerializer, ApplyPaymentSerializer, ApprovalFormSerializer, DingPeopleSerializer, ApplySampleFeeSerializer, ApproversSerializer, ApprovalStepsSerializer, ApproveSerializer, BuyerWriteSerializer,
    LastPriceQuerySerializer, OrderQuerySerializer, OrderWriteSerializer, PaymentQuerySerializer, PaySerializer, PhraseSerializer,
    ReasonSerializer, ReminderRuleSerializer, RobotSerializer, SampleQuerySerializer, SampleWriteSerializer, SignedContractSerializer, SupplierQuerySerializer, SupplierWriteSerializer, TemplateWriteSerializer,
    UploadSerializer,
)

ANY = tuple(code.split(".", 1)[1] for code in BUSINESS_PURCHASING_PERMISSIONS)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ActionAllowed(BasePermission):
    message = "当前账号没有执行此操作的权限。"

    def has_permission(self, request, view):
        codes = view.permission_map.get(view.action, ())
        return any(can(request, code) for code in ((codes,) if isinstance(codes, str) else codes))


class BaseViewSet(viewsets.GenericViewSet):
    permission_classes = [BusinessPurchasingEnabled, IsAuthenticated, HasActiveEmployee, ActionAllowed]
    pagination_class = StandardPageNumberPagination
    permission_map = {}

    def checked(self, serializer_class, data, **options):
        serializer = serializer_class(data=data, **options)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def masked(self, data):
        return data if sees_supplier(self.request) else without_supplier(data)

    def sheet_of(self, title, columns, rows):
        if not sees_supplier(self.request):
            columns = [column for column in columns if not str(column[1]).startswith("supplier")]
        return build_sheet(title, columns, self.masked(rows))

    def reply(self, data, instance=None, status=200):
        return Response({"data": self.masked(data)}, status=status, headers={"ETag": etag_for_instance(instance)} if instance else None)

    def paged(self, queryset, present):
        return self.get_paginated_response([self.masked(present(row)) for row in self.paginate_queryset(queryset)])


@extend_schema(responses=OpenApiTypes.OBJECT)
class SupplierViewSet(BaseViewSet):
    queryset = BizSupplier.objects.none()
    serializer_class = SupplierWriteSerializer
    permission_map = {"list": VIEW_SUPPLIER, "retrieve": VIEW_SUPPLIER, "create": CHANGE_SUPPLIER, "partial_update": CHANGE_SUPPLIER,
                      "destroy": CHANGE_SUPPLIER}

    def show(self, supplier, status=200):
        return self.reply(output.supplier_payload(self.request, supplier), supplier, status)

    @extend_schema(parameters=[SupplierQuerySerializer])
    def list(self, request):
        rows = suppliers.suppliers(self.checked(SupplierQuerySerializer, request.query_params))
        return self.paged(rows, lambda row: output.supplier_payload(request, row))

    def retrieve(self, request, pk=None):
        return self.show(find_or_404(suppliers.suppliers(), "家供应商", pk=pk))

    def create(self, request):
        return self.show(suppliers.create_supplier(request, self.checked(SupplierWriteSerializer, request.data)), 201)

    def partial_update(self, request, pk=None):
        return self.show(suppliers.update_supplier(request, pk, self.checked(SupplierWriteSerializer, request.data, partial=True)))

    def destroy(self, request, pk=None):
        deletion.delete_supplier(request, pk)
        return Response(status=204)


@extend_schema(responses=OpenApiTypes.OBJECT)
class SettingsViewSet(BaseViewSet):
    queryset = BuyerCompany.objects.none()
    serializer_class = BuyerWriteSerializer
    permission_map = {**dict.fromkeys(("overview", "buyers", "buyer", "template", "aliases", "approvers", "reviewers", "reminders", "send_reminders", "robot", "try_robot", "approval_form", "read_approval_form", "approval_people", "read_approval_people", "add_phrase", "phrase"), MANAGE_SETTINGS),
                      "options": ANY}

    @action(detail=False, methods=["get"], url_path="settings")
    def overview(self, request):
        aliases = StaffAlias.objects.select_related("employee").order_by("employee__display_name")
        return self.reply({
            "buyers": [{**output.buyer_payload(row), "etag": etag_for_instance(row), "seal": output.file_payload(row.seal) if row.seal else None}
                       for row in BuyerCompany.objects.select_related("seal")],
            "template": output.template_payload(settings_services.current_template()),
            "aliases": [{"employee_id": str(row.employee_id), "name": row.employee.display_name, "alias": row.alias} for row in aliases],
            "phrases": [phrases.phrase_payload(row) for row in BizPhrase.objects.all()],
            "approvers": settings_services.approval_names(),
            "dingtalk": approvals.current().enabled,  # 没打开的不给设置，客户不走钉钉
            "reviewers": [str(pk) for pk in BizReviewer.objects.values_list("employee_id", flat=True)],
            # 审批人不一定是业务部的，全公司都能选
            "everyone": [{"id": str(pk), "name": name, "pinyin": search_pinyin(name)} for pk, name in Employee.objects.filter(
                archived_at__isnull=True, status="ACTIVE").order_by("display_name").values_list("pk", "display_name")],
        })

    @action(detail=False, methods=["post"])
    def buyers(self, request):
        buyer = settings_services.save_buyer(self.checked(BuyerWriteSerializer, request.data), request.employee, request)
        return self.reply(output.buyer_payload(buyer), buyer, 201)

    @action(detail=False, methods=["patch", "delete"], url_path=r"buyers/(?P<buyer_id>[0-9a-f-]{36})")
    def buyer(self, request, buyer_id=None):
        if request.method == "DELETE":
            deletion.delete_buyer(request, buyer_id)
            return Response(status=204)
        data = self.checked(BuyerWriteSerializer, request.data, partial=True)
        buyer = settings_services.save_buyer(data, request.employee, request, buyer_id)
        return self.reply(output.buyer_payload(buyer), buyer)

    @extend_schema(request=TemplateWriteSerializer)
    @action(detail=False, methods=["post"])
    def template(self, request):
        data = self.checked(TemplateWriteSerializer, request.data)
        version = settings_services.save_template(data["content"], request.employee, request, data["base_version"])
        return self.reply(output.template_payload(version))

    @extend_schema(request=AliasesWriteSerializer)
    @action(detail=False, methods=["put"], url_path="staff-aliases")
    def aliases(self, request):
        settings_services.save_aliases(self.checked(AliasesWriteSerializer, request.data)["aliases"], request.employee, request)
        return self.reply({"saved": True})

    @extend_schema(request=ApprovalStepsSerializer)
    @action(detail=False, methods=["put"])
    def approvers(self, request):
        """付款分几级批、每级谁批、谁付款。"""
        settings_services.save_approvers(**self.checked(ApprovalStepsSerializer, request.data), employee=request.employee, request=request)
        return self.reply({"saved": True})

    @extend_schema(request=ApproversSerializer)
    @action(detail=False, methods=["put"])
    def reviewers(self, request):
        """谁审盖章合同。"""
        settings_services.save_reviewers(self.checked(ApproversSerializer, request.data)["employee_ids"], request.employee, request)
        return self.reply({"saved": True})

    @extend_schema(request=ReminderRuleSerializer)
    @action(detail=False, methods=["get", "put"])
    def reminders(self, request):
        """设置，和按这个设置今天会发给谁。"""
        if request.method == "PUT":
            settings_services.save_reminder_rule(self.checked(ReminderRuleSerializer, request.data), request.employee, request)
        rule, today = reminders.rule(), timezone.localdate()
        missed = []
        found = reminders.digests(today, rule, missed=missed)
        return self.reply({
            "enabled": rule.enabled, "delivery_days": rule.delivery_days, "invoice_days": rule.invoice_days, "last_run_on": rule.last_run_on,
            "missed": sorted(missed),
            "today": [{"name": person.display_name, "title": title.partition("：")[2], "body": body} for person, title, body in found]})

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path="reminders/send")
    def send_reminders(self, request):
        return self.reply({"sent": reminders.send_today()})

    @extend_schema(request=RobotSerializer)
    @action(detail=False, methods=["get", "put"])
    def robot(self, request):
        """样品费发到哪个钉钉群。"""
        if request.method == "PUT":
            robot.save(request, **self.checked(RobotSerializer, request.data))
        return self.reply(robot.payload())

    @extend_schema(request=ApprovalFormSerializer)
    @action(detail=False, methods=["get", "put"], url_path="approval-form")
    def approval_form(self, request):
        """货款走哪张钉钉审批单，每个格子填什么。"""
        if request.method == "PUT":
            approvals.save(request, **self.checked(ApprovalFormSerializer, request.data))
        return self.reply(approvals.payload())

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path="approval-form/read")
    def read_approval_form(self, request):
        approvals.read_form(request)
        return self.reply(approvals.payload())

    @extend_schema(request=DingPeopleSerializer)
    @action(detail=False, methods=["put"], url_path="approval-people")
    def approval_people(self, request):
        """申请人的钉钉手机号；存完马上去钉钉核对。"""
        approvals.save_people(request, self.checked(DingPeopleSerializer, request.data)["people"])
        return self.reply({"missing": approvals.find_people(), **approvals.payload()})

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path="approval-people/read")
    def read_approval_people(self, request):
        """从钉钉通讯录读人，按姓名对上。"""
        missing = approvals.read_people(request)
        return self.reply({"missing": missing, **approvals.payload()})

    @extend_schema(request=None)
    @action(detail=False, methods=["post"], url_path="robot/test")
    def try_robot(self, request):
        robot.try_out()
        return self.reply({"sent": True})

    @extend_schema(request=PhraseSerializer)
    @action(detail=False, methods=["post"], url_path="phrases")
    def add_phrase(self, request):
        return self.reply(phrases.phrase_payload(phrases.save_phrase(request, self.checked(PhraseSerializer, request.data))), status=201)

    @extend_schema(request=PhraseSerializer)
    @action(detail=False, methods=["put", "delete"], url_path=r"phrases/(?P<phrase_id>[0-9a-f-]{36})")
    def phrase(self, request, phrase_id=None):
        if request.method == "DELETE":
            phrases.delete_phrase(request, phrase_id)
            return Response(status=204)
        return self.reply(phrases.phrase_payload(phrases.save_phrase(request, self.checked(PhraseSerializer, request.data), phrase_id)))

    @action(detail=False, methods=["get"])
    def options(self, request):
        """录入页的下拉。拼音给搜索用。"""
        aliases = dict(StaffAlias.objects.values_list("employee_id", "alias"))
        return self.reply({
            "buyers": [output.buyer_payload(row) for row in BuyerCompany.objects.all()],
            "suppliers": [{"id": str(row.pk), "full_name": row.full_name, "short_name": row.short_name, "pinyin": row.pinyin,
                           "is_disabled": row.is_disabled}
                          for row in BizSupplier.objects.order_by("full_name")],
            "employees": [{"id": str(row.pk), "name": row.display_name, "alias": aliases.get(row.pk, ""), "pinyin": search_pinyin(row.display_name),
                           "jobs": sorted(jobs)} for row, jobs in business_staff()],
            "payment_terms": [{"value": value, "label": label} for value, label in PaymentTerm.choices],
            "template": output.template_payload(settings_services.current_template()),
            # 用得多的在前；太多了下拉也翻不过来
            "phrases": [phrases.phrase_payload(row) for row in BizPhrase.objects.all()[:3000]],
            "me": str(request.employee.pk), "sees_supplier": sees_supplier(request),
        })


@extend_schema(responses=OpenApiTypes.OBJECT)
class FileViewSet(BaseViewSet):
    queryset = BizSupplier.objects.none()
    serializer_class = UploadSerializer
    parser_classes = [MultiPartParser, FormParser]
    permission_map = {"create": (CHANGE_ORDER, FOLLOW_ORDER, CHANGE_SUPPLIER, PAY), "retrieve": (VIEW_ORDER, VIEW_SUPPLIER, PAY)}

    def create(self, request):
        data = self.checked(UploadSerializer, request.data)
        return self.reply(output.file_payload(files.upload(request, data["file"], data["kind"])), status=201)

    @extend_schema(responses=OpenApiTypes.BINARY)
    def retrieve(self, request, pk=None):
        file, path = files.open_for_download(request, pk)
        response = FileResponse(path.open("rb"), content_type=file.content_type, filename=file.original_name,
                                as_attachment=request.query_params.get("download") == "true")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response


@extend_schema(responses=OpenApiTypes.OBJECT)
class OrderViewSet(BaseViewSet):
    queryset = orders.BizOrder.objects.none()
    serializer_class = OrderWriteSerializer
    permission_map = {
        **dict.fromkeys(("list", "retrieve", "contract_pdf", "contract_xlsx", "last_prices", "export"), VIEW_ORDER), "workbench": (VIEW_ORDER, PAY),
        **dict.fromkeys(("create", "update", "destroy", "copy", "cancel", "contracts", "preview", "payments"), CHANGE_ORDER),
        **dict.fromkeys(("complete", "reopen", "signed_contract"), FOLLOW_ORDER),
        **dict.fromkeys(("review_approve", "review_reject"), VIEW_ORDER),
        **dict.fromkeys(("add_record", "remove_record"), (FOLLOW_ORDER, PAY)),
    }

    def find(self, request, pk, code=VIEW_ORDER):
        return find_or_404(orders.loaded(visible_orders(request, code)), "张订单", pk=pk)

    def contract(self, request, pk, number):
        """正式合同上印着供货单位，看不到供应商的人不能下载。"""
        if not sees_supplier(request):
            raise PermissionDenied("合同由采购和客户经理下载。")
        return find_or_404(self.find(request, pk).contracts, "版合同", version_number=number).snapshot

    def show(self, order, status=200):
        return self.reply(output.order_detail(self.request, order), order, status)

    @extend_schema(parameters=[OrderQuerySerializer])
    def list(self, request):
        return self.paged(selectors.order_list(request, self.checked(OrderQuerySerializer, request.query_params)), output.order_row)

    def retrieve(self, request, pk=None):
        return self.show(self.find(request, pk))

    def create(self, request):
        return self.show(orders.save_order(request, self.checked(OrderWriteSerializer, request.data)), 201)

    def update(self, request, pk=None):
        return self.show(orders.save_order(request, self.checked(OrderWriteSerializer, request.data), pk))

    def destroy(self, request, pk=None):
        notice = deletion.delete_order(request, pk)
        return self.reply({"notice": notice}) if notice else Response(status=204)

    @action(detail=True, methods=["get"], url_path="copy")
    def copy(self, request, pk=None):
        """给出一份没保存的新单内容；原单不动。"""
        content = output.order_content(self.find(request, pk, CHANGE_ORDER), copying=True)
        if not can(request, FOLLOW_ORDER):
            content["supplier"] = None  # 供应商由采购来选
        return self.reply(content)

    @extend_schema(request=ReasonSerializer)
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self.show(orders.change_status(request, pk, "complete"))

    @extend_schema(request=ReasonSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self.show(orders.change_status(request, pk, "cancel", self.checked(ReasonSerializer, request.data)["reason"]))

    @extend_schema(request=ReasonSerializer)
    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        return self.show(orders.change_status(request, pk, "reopen", self.checked(ReasonSerializer, request.data)["reason"]))

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def contracts(self, request, pk=None):
        generate_contract(request, pk)
        return self.show(self.find(request, pk))

    @extend_schema(request=SignedContractSerializer)
    @action(detail=True, methods=["post"], url_path="signed-contract")
    def signed_contract(self, request, pk=None):
        """传供应商盖过章的合同，交经理审核。"""
        review.submit(request, pk, self.checked(SignedContractSerializer, request.data)["file_ids"])
        return self.show(self.find(request, pk))

    @extend_schema(request=None)
    @action(detail=True, methods=["post"], url_path="review/approve")
    def review_approve(self, request, pk=None):
        review.decide(request, pk, approved=True)
        return self.show(self.find(request, pk))

    @extend_schema(request=ReasonSerializer)
    @action(detail=True, methods=["post"], url_path="review/reject")
    def review_reject(self, request, pk=None):
        review.decide(request, pk, approved=False, reason=self.checked(ReasonSerializer, request.data)["reason"])
        return self.show(self.find(request, pk))

    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        order = self.find(request, pk, CHANGE_ORDER)
        snapshot = contract_snapshot(order)
        if not sees_supplier(request):
            snapshot["supplier"] = snapshot["supplier_short"] = ""
        response = _download(build_contract_pdf(snapshot, snapshot_images(snapshot), preview=True), "预览.pdf", "application/pdf", inline=True)
        response["X-Contract-Problems"] = str(len(contract_problems(order)))
        return response

    @action(detail=True, methods=["get"], url_path=r"contracts/(?P<number>\d+)/pdf")
    def contract_pdf(self, request, pk=None, number=None):
        snapshot = self.contract(request, pk, number)
        return _download(build_contract_pdf(snapshot, snapshot_images(snapshot)), contract_filename(snapshot, "pdf"), "application/pdf",
                         inline=request.query_params.get("inline") == "true")

    @action(detail=True, methods=["get"], url_path=r"contracts/(?P<number>\d+)/xlsx")
    def contract_xlsx(self, request, pk=None, number=None):
        snapshot = self.contract(request, pk, number)
        return _download(build_contract_xlsx(snapshot, snapshot_images(snapshot)), contract_filename(snapshot, "xlsx"), XLSX)

    @extend_schema(request=ApplyPaymentSerializer)
    @action(detail=True, methods=["post"], url_path="payments")
    def payments(self, request, pk=None):
        payments.apply_for_order(request, pk, self.checked(ApplyPaymentSerializer, request.data))
        return self.show(self.find(request, pk))

    @extend_schema(request=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path=r"records/(?P<kind>shipment|invoice|adjustment|refund)")
    def add_record(self, request, pk=None, kind=None):
        records.add_record(request, pk, kind, self.checked(RECORD_SERIALIZERS[kind], request.data))
        return self.show(self.find(request, pk))

    @action(detail=True, methods=["delete"], url_path=r"records/(?P<kind>shipment|invoice|adjustment|refund)/(?P<record_id>[0-9a-f-]{36})")
    def remove_record(self, request, pk=None, kind=None, record_id=None):
        records.remove_record(request, pk, kind, record_id)
        return self.show(self.find(request, pk))

    @extend_schema(parameters=[OrderQuerySerializer], responses=OpenApiTypes.BINARY)
    @action(detail=False, methods=["get"])
    def export(self, request):
        rows = selectors.order_list(request, self.checked(OrderQuerySerializer, request.query_params))
        return _download(self.sheet_of("下单付款登记", ORDER_COLUMNS, [output.order_row(row) for row in rows]), "下单付款登记.xlsx", XLSX)

    @action(detail=False, methods=["get"])
    def workbench(self, request):
        return self.reply(workbench(request))

    @extend_schema(parameters=[LastPriceQuerySerializer])
    @action(detail=False, methods=["get"], url_path="last-prices")
    def last_prices(self, request):
        query = self.checked(LastPriceQuerySerializer, request.query_params)
        return self.reply(selectors.last_prices(request, query.get("supplier"), query["product_name"], query.get("exclude_order")))


class PaymentPageAllowed(BasePermission):
    """能看订单的、财务、名单里的审批人都能打开付款页；每一步能不能做由 payments.py 判断。"""

    message = "当前账号没有执行此操作的权限。"

    def has_permission(self, request, view):
        return can(request, VIEW_ORDER) or can(request, PAY) or is_approver(request)


@extend_schema(responses=OpenApiTypes.OBJECT)
class PaymentViewSet(BaseViewSet):
    queryset = orders.BizOrder.objects.none()
    serializer_class = ReasonSerializer
    permission_classes = [BusinessPurchasingEnabled, IsAuthenticated, HasActiveEmployee, PaymentPageAllowed]

    def show(self, request, pk):
        row = find_or_404(payments.loaded(payments.visible_payments(request)), "笔付款", pk=pk)
        return self.reply(output.payment_payload(request, row), row)

    @extend_schema(parameters=[PaymentQuerySerializer])
    def list(self, request):
        query = self.checked(PaymentQuerySerializer, request.query_params)
        visible = payments.visible_payments(request)
        response = self.paged(selectors.payment_list(visible, query, by_supplier=sees_supplier(request)), lambda row: output.payment_payload(request, row))
        response.data["counts"] = {status: visible.filter(status=status).count() for status in (PaymentStatus.PENDING, PaymentStatus.APPROVED)}
        return response

    @extend_schema(request=ApproveSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        payments.decide(request, pk, approved=True, payer=self.checked(ApproveSerializer, request.data)["payer"])
        return self.show(request, pk)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        payments.decide(request, pk, approved=False, reason=self.checked(ReasonSerializer, request.data)["reason"])
        return self.show(request, pk)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        payments.withdraw(request, pk)
        return self.show(request, pk)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def resend(self, request, pk=None):
        payments.resend(request, pk)
        return self.show(request, pk)

    @extend_schema(request=PaySerializer)
    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        payments.pay(request, pk, **self.checked(PaySerializer, request.data))
        return self.show(request, pk)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def undo(self, request, pk=None):
        payments.undo_payment(request, pk)
        return self.show(request, pk)


@extend_schema(responses=OpenApiTypes.OBJECT)
class SampleViewSet(BaseViewSet):
    queryset = BizSample.objects.none()
    serializer_class = SampleWriteSerializer
    permission_map = {
        **dict.fromkeys(("list", "retrieve", "export", "sheet"), VIEW_ORDER),
        **dict.fromkeys(("create", "update", "destroy", "payments", "offset_orders"), CHANGE_ORDER),
    }

    def find(self, request, pk):
        return find_or_404(samples.loaded(visible_samples(request)), "张样品单", pk=pk)

    def show(self, sample, status=200):
        return self.reply(output.sample_payload(self.request, sample), sample, status)

    @extend_schema(parameters=[SampleQuerySerializer])
    def list(self, request):
        rows = samples.sample_list(request, self.checked(SampleQuerySerializer, request.query_params))
        return self.paged(rows, lambda row: output.sample_payload(request, row))

    def retrieve(self, request, pk=None):
        return self.show(self.find(request, pk))

    def create(self, request):
        return self.show(samples.save_sample(request, self.checked(SampleWriteSerializer, request.data)), 201)

    def update(self, request, pk=None):
        return self.show(samples.save_sample(request, self.checked(SampleWriteSerializer, request.data), pk))

    def destroy(self, request, pk=None):
        deletion.delete_sample(request, pk)
        return Response(status=204)

    @extend_schema(request=ApplySampleFeeSerializer)
    @action(detail=True, methods=["post"], url_path="payments")
    def payments(self, request, pk=None):
        payments.apply_for_sample(request, pk, self.checked(ApplySampleFeeSerializer, request.data))
        return self.show(self.find(request, pk))

    @action(detail=True, methods=["get"], url_path="offset-orders")
    def offset_orders(self, request, pk=None):
        rows = samples.offset_choices(request, self.find(request, pk)).prefetch_related("products")
        return self.reply([{"id": str(row.pk), "order_no": row.order_no, "product_name": "、".join(product.name for product in row.products.all())} for row in rows])

    @extend_schema(responses=OpenApiTypes.BINARY)
    @action(detail=True, methods=["get"], url_path=r"sheet/(?P<extension>pdf|xlsx)")
    def sheet(self, request, pk=None, extension=None):
        sample = self.find(request, pk)
        if extension == "pdf":
            return _download(build_sample_pdf(sample), sample_filename(sample, "pdf"), "application/pdf", inline=request.query_params.get("inline") == "true")
        return _download(build_sample_xlsx(sample), sample_filename(sample, "xlsx"), XLSX)

    @extend_schema(parameters=[SampleQuerySerializer], responses=OpenApiTypes.BINARY)
    @action(detail=False, methods=["get"])
    def export(self, request):
        rows = samples.sample_list(request, self.checked(SampleQuerySerializer, request.query_params))
        return _download(self.sheet_of("样品登记", SAMPLE_COLUMNS, [output.sample_payload(request, row) for row in rows]), "样品登记.xlsx", XLSX)


def _download(content, filename, content_type, *, inline=False):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = content_disposition_header(not inline, filename)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response

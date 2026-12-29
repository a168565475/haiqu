from django.http import FileResponse, HttpResponse
from django.utils.http import content_disposition_header
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from apps.core.api.concurrency import etag_for_instance
from apps.core.api.pagination import StandardPageNumberPagination
from apps.core.api.permissions import HasActiveEmployee

from .. import files, orders, phrases, selectors, settings_services, suppliers
from ..contract_pdf import build_contract_pdf
from ..contract_xlsx import build_contract_xlsx
from ..contracts import contract_filename, contract_snapshot, generate_contract, save_original, snapshot_images
from ..lookup import find_or_404
from ..models import BizPhrase, BizSupplier, BuyerCompany, PaymentTerm, StaffAlias
from ..order_checks import contract_problems
from ..pinyin import search_pinyin
from ..permissions import (
    BUSINESS_PURCHASING_PERMISSIONS, CHANGE_ORDER, CHANGE_SUPPLIER, FOLLOW_ORDER, MANAGE_SETTINGS, VIEW_ORDER, VIEW_SUPPLIER,
    BusinessPurchasingEnabled, can, visible_orders,
)
from ..staff import business_staff
from ..workbench import workbench
from . import output
from .serializers import (
    AliasesWriteSerializer, BuyerWriteSerializer, LastPriceQuerySerializer, OrderQuerySerializer, OrderWriteSerializer,
    OriginalSerializer, PhraseSerializer, ReasonSerializer, SupplierQuerySerializer, SupplierWriteSerializer, TemplateWriteSerializer, UploadSerializer,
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

    def reply(self, data, instance=None, status=200):
        return Response({"data": data}, status=status, headers={"ETag": etag_for_instance(instance)} if instance else None)

    def paged(self, queryset, present):
        return self.get_paginated_response([present(row) for row in self.paginate_queryset(queryset)])


@extend_schema(responses=OpenApiTypes.OBJECT)
class SupplierViewSet(BaseViewSet):
    queryset = BizSupplier.objects.none()
    serializer_class = SupplierWriteSerializer
    permission_map = {"list": VIEW_SUPPLIER, "retrieve": VIEW_SUPPLIER, "create": CHANGE_SUPPLIER, "partial_update": CHANGE_SUPPLIER}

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


@extend_schema(responses=OpenApiTypes.OBJECT)
class SettingsViewSet(BaseViewSet):
    queryset = BuyerCompany.objects.none()
    serializer_class = BuyerWriteSerializer
    permission_map = {**dict.fromkeys(("overview", "buyers", "buyer", "template", "aliases", "add_phrase", "phrase"), MANAGE_SETTINGS),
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
        })

    @action(detail=False, methods=["post"])
    def buyers(self, request):
        buyer = settings_services.save_buyer(self.checked(BuyerWriteSerializer, request.data), request.employee, request)
        return self.reply(output.buyer_payload(buyer), buyer, 201)

    @action(detail=False, methods=["patch"], url_path=r"buyers/(?P<buyer_id>[0-9a-f-]{36})")
    def buyer(self, request, buyer_id=None):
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
                           "is_sales": is_sales, "is_middle": is_middle} for row, is_sales, is_middle in business_staff()],
            "payment_terms": [{"value": value, "label": label} for value, label in PaymentTerm.choices],
            "template": output.template_payload(settings_services.current_template()),
            # 用得多的在前；太多了下拉也翻不过来
            "phrases": [phrases.phrase_payload(row) for row in BizPhrase.objects.all()[:3000]],
            "me": str(request.employee.pk),
        })


@extend_schema(responses=OpenApiTypes.OBJECT)
class FileViewSet(BaseViewSet):
    queryset = BizSupplier.objects.none()
    serializer_class = UploadSerializer
    parser_classes = [MultiPartParser, FormParser]
    permission_map = {"create": (CHANGE_ORDER, FOLLOW_ORDER, CHANGE_SUPPLIER), "retrieve": (VIEW_ORDER, VIEW_SUPPLIER)}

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
        **dict.fromkeys(("list", "retrieve", "contract_pdf", "contract_xlsx", "last_prices", "workbench"), VIEW_ORDER),
        **dict.fromkeys(("create", "update", "destroy", "copy", "cancel", "contracts", "preview"), CHANGE_ORDER),
        **dict.fromkeys(("complete", "reopen", "original"), FOLLOW_ORDER),
    }

    def find(self, request, pk, code=VIEW_ORDER):
        return find_or_404(orders.loaded(visible_orders(request, code)), "张订单", pk=pk)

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
        orders.delete_draft(request, pk)
        return Response(status=204)

    @action(detail=True, methods=["get"], url_path="copy")
    def copy(self, request, pk=None):
        """给出一份没保存的新单内容；原单不动。"""
        return self.reply(output.order_content(self.find(request, pk, CHANGE_ORDER), copying=True))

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

    @extend_schema(request=OriginalSerializer)
    @action(detail=True, methods=["post"])
    def original(self, request, pk=None):
        data = self.checked(OriginalSerializer, request.data)
        return self.show(save_original(request, pk, data["received_on"], data["file_ids"]))

    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        order = self.find(request, pk, CHANGE_ORDER)
        snapshot = contract_snapshot(order)
        response = _download(build_contract_pdf(snapshot, snapshot_images(snapshot), preview=True), "预览.pdf", "application/pdf", inline=True)
        response["X-Contract-Problems"] = str(len(contract_problems(order)))
        return response

    @action(detail=True, methods=["get"], url_path=r"contracts/(?P<number>\d+)/pdf")
    def contract_pdf(self, request, pk=None, number=None):
        snapshot = find_or_404(self.find(request, pk).contracts, "版合同", version_number=number).snapshot
        return _download(build_contract_pdf(snapshot, snapshot_images(snapshot)), contract_filename(snapshot, "pdf"), "application/pdf",
                         inline=request.query_params.get("inline") == "true")

    @action(detail=True, methods=["get"], url_path=r"contracts/(?P<number>\d+)/xlsx")
    def contract_xlsx(self, request, pk=None, number=None):
        snapshot = find_or_404(self.find(request, pk).contracts, "版合同", version_number=number).snapshot
        return _download(build_contract_xlsx(snapshot, snapshot_images(snapshot)), contract_filename(snapshot, "xlsx"), XLSX)

    @action(detail=False, methods=["get"])
    def workbench(self, request):
        return self.reply(workbench(request))

    @extend_schema(parameters=[LastPriceQuerySerializer])
    @action(detail=False, methods=["get"], url_path="last-prices")
    def last_prices(self, request):
        query = self.checked(LastPriceQuerySerializer, request.query_params)
        return self.reply(selectors.last_prices(request, query.get("supplier"), query["product_name"], query.get("exclude_order")))


def _download(content, filename, content_type, *, inline=False):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = content_disposition_header(not inline, filename)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response

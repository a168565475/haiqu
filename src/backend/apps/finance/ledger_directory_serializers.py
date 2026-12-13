from drf_spectacular.utils import inline_serializer
from rest_framework import serializers

from .supplier_ledger_serializers import SupplierLedgerPageMetaSerializer


class DirectoryEntryQuery(serializers.Serializer):
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    year = serializers.RegexField(r"^[0-9]{4}$", required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)
    kind = serializers.ChoiceField(choices=("goods", "invoice", "payment", "balance"), required=False)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.ChoiceField(choices=(20, 50, 100), required=False)

    def validate(self, attrs):
        if "month" in attrs and "year" not in attrs:
            raise serializers.ValidationError({"year": "按月查询时请选择年份。"})
        return attrs


def text_fields(names):
    return {name: serializers.CharField(allow_blank=True, allow_null=True) for name in names.split()}


DIRECTORY_RESPONSE = inline_serializer("LedgerDirectoryPage", fields={
    "data": inline_serializer("LedgerDirectoryParty", many=True, fields={
        **text_fields("code name category material terms note payable party_number party_type"),
        "years": serializers.DictField(child=inline_serializer("LedgerDirectoryYear", fields=text_fields(
            "goods invoiced dated_invoiced paid balance source_goods source_paid source_balance"))),
        "months": serializers.DictField(child=serializers.CharField(allow_null=True)),
        "settlements": serializers.DictField(child=inline_serializer("LedgerDirectorySettlement", fields=text_fields(
            "requested paid source_paid planned note month_paid review_note source_matches"))),
        "party_id": serializers.UUIDField(allow_null=True),
        "row_count": serializers.IntegerField(),
        "source_row": serializers.IntegerField(),
    }),
    "meta": inline_serializer("LedgerDirectoryMeta", fields={
        "schema_version": serializers.IntegerField(), "source_name": serializers.CharField(),
        "source_sha256": serializers.CharField(), "total": serializers.IntegerField(),
        "reserved_codes": serializers.ListField(child=serializers.CharField()),
        "totals": inline_serializer("LedgerDirectoryTotals", fields={
            "payable": serializers.CharField(),
            "settlements": serializers.DictField(child=inline_serializer("LedgerDirectorySettlementTotals", fields={
                key: serializers.CharField() for key in ("requested", "source_paid", "planned", "paid")
            })),
        }),
    }),
})


class DirectoryEntryMeta(SupplierLedgerPageMetaSerializer):
    code = serializers.CharField()
    name = serializers.CharField()
    directory_invoiced = serializers.CharField(required=False, allow_null=True)
    detail_invoiced = serializers.CharField(required=False, allow_null=True)


DIRECTORY_ENTRIES_RESPONSE = inline_serializer("LedgerDirectoryEntries", fields={
    "data": inline_serializer("LedgerDirectoryEntry", many=True, fields={
        "source_row": serializers.IntegerField(),
        **text_fields("business_date source_business_date document_number task_number item specification "
                      "quantity quantity_label color shape length width stock_length measure_label measure "
                      "unit_price goods balance_goods invoice_date invoice_number invoiced payment_date "
                      "source_payment_date paid fee balance note review_note handling balance_basis"),
    }),
    "meta": DirectoryEntryMeta(),
})

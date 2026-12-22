from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import FinanceAccountViewSet
from .subject_views import AccountingSubjectViewSet, SubjectTreeViewSet
from .statement_views import ReceivableStatementViewSet
from .source_views import FinanceSourceTaskViewSet
from .receipt_views import ReceiptAccountOptionsViewSet, ReceiptStatementViewSet, ReceiptUploadViewSet, ReceiptViewSet
from .purchase_payable_views import PurchasePayableViewSet
from .outsource_payable_api import OutsourcePayableViewSet
from .manual_payable_views import ManualPayableViewSet
from .historical_payable_api import HistoricalPayableViewSet
from .opening_adjustment_api import OpeningPayableViewSet, PayableAdjustmentViewSet
from .supplier_invoice_api import SupplierInvoiceViewSet
from .supplier_ledger_views import SupplierLedgerViewSet
from .supplier_payment_views import SupplierPaymentApplicationViewSet, SupplierPaymentViewSet

router = SimpleRouter()
router.register("accounts", FinanceAccountViewSet, basename="finance-account")
router.register("subjects", AccountingSubjectViewSet, basename="finance-subject")
router.register("subject-tree", SubjectTreeViewSet, basename="finance-subject-tree")
router.register("statements", ReceivableStatementViewSet, basename="finance-statement")
router.register("source-tasks", FinanceSourceTaskViewSet, basename="finance-source-task")
router.register("receipts", ReceiptViewSet, basename="finance-receipt")
router.register("receipt-uploads", ReceiptUploadViewSet, basename="finance-receipt-upload")
router.register("account-options", ReceiptAccountOptionsViewSet, basename="finance-receipt-account-options")
router.register("purchase-payables", PurchasePayableViewSet, basename="finance-purchase-payable")
router.register("outsource-payables", OutsourcePayableViewSet, basename="finance-outsource-payable")
router.register("manual-payables", ManualPayableViewSet, basename="finance-manual-payable")
router.register("historical-payables", HistoricalPayableViewSet, basename="finance-historical-payable")
router.register("opening-payables", OpeningPayableViewSet, basename="finance-opening-payable")
router.register("payable-adjustments", PayableAdjustmentViewSet, basename="finance-payable-adjustment")
router.register("supplier-invoices", SupplierInvoiceViewSet, basename="finance-supplier-invoice")
router.register("supplier-ledger", SupplierLedgerViewSet, basename="finance-supplier-ledger")
router.register("supplier-payments", SupplierPaymentViewSet, basename="finance-supplier-payment")
router.register("supplier-payment-applications", SupplierPaymentApplicationViewSet, basename="finance-supplier-payment-application")
urlpatterns = [
    path("statements/<uuid:pk>/receipts/", ReceiptStatementViewSet.as_view({"get": "receipts"}), name="finance-statement-receipts"),
    path("statements/<uuid:pk>/available-deposits/", ReceiptStatementViewSet.as_view({"get": "available_deposits"}), name="finance-statement-available-deposits"),
] + router.urls

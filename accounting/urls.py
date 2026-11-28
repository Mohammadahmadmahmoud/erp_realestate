from django.urls import path

from contracts.models import Commission
from core.columns import Col
from core.crud import crud_urls
from . import filters, forms, views
from .models import BankAccount, PaymentVoucher, Receipt

app_name = "accounting"


def receipts_summary(qs):
    valid = qs.filter(status="valid")
    from django.db.models import Sum
    return [("إجمالي المقبوضات (السارية)", valid.aggregate(s=Sum("amount"))["s"] or 0)]


def payments_summary(qs):
    from django.db.models import Sum
    return [("إجمالي المصروفات (السارية)", qs.filter(status="valid").aggregate(s=Sum("amount"))["s"] or 0)]


urlpatterns = [
    path("receipts/new/", views.ReceiptCreate.as_view(), name="receipt_create"),
    path("receipts/<int:pk>/print/", views.ReceiptPrint.as_view(), name="receipt_print"),
    path("receipts/<int:pk>/cancel/", views.ReceiptCancel.as_view(), name="receipt_cancel"),
    path("api/contract/<int:pk>/open/", views.contract_open_installments, name="contract_open"),
    path("payments/new/", views.PaymentCreate.as_view(), name="payment_create"),
    path("payments/<int:pk>/print/", views.PaymentPrint.as_view(), name="payment_print"),
    path("payments/<int:pk>/cancel/", views.PaymentCancel.as_view(), name="payment_cancel"),
    path("reports/", views.ReportsIndex.as_view(), name="reports"),
    path("reports/overdue/", views.OverdueReport.as_view(), name="report_overdue"),
    path("reports/collections/", views.CollectionsReport.as_view(), name="report_collections"),
    path("reports/owner-statement/", views.OwnerStatement.as_view(), name="report_owner"),
    path("reports/vat/", views.VatReport.as_view(), name="report_vat"),
]

urlpatterns += crud_urls(
    base="receipts", name="receipt", model=Receipt, form=forms.ReceiptForm, filterset=filters.ReceiptFilter,
    module="accounting", title="سندات القبض", singular="سند القبض", detail_view=views.ReceiptDetail.as_view(),
    can_add=False, can_edit=False, can_delete=False, summary=receipts_summary,
    select=("tenant", "contract", "bank_account"),
    columns=[Col("السند", "number", link=True), Col("التاريخ", "date", "date"),
             Col("المستأجر", "tenant.name", sub="contract.number"),
             Col("الغرض", "purpose", "badge", label_accessor="get_purpose_display"),
             Col("الطريقة", "method", sub="bank_account.bank_name"),
             Col("المبلغ", "amount", "money"),
             Col("الحالة", "status", "badge")],
)
urlpatterns += crud_urls(
    base="payments", name="payment", model=PaymentVoucher, form=forms.PaymentForm, filterset=filters.PaymentFilter,
    module="accounting", title="سندات الصرف", singular="سند الصرف", detail_view=views.PaymentDetail.as_view(),
    can_add=False, can_edit=False, can_delete=False, summary=payments_summary, select=("owner", "bank_account"),
    columns=[Col("السند", "number", link=True), Col("التاريخ", "date", "date"),
             Col("النوع", "payee_type", "badge", label_accessor="get_payee_type_display"),
             Col("المستفيد", "payee_display"), Col("الطريقة", "method", sub="bank_account.bank_name"),
             Col("المبلغ", "amount", "money"), Col("الحالة", "status", "badge")],
)
urlpatterns += crud_urls(
    base="commissions", name="commission", model=Commission, form=None, filterset=filters.CommissionFilter,
    module="accounting", title="عمولات السماسرة", singular="العمولة", detail_view=views.CommissionDetail.as_view(),
    can_add=False, can_edit=False, can_delete=False, select=("broker", "contract", "contract__tenant", "contract__unit__property"),
    columns=[Col("السمسار", "broker.name", link=True), Col("العقد", "contract.number", sub="contract.tenant.name"),
             Col("العقار", "contract.unit.property.name", sub="contract.unit.unit_number"),
             Col("المبلغ", "amount", "money"), Col("الحالة", "status", "badge"),
             Col("تاريخ الدفع", "paid_date", "date"), Col("", "actions_html", "html", export=False)],
    summary=lambda qs: [("غير مدفوعة", sum((c.amount for c in qs.filter(status="unpaid")), 0)),
                        ("مدفوعة", sum((c.amount for c in qs.filter(status="paid")), 0))],
)
urlpatterns += crud_urls(
    base="banks", name="bank", model=BankAccount, form=forms.BankAccountForm, filterset=filters.BankFilter,
    module="accounting", title="الحسابات البنكية", singular="الحساب البنكي", detail_view=views.BankDetail.as_view(),
    columns=[Col("البنك", "bank_name", link=True, sub="account_name"), Col("رقم الحساب", "account_number"),
             Col("IBAN", "iban"), Col("العملة", "currency"), Col("الرصيد الحالي", "balance", "money"),
             Col("نشط", "is_active", "bool")],
    fieldsets=[("بيانات الحساب", ["bank_name", "account_name", "account_number", "iban", "swift", "currency"]),
               ("الرصيد", ["opening_balance", "is_active"]), ("ملاحظات", ["notes"])],
)

import django_filters as df

from contracts.models import Commission
from core.filters import SearchFilterSet, date_filter
from parties.models import Broker, Tenant
from properties.models import Owner, Property
from .models import BankAccount, PaymentVoucher, Receipt, METHODS


class ReceiptFilter(SearchFilterSet):
    search_fields = ("number", "tenant__name", "contract__number", "reference_no", "cheque_no", "notes")
    property = df.ModelChoiceFilter(label="العقار", field_name="contract__unit__property", queryset=Property.objects.all())
    tenant = df.ModelChoiceFilter(label="المستأجر", queryset=Tenant.objects.all())
    bank_account = df.ModelChoiceFilter(label="الحساب البنكي", queryset=BankAccount.objects.all())
    date_from = date_filter("date", "gte", "من تاريخ")
    date_to = date_filter("date", "lte", "إلى تاريخ")

    class Meta:
        model = Receipt
        fields = ["method", "purpose", "status"]


class PaymentFilter(SearchFilterSet):
    search_fields = ("number", "payee_name", "owner__name", "commission__broker__name", "reference_no", "description")
    bank_account = df.ModelChoiceFilter(label="الحساب البنكي", queryset=BankAccount.objects.all())
    date_from = date_filter("date", "gte", "من تاريخ")
    date_to = date_filter("date", "lte", "إلى تاريخ")

    class Meta:
        model = PaymentVoucher
        fields = ["payee_type", "method", "status"]


class CommissionFilter(SearchFilterSet):
    search_fields = ("broker__name", "contract__number", "contract__tenant__name", "contract__unit__property__name")
    broker = df.ModelChoiceFilter(label="السمسار", queryset=Broker.objects.all())

    class Meta:
        model = Commission
        fields = ["status"]


class BankFilter(SearchFilterSet):
    search_fields = ("bank_name", "account_name", "account_number", "iban")

    class Meta:
        model = BankAccount
        fields = ["is_active"]

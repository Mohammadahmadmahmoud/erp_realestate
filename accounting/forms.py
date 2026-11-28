import json

from django import forms

from contracts.models import Commission, Contract
from core.forms import StyledModelForm, style_form
from core.filters import SearchFilterSet, date_filter
from maintenance.models import MaintenanceInvoice
from parties.models import Tenant
from properties.models import Owner, Property
from .models import BankAccount, PaymentVoucher, Receipt


class BankAccountForm(StyledModelForm):
    class Meta:
        model = BankAccount
        fields = ["bank_name", "account_name", "account_number", "iban", "swift", "currency", "opening_balance",
                  "is_active", "notes"]


class ReceiptForm(StyledModelForm):
    class Meta:
        model = Receipt
        fields = ["date", "contract", "tenant", "purpose", "method", "bank_account", "reference_no", "cheque_no",
                  "cheque_date", "cheque_bank", "amount", "notes"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["contract"].queryset = Contract.objects.exclude(status="draft").select_related("tenant", "unit__property")
        self.fields["contract"].label_from_instance = lambda c: f"{c.number} — {c.tenant} — {c.unit}"
        self.fields["contract"].required = False
        self.fields["tenant"].required = False
        self.fields["bank_account"].queryset = BankAccount.objects.filter(is_active=True)
        self.fields["bank_account"].required = False
        self.fields["bank_account"].help_text = "إلزامي عند اختيار «تحويل بنكي»"

    def clean(self):
        data = super().clean()
        c, t = data.get("contract"), data.get("tenant")
        if c and not t:
            data["tenant"] = c.tenant
            self.instance.tenant = c.tenant
        elif not c and not t:
            self.add_error("tenant", "اختر المستأجر أو العقد")
        if data.get("purpose") == "rent" and not c:
            self.add_error("contract", "اختر العقد لسداد دفعة إيجار")
        return data


class PaymentForm(StyledModelForm):
    class Meta:
        model = PaymentVoucher
        fields = ["date", "payee_type", "owner", "commission", "maintenance_invoice", "payee_name", "method",
                  "bank_account", "reference_no", "amount", "description"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        f = self.fields
        for n in ("owner", "commission", "maintenance_invoice", "bank_account"):
            f[n].required = False
        f["payee_name"].required = False
        f["commission"].queryset = Commission.objects.filter(status="unpaid").select_related("broker", "contract")
        f["commission"].label_from_instance = lambda c: f"{c.broker} — {c.contract.number} — {c.amount:,.2f}"
        f["maintenance_invoice"].queryset = MaintenanceInvoice.objects.filter(payment_status="unpaid").select_related("category", "property")
        f["maintenance_invoice"].label_from_instance = lambda i: f"{i.number} — {i.category} — {i.property.name} — {i.total:,.2f}"
        f["bank_account"].queryset = BankAccount.objects.filter(is_active=True)
        f["bank_account"].help_text = "إلزامي عند اختيار «تحويل بنكي»"
        self.amounts = json.dumps({
            "commission": {str(c.pk): str(c.amount) for c in f["commission"].queryset},
            "maintenance_invoice": {str(i.pk): str(i.total) for i in f["maintenance_invoice"].queryset},
        })


class ReportForm(forms.Form):
    date_from = forms.DateField(label="من تاريخ", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="إلى تاريخ", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    owner = forms.ModelChoiceField(label="المالك", queryset=Owner.objects.all(), required=False)
    property = forms.ModelChoiceField(label="العقار", queryset=Property.objects.all(), required=False)
    tenant = forms.ModelChoiceField(label="المستأجر", queryset=Tenant.objects.all(), required=False)
    method = forms.ChoiceField(label="طريقة الدفع", required=False,
                               choices=[("", "الكل")] + [("cash", "نقداً"), ("cheque", "شيك"), ("bank_transfer", "تحويل بنكي"), ("card", "بطاقة / شبكة")])
    bank_account = forms.ModelChoiceField(label="الحساب البنكي", queryset=BankAccount.objects.all(), required=False)

    def __init__(self, *a, fields=None, **kw):
        super().__init__(*a, **kw)
        if fields:
            for name in list(self.fields):
                if name not in fields:
                    del self.fields[name]
        style_form(self)

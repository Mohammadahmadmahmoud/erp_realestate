from django import forms

from core.forms import StyledModelForm
from core.models import CompanySettings
from parties.models import Broker, Tenant
from properties.models import Unit
from .models import Contract, DeliveryVoucher


class ContractForm(StyledModelForm):
    class Meta:
        model = Contract
        fields = ["unit", "tenant", "broker", "status", "start_date", "duration_months", "annual_rent",
                  "payment_interval", "security_deposit", "is_taxable", "vat_rate", "commission_type",
                  "commission_value", "terms", "notes"]
        widgets = {"terms": forms.Textarea(attrs={"rows": 14})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        f = self.fields
        f["unit"].queryset = Unit.objects.filter(is_active=True).select_related("property") | \
            Unit.objects.filter(pk=self.instance.unit_id or 0)
        f["tenant"].queryset = Tenant.objects.filter(is_active=True) | Tenant.objects.filter(pk=self.instance.tenant_id or 0)
        f["broker"].queryset = Broker.objects.filter(is_active=True) | Broker.objects.filter(pk=self.instance.broker_id or 0)
        f["broker"].required = False
        f["terms"].required = False
        f["status"].choices = [(Contract.DRAFT, "مسودة"), (Contract.ACTIVE, "ساري")] if not self.instance.pk else Contract.STATUSES
        f["vat_rate"].help_text = "تُطبّق فقط عند تفعيل «خاضع للضريبة»"
        f["is_taxable"].help_text = "يُقترح تلقائياً من إعداد العقار ويمكن تغييره"
        f["commission_value"].help_text = "تُحتسب على إجمالي الإيجار بدون ضريبة، وتُسجَّل تلقائياً للسمسار"
        if not self.instance.pk:
            s = CompanySettings.get()
            self.initial.setdefault("vat_rate", s.vat_rate)
            self.initial.setdefault("terms", s.default_terms)
            self.initial.setdefault("status", Contract.ACTIVE)


class DeliveryForm(StyledModelForm):
    class Meta:
        model = DeliveryVoucher
        fields = ["date", "kind", "contract", "keys_count", "remotes_count", "electricity_reading", "water_reading",
                  "gas_reading", "condition_notes", "delivered_by", "received_by"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["contract"].queryset = Contract.objects.exclude(status="draft").select_related("unit__property", "tenant")
        self.fields["contract"].label_from_instance = lambda c: f"{c.number} — {c.tenant} — {c.unit}"


class RescheduleForm(forms.Form):
    MODES = [("merge", "إضافتها إلى الدفعة القادمة (الشهر المقبل)"), ("new", "إنشاء دفعة جديدة بتاريخ أحدده")]
    installments = forms.MultipleChoiceField(label="الدفعات", widget=forms.CheckboxSelectMultiple)
    mode = forms.ChoiceField(label="طريقة الإضافة", choices=MODES, initial="merge", widget=forms.RadioSelect)
    new_date = forms.DateField(label="تاريخ الاستحقاق الجديد", required=False,
                               widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"))
    reason = forms.CharField(label="السبب / ملاحظة", required=False, max_length=300,
                             widget=forms.TextInput(attrs={"class": "form-control"}))


class TerminateForm(forms.Form):
    date = forms.DateField(label="تاريخ الفسخ", widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}, format="%Y-%m-%d"))
    reason = forms.CharField(label="سبب الفسخ", required=False, max_length=300, widget=forms.TextInput(attrs={"class": "form-control"}))


class InstallmentForm(StyledModelForm):
    class Meta:
        model = __import__("contracts.models", fromlist=["Installment"]).Installment
        fields = ["due_date", "label", "base_amount", "vat_amount", "notes"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        inst = self.instance
        if inst.paid_amount > 0 or inst.written_forward > 0:
            for n in ("base_amount", "vat_amount"):
                self.fields[n].disabled = True
            self.fields["base_amount"].help_text = "المبالغ مقفلة لوجود مدفوعات أو ترحيل على هذه الدفعة"

from datetime import timedelta

import django_filters as df
from django import forms
from django.utils import timezone

from core.filters import SearchFilterSet, date_filter
from parties.models import Broker, Tenant
from properties.models import Owner, Property
from .models import Contract, DeliveryVoucher, Installment


class ContractFilter(SearchFilterSet):
    search_fields = ("number", "tenant__name", "tenant__phone", "unit__unit_number", "unit__property__name",
                     "unit__property__code", "broker__name")
    property = df.ModelChoiceFilter(label="العقار", field_name="unit__property", queryset=Property.objects.all())
    owner = df.ModelChoiceFilter(label="المالك", field_name="unit__property__owner", queryset=Owner.objects.all())
    tenant = df.ModelChoiceFilter(label="المستأجر", queryset=Tenant.objects.all())
    broker = df.ModelChoiceFilter(label="السمسار", queryset=Broker.objects.all())
    tax = df.ChoiceFilter(label="الضريبة", choices=[("1", "خاضع للضريبة"), ("0", "غير خاضع")], method="by_tax")
    expiring = df.ChoiceFilter(label="الانتهاء", method="by_expiring",
                               choices=[("30", "خلال 30 يوماً"), ("60", "خلال 60 يوماً"), ("90", "خلال 90 يوماً")])
    start_from = date_filter("start_date", "gte", "بداية من")
    start_to = date_filter("start_date", "lte", "بداية إلى")

    class Meta:
        model = Contract
        fields = ["status", "payment_interval"]

    def by_tax(self, qs, name, value):
        return qs.filter(is_taxable=(value == "1"))

    def by_expiring(self, qs, name, value):
        today = timezone.localdate()
        return qs.filter(status="active", end_date__gte=today, end_date__lte=today + timedelta(days=int(value)))


class InstallmentFilter(SearchFilterSet):
    search_fields = ("contract__number", "contract__tenant__name", "contract__unit__unit_number",
                     "contract__unit__property__name")
    state = df.ChoiceFilter(label="الحالة", method="by_state", choices=[
        ("overdue", "متأخرة"), ("open", "مستحقة (غير مسددة)"), ("partial", "مدفوعة جزئياً"), ("paid", "مدفوعة"),
        ("rescheduled", "أُعيدت جدولتها")])
    property = df.ModelChoiceFilter(label="العقار", field_name="contract__unit__property", queryset=Property.objects.all())
    owner = df.ModelChoiceFilter(label="المالك", field_name="contract__unit__property__owner", queryset=Owner.objects.all())
    tenant = df.ModelChoiceFilter(label="المستأجر", field_name="contract__tenant", queryset=Tenant.objects.all())
    tax = df.ChoiceFilter(label="الضريبة", choices=[("1", "خاضع للضريبة"), ("0", "غير خاضع")], method="by_tax")
    due_from = date_filter("due_date", "gte", "الاستحقاق من")
    due_to = date_filter("due_date", "lte", "الاستحقاق إلى")

    class Meta:
        model = Installment
        fields = []

    def by_state(self, qs, name, value):
        today = timezone.localdate()
        open_q = qs.filter(status__in=["pending", "partial"])
        if value == "overdue":
            return open_q.filter(due_date__lt=today)
        if value == "open":
            return open_q
        return qs.filter(status=value)

    def by_tax(self, qs, name, value):
        return qs.filter(contract__is_taxable=(value == "1"))

    def filter_queryset(self, queryset):
        # hide draft contracts' schedules from the accountant's list unless searched explicitly
        return super().filter_queryset(queryset.exclude(contract__status="draft"))


class DeliveryFilter(SearchFilterSet):
    search_fields = ("number", "contract__number", "contract__tenant__name", "contract__unit__unit_number")
    date_from = date_filter("date", "gte", "من تاريخ")
    date_to = date_filter("date", "lte", "إلى تاريخ")

    class Meta:
        model = DeliveryVoucher
        fields = ["kind"]

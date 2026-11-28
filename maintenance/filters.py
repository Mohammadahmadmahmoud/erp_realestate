import django_filters as df
from django.utils import timezone

from core.filters import SearchFilterSet, date_filter
from properties.models import Property
from .models import MaintenanceCategory, MaintenanceInvoice, MaintenanceRequest, PeriodicSchedule, Vendor


class RequestFilter(SearchFilterSet):
    search_fields = ("number", "title", "description", "property__name", "unit__unit_number", "vendor__name", "reported_by")
    late = df.BooleanFilter(label="متأخر عن الموعد", method="by_late", widget=df.widgets.BooleanWidget())
    date_from = date_filter("reported_date", "gte", "من تاريخ")
    date_to = date_filter("reported_date", "lte", "إلى تاريخ")

    class Meta:
        model = MaintenanceRequest
        fields = ["status", "priority", "category", "property", "vendor"]

    def by_late(self, qs, name, value):
        if value:
            return qs.filter(status__in=["new", "assigned", "in_progress"], scheduled_date__lt=timezone.localdate())
        return qs


class InvoiceFilter(SearchFilterSet):
    search_fields = ("number", "supplier_invoice_no", "description", "property__name", "unit__unit_number",
                     "vendor__name", "category__name")
    date_from = date_filter("invoice_date", "gte", "من تاريخ")
    date_to = date_filter("invoice_date", "lte", "إلى تاريخ")
    overdue = df.BooleanFilter(label="متأخرة السداد", method="by_overdue", widget=df.widgets.BooleanWidget())

    class Meta:
        model = MaintenanceInvoice
        fields = ["category", "property", "vendor", "charged_to", "payment_status", "is_taxable"]

    def by_overdue(self, qs, name, value):
        return qs.filter(payment_status="unpaid", due_date__lt=timezone.localdate()) if value else qs


class ScheduleFilter(SearchFilterSet):
    search_fields = ("title", "property__name", "unit__unit_number", "category__name", "vendor__name")
    state = df.ChoiceFilter(label="الموعد", method="by_state", choices=[
        ("overdue", "متأخرة"), ("week", "خلال 7 أيام"), ("month", "خلال 30 يوماً")])

    class Meta:
        model = PeriodicSchedule
        fields = ["category", "property", "frequency", "is_active"]

    def by_state(self, qs, name, value):
        from datetime import timedelta
        t = timezone.localdate()
        if value == "overdue":
            return qs.filter(is_active=True, next_due_date__lt=t)
        return qs.filter(is_active=True, next_due_date__lte=t + timedelta(days=7 if value == "week" else 30))


class VendorFilter(SearchFilterSet):
    search_fields = ("name", "specialty", "phone", "email")

    class Meta:
        model = Vendor
        fields = ["is_active"]


class CategoryFilter(SearchFilterSet):
    search_fields = ("name",)

    class Meta:
        model = MaintenanceCategory
        fields = ["is_utility", "is_active"]

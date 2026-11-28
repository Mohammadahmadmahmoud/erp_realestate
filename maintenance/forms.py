from core.forms import StyledModelForm
from properties.models import Property, Unit
from .models import (MaintenanceCategory, MaintenanceInvoice, MaintenanceRequest, PeriodicSchedule, Vendor)


class _PropertyUnitMixin:
    """Marks the property/unit selects so the JS can chain them (units follow the selected property)."""

    def _chain(self):
        if "property" in self.fields:
            self.fields["property"].widget.attrs["data-property-select"] = "1"
        if "unit" in self.fields:
            self.fields["unit"].widget.attrs["data-unit-select"] = "1"
            self.fields["unit"].required = False
            self.fields["unit"].label_from_instance = lambda u: f"{u.unit_number} — {u.property.name}"
            self.fields["unit"].queryset = Unit.objects.select_related("property")


class CategoryForm(StyledModelForm):
    class Meta:
        model = MaintenanceCategory
        fields = ["name", "icon", "is_utility", "order", "is_active"]


class VendorForm(StyledModelForm):
    class Meta:
        model = Vendor
        fields = ["name", "specialty", "phone", "email", "tax_number", "notes", "is_active"]


class RequestForm(_PropertyUnitMixin, StyledModelForm):
    class Meta:
        model = MaintenanceRequest
        fields = ["property", "unit", "category", "title", "description", "priority", "status", "reported_by",
                  "reported_date", "scheduled_date", "completed_date", "vendor", "estimated_cost", "notes"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._chain()
        self.fields["category"].queryset = MaintenanceCategory.objects.filter(is_active=True)
        self.fields["completed_date"].help_text = "يُعبّأ تلقائياً عند اختيار «مكتمل»"
        self.fields["completed_date"].required = False


class InvoiceForm(_PropertyUnitMixin, StyledModelForm):
    class Meta:
        model = MaintenanceInvoice
        fields = ["category", "property", "unit", "request", "vendor", "supplier_invoice_no", "invoice_date",
                  "due_date", "period_from", "period_to", "description", "amount", "is_taxable", "charged_to",
                  "attachment", "notes"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._chain()
        self.fields["category"].queryset = MaintenanceCategory.objects.filter(is_active=True)
        self.fields["request"].required = False
        self.fields["request"].label_from_instance = lambda r: f"{r.number} — {r.title}"
        self.fields["is_taxable"].help_text = "تُحتسب الضريبة بحسب النسبة في إعدادات الشركة"


class ScheduleForm(_PropertyUnitMixin, StyledModelForm):
    class Meta:
        model = PeriodicSchedule
        fields = ["title", "category", "property", "unit", "frequency", "next_due_date", "vendor", "estimated_cost",
                  "is_active", "notes"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._chain()
        self.fields["category"].queryset = MaintenanceCategory.objects.filter(is_active=True)

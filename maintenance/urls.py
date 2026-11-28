from django.contrib import messages
from django.db.models import Count, Sum
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import path
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView

from core.columns import Col
from core.crud import ListView_, ModuleAccessMixin, crud_urls
from properties.models import Unit
from . import filters, forms
from .models import MaintenanceCategory, MaintenanceInvoice, MaintenanceRequest, PeriodicSchedule, Vendor

app_name = "maintenance"


def units_for_property(request):
    if not request.user.is_authenticated:
        raise Http404
    pid = request.GET.get("property")
    qs = Unit.objects.filter(property_id=pid).order_by("unit_number") if pid and pid.isdigit() else Unit.objects.none()
    return JsonResponse([{"id": u.pk, "label": f"{u.unit_number} — {u.get_unit_type_display()}"} for u in qs], safe=False)


class CategoryChips:
    chip_param = "category"

    def get_chips(self):
        return [{"value": str(c.pk), "label": c.name, "icon": c.icon} for c in MaintenanceCategory.objects.filter(is_active=True)]


class RequestDetail(ModuleAccessMixin, DetailView):
    module = "maintenance"
    model = MaintenanceRequest
    template_name = "maintenance/request_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["invoices"] = self.object.invoices.select_related("category", "vendor")
        return ctx


class InvoiceDetail(ModuleAccessMixin, DetailView):
    module = "maintenance"
    model = MaintenanceInvoice
    template_name = "maintenance/invoice_detail.html"


class InvoicePrint(InvoiceDetail):
    template_name = "maintenance/invoice_print.html"


class ScheduleDetail(ModuleAccessMixin, DetailView):
    module = "maintenance"
    model = PeriodicSchedule
    template_name = "maintenance/schedule_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["history"] = self.object.requests.all()[:20]
        return ctx


class ScheduleDone(ModuleAccessMixin, View):
    module = "maintenance"

    def post(self, request, pk):
        s = get_object_or_404(PeriodicSchedule, pk=pk)
        req = s.mark_done(user=request.user)
        messages.success(request, f"تم تسجيل التنفيذ ({req.number}) والموعد القادم: {s.next_due_date}")
        return redirect(request.POST.get("next") or s)


def request_summary(qs):
    c = {s: qs.filter(status=s).count() for s in ("new", "assigned", "in_progress", "completed")}
    return [("جديد", c["new"]), ("مُسند", c["assigned"]), ("قيد التنفيذ", c["in_progress"]), ("مكتمل", c["completed"])]


def invoice_summary(qs):
    total = sum((i.total for i in qs), 0)
    unpaid = sum((i.total for i in qs if i.payment_status == "unpaid"), 0)
    return [("إجمالي الفواتير", total), ("غير مسدد", unpaid), ("مسدد", total - unpaid)]


urlpatterns = [path("api/units/", units_for_property, name="units_api"),
               path("maintenance/schedules/<int:pk>/done/", ScheduleDone.as_view(), name="schedule_done"),
               path("maintenance/invoices/<int:pk>/print/", InvoicePrint.as_view(), name="invoice_print")]

urlpatterns += crud_urls(
    base="maintenance/requests", list_mixin=CategoryChips, name="request", model=MaintenanceRequest, form=forms.RequestForm,
    filterset=filters.RequestFilter, module="maintenance", title="طلبات الصيانة", singular="طلب الصيانة",
    detail_view=RequestDetail.as_view(), select=("property", "unit", "category", "vendor"),
    summary=request_summary,
    columns=[Col("الطلب", "number", link=True, sub="title"), Col("العقار", "property.name", sub="unit.unit_number"),
             Col("القسم", "category.name"), Col("الأولوية", "priority", "badge"),
             Col("التاريخ", "reported_date", "date"), Col("الموعد", "scheduled_date", "date"),
             Col("المقاول", "vendor.name"), Col("الحالة", "status", "badge")],
    fieldsets=[("الطلب", ["property", "unit", "category", "title", "description"]),
               ("المتابعة", ["priority", "status", "reported_by", "reported_date", "scheduled_date", "completed_date"]),
               ("التنفيذ", ["vendor", "estimated_cost"]), ("ملاحظات", ["notes"])],
)
urlpatterns += crud_urls(
    base="maintenance/invoices", list_mixin=CategoryChips, name="invoice", model=MaintenanceInvoice, form=forms.InvoiceForm,
    filterset=filters.InvoiceFilter, module="maintenance", title="فواتير الصيانة والخدمات", singular="الفاتورة",
    detail_view=InvoiceDetail.as_view(), select=("property", "unit", "category", "vendor"), summary=invoice_summary,
    columns=[Col("الفاتورة", "number", link=True, sub="supplier_invoice_no"), Col("القسم", "category.name"),
             Col("العقار", "property.name", sub="unit.unit_number"), Col("التاريخ", "invoice_date", "date"),
             Col("الاستحقاق", "due_date", "date"), Col("المبلغ", "amount", "money"), Col("الضريبة", "vat_amount", "money"),
             Col("الإجمالي", "total", "money"), Col("على حساب", "charged_to", "badge", label_accessor="get_charged_to_display"),
             Col("السداد", "payment_status", "badge")],
    fieldsets=[("نوع الفاتورة", ["category", "property", "unit", "request", "vendor"]),
               ("بيانات الفاتورة", ["supplier_invoice_no", "invoice_date", "due_date", "period_from", "period_to", "description"]),
               ("المبلغ", ["amount", "is_taxable", "charged_to"]), ("مرفقات", ["attachment", "notes"])],
)
urlpatterns += crud_urls(
    base="maintenance/schedules", list_mixin=CategoryChips, name="schedule", model=PeriodicSchedule, form=forms.ScheduleForm,
    filterset=filters.ScheduleFilter, module="maintenance", title="المتابعة الدورية", singular="المتابعة الدورية",
    detail_view=ScheduleDetail.as_view(), select=("property", "unit", "category", "vendor"),
    columns=[Col("المتابعة", "title", link=True, sub="category.name"), Col("العقار", "property.name", sub="unit.unit_number"),
             Col("التكرار", "frequency", "badge", label_accessor="get_frequency_display"),
             Col("الموعد القادم", "next_due_date", "date"),
             Col("الحالة", "due_state", "badge", label_accessor="due_state_label"),
             Col("آخر تنفيذ", "last_done_date", "date"), Col("", "actions_html", "html", export=False)],
    fieldsets=[("المتابعة", ["title", "category", "property", "unit"]),
               ("الجدولة", ["frequency", "next_due_date", "is_active"]),
               ("التنفيذ", ["vendor", "estimated_cost"]), ("ملاحظات", ["notes"])],
)
urlpatterns += crud_urls(
    base="maintenance/vendors", name="vendor", model=Vendor, form=forms.VendorForm, filterset=filters.VendorFilter,
    module="maintenance", title="المقاولون والموردون", singular="المقاول",
    detail_fields=[Col("الاسم", "name"), Col("التخصص", "specialty"), Col("الهاتف", "phone"), Col("البريد", "email"),
                   Col("الرقم الضريبي", "tax_number"), Col("نشط", "is_active", "bool"), Col("ملاحظات", "notes")],
    columns=[Col("الاسم", "name", link=True), Col("التخصص", "specialty"), Col("الهاتف", "phone"),
             Col("البريد", "email"), Col("نشط", "is_active", "bool")],
)
urlpatterns += crud_urls(
    base="maintenance/categories", name="category", model=MaintenanceCategory, form=forms.CategoryForm,
    filterset=filters.CategoryFilter, module="maintenance", title="أقسام الصيانة", singular="القسم",
    detail_fields=[Col("القسم", "name"), Col("الأيقونة", "icon"), Col("قسم فواتير خدمات", "is_utility", "bool"),
                   Col("الترتيب", "order"), Col("نشط", "is_active", "bool")],
    columns=[Col("القسم", "name", link=True), Col("النوع", "kind_label"), Col("الفواتير", "invoices.count"),
             Col("الطلبات", "requests.count"), Col("الترتيب", "order"), Col("نشط", "is_active", "bool")],
)

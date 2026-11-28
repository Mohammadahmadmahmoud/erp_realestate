import json
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.db.models import Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView, UpdateView

from accounting.models import PaymentVoucher, Receipt
from contracts.models import Commission, Contract, Installment
from contracts.services import refresh_contract_statuses
from maintenance.models import MaintenanceInvoice, MaintenanceRequest, PeriodicSchedule
from parties.models import Tenant
from properties.models import Owner, Property, Unit
from .access import user_can
from .crud import ModuleAccessMixin
from .forms import CompanySettingsForm
from .models import CompanySettings
from .utils import add_months, q2

MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def S(qs, field):
    return q2(qs.aggregate(s=Sum(field))["s"] or 0)


class Dashboard(ModuleAccessMixin, TemplateView):
    module = "dashboard"
    template_name = "core/dashboard.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        u = self.request.user
        today = timezone.localdate()
        month_start = today.replace(day=1)
        month_end = add_months(month_start, 1) - timedelta(days=1)
        refresh_contract_statuses()

        can_fin = user_can(u, "accounting")
        can_con = user_can(u, "contracts")
        can_mnt = user_can(u, "maintenance")
        ctx.update(can_fin=can_fin, can_con=can_con, can_mnt=can_mnt, today=today)

        units = Unit.objects.filter(is_active=True)
        total_units = units.count()
        occupied = units.filter(contracts__status="active").distinct().count()
        ctx.update(
            properties_count=Property.objects.filter(is_active=True).count(),
            units_count=total_units, occupied=occupied, vacant=total_units - occupied,
            occupancy=round(occupied * 100 / total_units) if total_units else 0,
        )

        if can_con or can_fin:
            open_inst = Installment.objects.filter(status__in=["pending", "partial"]).exclude(contract__status="draft") \
                .select_related("contract__tenant", "contract__unit__property")
            overdue = [i for i in open_inst.filter(due_date__lt=today).order_by("due_date") if i.balance > 0]
            due_month = [i for i in open_inst.filter(due_date__gte=month_start, due_date__lte=month_end) if i.balance > 0]
            ctx.update(
                active_contracts=Contract.objects.filter(status="active").count(),
                overdue_total=sum((i.balance for i in overdue), Decimal("0")), overdue_count=len(overdue),
                overdue_rows=overdue[:8],
                due_month_total=sum((i.balance for i in due_month), Decimal("0")), due_month_count=len(due_month),
                expiring=Contract.objects.filter(status="active", end_date__gte=today, end_date__lte=today + timedelta(days=60))
                .select_related("tenant", "unit__property").order_by("end_date")[:8],
                expiring_count=Contract.objects.filter(status="active", end_date__gte=today, end_date__lte=today + timedelta(days=60)).count(),
            )
        if can_fin:
            valid = Receipt.objects.filter(status="valid")
            ctx["collected_month"] = S(valid.filter(date__gte=month_start, date__lte=month_end), "amount")
            ctx["recent_receipts"] = valid.select_related("tenant").order_by("-date", "-id")[:6]
            ctx["unpaid_commissions"] = S(Commission.objects.filter(status="unpaid"), "amount")
            # collections for the last 6 months
            labels, values = [], []
            for k in range(5, -1, -1):
                ms = add_months(month_start, -k)
                me = add_months(ms, 1) - timedelta(days=1)
                labels.append(f"{MONTHS_AR[ms.month - 1]}")
                values.append(float(S(valid.filter(date__gte=ms, date__lte=me), "amount")))
            ctx["chart_collections"] = {"labels": labels, "values": values}
        if can_mnt:
            reqs = MaintenanceRequest.objects.filter(status__in=["new", "assigned", "in_progress"])
            ctx.update(
                open_requests=reqs.count(), urgent_requests=reqs.filter(priority__in=["urgent", "high"]).count(),
                request_rows=reqs.select_related("property", "category").order_by("-priority", "scheduled_date")[:6],
                schedule_rows=PeriodicSchedule.objects.filter(is_active=True, next_due_date__lte=today + timedelta(days=30))
                .select_related("property", "category").order_by("next_due_date")[:8],
                unpaid_invoices=S(MaintenanceInvoice.objects.filter(payment_status="unpaid"), "amount"),
            )
        ctx["chart_occupancy"] = {"labels": ["مؤجرة", "شاغرة"], "values": [occupied, total_units - occupied]}
        ctx["chart_json"] = {"collections": ctx.get("chart_collections"), "occupancy": ctx["chart_occupancy"]}
        return ctx

class LandingPageView(TemplateView):
    template_name = "core/landing.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        company = CompanySettings.get()
        
        # جلب الوحدات النشطة والشاغرة (التي لا تملك عقداً نشطاً حالياً)
        vacant_units = (
            Unit.objects.filter(is_active=True, property__is_active=True)
            .exclude(contracts__status="active")
            .select_related("property")
            .distinct()
        )

        # تطبيق فلاتر البحث للزائر إن وُجدت
        unit_type = self.request.GET.get("type", "").strip()
        city = self.request.GET.get("city", "").strip()
        if unit_type:
            vacant_units = vacant_units.filter(unit_type=unit_type)
        if city:
            vacant_units = vacant_units.filter(property__city__icontains=city)

        # تنظيف رقم الهاتف لرابط الواتساب المباشر
        raw_phone = company.phone or ""
        whatsapp_phone = "".join(ch for ch in raw_phone if ch.isdigit())

        ctx.update({
            "company": company,
            "whatsapp_phone": whatsapp_phone,
            "units": vacant_units[:12],  # عرض أحدث 12 وحدة شاغرة
            "unit_types": Unit.TYPES,
            "cities": Property.objects.filter(is_active=True).exclude(city="").values_list("city", flat=True).distinct(),
            "stats": {
                "properties": Property.objects.filter(is_active=True).count(),
                "vacant_units": vacant_units.count(),
                "total_units": Unit.objects.filter(is_active=True).count(),
            },
            "selected_type": unit_type,
            "selected_city": city,
        })
        return ctx
    
class GlobalSearch(ModuleAccessMixin, View):
    module = "dashboard"

    def get(self, request):
        q = (request.GET.get("q") or "").strip()
        groups = []
        if len(q) >= 2:
            u = request.user

            def add(title, icon, module, qs):
                if user_can(u, module):
                    items = list(qs[:6])
                    if items:
                        groups.append({"title": title, "icon": icon, "items": items})

            add("المستأجرون", "bi-people", "parties", Tenant.objects.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(id_number__icontains=q) | Q(email__icontains=q)))
            add("العقود", "bi-file-earmark-text", "contracts", Contract.objects.filter(Q(number__icontains=q) | Q(tenant__name__icontains=q) | Q(unit__unit_number__icontains=q)).select_related("tenant", "unit__property"))
            add("العقارات", "bi-buildings", "properties", Property.objects.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(address__icontains=q)))
            add("الوحدات", "bi-door-open", "properties", Unit.objects.filter(Q(unit_number__icontains=q) | Q(property__name__icontains=q)).select_related("property"))
            add("الملاك", "bi-person-badge", "properties", Owner.objects.filter(Q(name__icontains=q) | Q(phone__icontains=q)))
            add("سندات القبض", "bi-receipt", "accounting", Receipt.objects.filter(Q(number__icontains=q) | Q(tenant__name__icontains=q) | Q(reference_no__icontains=q) | Q(cheque_no__icontains=q)).select_related("tenant"))
            add("طلبات الصيانة", "bi-tools", "maintenance", MaintenanceRequest.objects.filter(Q(number__icontains=q) | Q(title__icontains=q)))
            add("فواتير الصيانة", "bi-receipt-cutoff", "maintenance", MaintenanceInvoice.objects.filter(Q(number__icontains=q) | Q(supplier_invoice_no__icontains=q) | Q(description__icontains=q)).select_related("category"))
        return render(request, "core/search.html", {"q": q, "groups": groups})


class SettingsView(ModuleAccessMixin, UpdateView):
    module = "accounting"
    form_class = CompanySettingsForm
    template_name = "core/settings.html"

    def get_object(self, queryset=None):
        return CompanySettings.get()

    def get_success_url(self):
        return self.request.path

    def form_valid(self, form):
        messages.success(self.request, "تم حفظ إعدادات الشركة")
        return super().form_valid(form)

    def test_func(self):
        return self.request.user.is_superuser or user_can(self.request.user, "accounting")

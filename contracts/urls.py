from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, UpdateView

from core.columns import Col
from core.crud import ListView_, FormMixin_, ModuleAccessMixin, crud_urls
from properties.models import Unit
from . import forms, services
from .filters import ContractFilter, DeliveryFilter, InstallmentFilter
from .models import Commission, Contract, DeliveryVoucher, Installment

app_name = "contracts"

SCHEDULE_FIELDS = ("start_date", "duration_months", "annual_rent", "payment_interval", "is_taxable", "vat_rate")


class ContractSaveMixin:
    """Generate / refresh the installment schedule whenever a contract is created or its terms change."""

    def form_valid(self, form):
        creating = form.instance.pk is None
        old = None if creating else Contract.objects.get(pk=form.instance.pk)
        with transaction.atomic():
            if creating and self.request.GET.get("renewed_from", "").isdigit():
                form.instance.renewed_from_id = int(self.request.GET["renewed_from"])
            resp = super().form_valid(form)
            c = self.object
            changed = creating or any(getattr(old, f) != getattr(c, f) for f in SCHEDULE_FIELDS)
            if changed:
                try:
                    n = services.generate_schedule(c)
                    messages.info(self.request, f"تم توليد جدول الدفعات تلقائياً ({n} دفعة).")
                except ValidationError as e:
                    messages.warning(self.request, "تم حفظ العقد لكن جدول الدفعات لم يتغيّر: " + "; ".join(e.messages))
        return resp


class ContractDetail(ModuleAccessMixin, DetailView):
    module = "contracts"
    model = Contract
    template_name = "contracts/contract_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        c = self.object
        ctx["installments"] = c.installments.select_related("rescheduled_to")
        ctx["receipts"] = c.receipts.all()
        ctx["reschedules"] = c.reschedules.select_related("from_installment", "to_installment")
        ctx["deliveries"] = c.deliveries.all()
        ctx["has_open"] = any(i.balance > 0 and i.status in ("pending", "partial") for i in ctx["installments"])
        ctx["terminate_form"] = forms.TerminateForm(initial={"date": timezone.localdate()})
        try:
            ctx["commission"] = c.commission
        except Commission.DoesNotExist:
            ctx["commission"] = None
        return ctx


class ContractPrint(ModuleAccessMixin, DetailView):
    module = "contracts"
    model = Contract
    template_name = "contracts/contract_print.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["installments"] = self.object.installments.all()
        return ctx


class ContractAction(ModuleAccessMixin, View):
    module = "contracts"

    def post(self, request, pk, action):
        c = get_object_or_404(Contract, pk=pk)
        try:
            if action == "activate":
                c.status = Contract.ACTIVE
                c.full_clean()
                c.save()
                messages.success(request, "تم تفعيل العقد")
            elif action == "terminate":
                f = forms.TerminateForm(request.POST)
                if f.is_valid():
                    services.terminate_contract(c, f.cleaned_data["date"], f.cleaned_data["reason"])
                    messages.success(request, "تم فسخ العقد")
                else:
                    messages.error(request, "بيانات الفسخ غير صحيحة")
            elif action == "regenerate":
                n = services.generate_schedule(c)
                messages.success(request, f"أُعيد توليد الجدول ({n} دفعة)")
            else:
                raise Http404
        except ValidationError as e:
            messages.error(request, "؛ ".join(e.messages))
        return redirect(c)


class ContractRenew(ModuleAccessMixin, View):
    module = "contracts"

    def get(self, request, pk):
        c = get_object_or_404(Contract, pk=pk)
        q = {
            "unit": c.unit_id, "tenant": c.tenant_id, "broker": c.broker_id or "",
            "start_date": (c.end_date + timezone.timedelta(days=1)).isoformat(), "duration_months": c.duration_months,
            "annual_rent": c.annual_rent, "payment_interval": c.payment_interval, "security_deposit": c.security_deposit,
            "is_taxable": "1" if c.is_taxable else "", "vat_rate": c.vat_rate,
        }
        from urllib.parse import urlencode
        return redirect(reverse("contracts:contract_create") + "?" + urlencode(q) + f"&renewed_from={c.pk}")


class RescheduleView(ModuleAccessMixin, View):
    module = "contracts"
    template_name = "contracts/reschedule.html"

    def rows(self, contract):
        return [i for i in contract.installments.all() if i.balance > 0 and i.status in ("pending", "partial")]

    def get(self, request, pk):
        c = get_object_or_404(Contract, pk=pk)
        rows = self.rows(c)
        pre = request.GET.get("pre")
        selected = [str(i.pk) for i in rows if (str(i.pk) == pre if pre else i.is_overdue)]
        overdue = [i for i in rows if i.is_overdue] or rows
        new_date = services.default_reschedule_date(overdue) if overdue else timezone.localdate()
        return render(request, self.template_name, {
            "contract": c, "rows": rows, "selected": selected, "new_date": new_date, "mode": "merge",
        })

    def post(self, request, pk):
        c = get_object_or_404(Contract, pk=pk)
        rows = self.rows(c)
        form = forms.RescheduleForm(request.POST)
        form.fields["installments"].choices = [(str(i.pk), str(i)) for i in rows]
        if not form.is_valid():
            messages.error(request, "اختر دفعة واحدة على الأقل وتأكد من البيانات.")
            return render(request, self.template_name, {
                "contract": c, "rows": rows, "selected": request.POST.getlist("installments"),
                "new_date": request.POST.get("new_date") or services.default_reschedule_date(rows or [None]) if rows else None,
                "mode": request.POST.get("mode", "merge"), "form": form})
        try:
            target, moved = services.reschedule_arrears(
                c, [int(x) for x in form.cleaned_data["installments"]], form.cleaned_data["mode"],
                form.cleaned_data["new_date"], form.cleaned_data["reason"], request.user)
        except ValidationError as e:
            messages.error(request, "؛ ".join(e.messages))
            return redirect("contracts:reschedule", pk=c.pk)
        messages.success(request, f"تمت إعادة جدولة {moved:,.2f} إلى الدفعة المستحقة بتاريخ {target.due_date}")
        return redirect(c)


def unit_info(request, pk):
    """JSON used by the contract form to prefill rent / VAT from the selected unit."""
    if not request.user.is_authenticated:
        raise Http404
    u = get_object_or_404(Unit.objects.select_related("property"), pk=pk)
    return JsonResponse({"rent": str(u.base_annual_rent), "taxable": u.property.is_taxable,
                         "property": u.property.name, "occupied": bool(u.current_contract())})


class InstallmentList(ListView_):
    module = "contracts"
    model = Installment
    filterset_class = InstallmentFilter
    title, singular, urlbase = "جدول الدفعات", "الدفعة", "contracts:installment"
    can_add = can_delete = can_edit = False
    has_detail = False
    paginate_by = 40
    queryset = Installment.objects.select_related("contract__tenant", "contract__unit__property").order_by("due_date", "seq")
    columns = [
        Col("العقد", "contract.number", link=True, sub="contract.tenant.name"),
        Col("الوحدة", "contract.unit.unit_number", sub="contract.unit.property.name"),
        Col("البيان", "label"),
        Col("الاستحقاق", "due_date", "date"),
        Col("الإجمالي", "total", "money"),
        Col("المدفوع", "paid_amount", "money"),
        Col("المتبقي", "balance", "money"),
        Col("الحالة", "display_status", "badge", label_accessor="display_status_label"),
        Col("", "actions_html", "html", export=False),
    ]

    @staticmethod
    def summary(qs):
        from django.db.models import Sum
        rows = list(qs)
        total = sum((i.total for i in rows), 0)
        balance = sum((i.balance for i in rows), 0)
        overdue = sum((i.balance for i in rows if i.is_overdue), 0)
        return [("إجمالي الدفعات", total), ("المتبقي", balance), ("المتأخر", overdue)]


class InstallmentUpdate(FormMixin_, UpdateView):
    module = "contracts"
    model = Installment
    form_class = forms.InstallmentForm
    title, singular, urlbase = "تعديل دفعة", "الدفعة", "contracts:installment"
    has_detail = True

    def get_success_url(self):
        return self.object.contract.get_absolute_url()

    def form_valid(self, form):
        resp = super().form_valid(form)
        self.object.refresh_status()
        return resp


class DeliveryDetail(ModuleAccessMixin, DetailView):
    module = "contracts"
    model = DeliveryVoucher
    template_name = "contracts/delivery_detail.html"


urlpatterns = [
    path("api/unit/<int:pk>/", unit_info, name="unit_info"),
    path("installments/", InstallmentList.as_view(), name="installment_list"),
    path("installments/<int:pk>/edit/", InstallmentUpdate.as_view(), name="installment_update"),
]

contract_cols = [
    Col("العقد", "number", link=True, sub="tenant.name"),
    Col("الوحدة", "unit.unit_number", sub="unit.property.name"),
    Col("المدة", "end_date", "date", sub="start_date"),
    Col("الإيجار السنوي", "annual_rent", "money"),
    Col("الضريبة", "tax_label"),
    Col("المتبقي", "outstanding", "money"),
    Col("الحالة", "status", "badge"),
]

urlpatterns += crud_urls(
    base="contracts", name="contract", model=Contract, form=forms.ContractForm, filterset=ContractFilter,
    module="contracts", title="العقود", singular="العقد", detail_view=ContractDetail.as_view(),
    select=("tenant", "unit", "unit__property"), columns=contract_cols, extra_form_mixin=ContractSaveMixin,
    form_template="contracts/contract_form.html", can_delete=True,
    fieldsets=[("أطراف العقد", ["unit", "tenant", "broker", "status"]),
               ("المدة والإيجار", ["start_date", "duration_months", "annual_rent", "payment_interval", "security_deposit"]),
               ("الضريبة", ["is_taxable", "vat_rate"]),
               ("عمولة السمسار", ["commission_type", "commission_value"]),
               ("بنود العقد (قابلة للتحرير)", ["terms"]), ("ملاحظات", ["notes"])],
)
urlpatterns += [
    path("contracts/<int:pk>/print/", ContractPrint.as_view(), name="contract_print"),
    path("contracts/<int:pk>/renew/", ContractRenew.as_view(), name="contract_renew"),
    path("contracts/<int:pk>/reschedule/", RescheduleView.as_view(), name="reschedule"),
    path("contracts/<int:pk>/action/<str:action>/", ContractAction.as_view(), name="contract_action"),
]
urlpatterns += crud_urls(
    base="delivery", name="delivery", model=DeliveryVoucher, form=forms.DeliveryForm, filterset=DeliveryFilter,
    module="contracts", title="سندات التسليم", singular="سند التسليم", detail_view=DeliveryDetail.as_view(),
    select=("contract", "contract__tenant", "contract__unit", "contract__unit__property"),
    columns=[Col("السند", "number", link=True), Col("التاريخ", "date", "date"),
             Col("النوع", "kind", "badge", label_accessor="get_kind_display"),
             Col("العقد", "contract.number", sub="contract.tenant.name"),
             Col("الوحدة", "contract.unit.unit_number", sub="contract.unit.property.name"),
             Col("المفاتيح", "keys_count")],
    fieldsets=[("بيانات السند", ["date", "kind", "contract"]),
               ("العهدة والقراءات", ["keys_count", "remotes_count", "electricity_reading", "water_reading", "gas_reading"]),
               ("حالة الوحدة", ["condition_notes"]), ("التوقيع", ["delivered_by", "received_by"])],
)

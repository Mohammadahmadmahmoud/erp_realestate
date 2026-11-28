from django.views.generic import DetailView

from core.columns import Col
from core.crud import ModuleAccessMixin, crud_urls
from core.filters import SearchFilterSet
from . import forms
from .models import Broker, Tenant

app_name = "parties"


class TenantFilter(SearchFilterSet):
    search_fields = ("name", "phone", "phone2", "email", "id_number", "trade_license", "tax_number")

    class Meta:
        model = Tenant
        fields = ["tenant_type", "nationality", "is_active"]


class BrokerFilter(SearchFilterSet):
    search_fields = ("name", "phone", "email", "id_number", "iban")

    class Meta:
        model = Broker
        fields = ["is_active"]


class TenantDetail(ModuleAccessMixin, DetailView):
    module = "parties"
    model = Tenant
    template_name = "parties/tenant_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["contracts"] = self.object.contracts.select_related("unit__property")
        ctx["receipts"] = self.object.receipts.all()[:10]
        return ctx


class BrokerDetail(ModuleAccessMixin, DetailView):
    module = "parties"
    model = Broker
    template_name = "parties/broker_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["commissions"] = self.object.commissions.select_related("contract__unit__property")
        return ctx


urlpatterns = []
urlpatterns += crud_urls(
    base="tenants", name="tenant", model=Tenant, form=forms.TenantForm, filterset=TenantFilter, module="parties",
    title="المستأجرون", singular="المستأجر", detail_view=TenantDetail.as_view(),
    columns=[Col("المستأجر", "name", link=True, sub="id_number"),
             Col("النوع", "tenant_type", "badge", label_accessor="get_tenant_type_display"),
             Col("الهاتف", "phone"), Col("البريد", "email"), Col("الجنسية", "nationality"),
             Col("العقود السارية", "active_contracts.count"),
             Col("المتبقي عليه", "outstanding", "money"), Col("نشط", "is_active", "bool")],
    fieldsets=[("البيانات الأساسية", ["name", "tenant_type", "id_number", "nationality", "is_active"]),
               ("بيانات الشركة / الضريبة", ["trade_license", "tax_number"]),
               ("التواصل", ["phone", "phone2", "email", "address"]), ("ملاحظات", ["notes"])],
)
urlpatterns += crud_urls(
    base="brokers", name="broker", model=Broker, form=forms.BrokerForm, filterset=BrokerFilter, module="parties",
    title="السماسرة", singular="السمسار", detail_view=BrokerDetail.as_view(),
    columns=[Col("السمسار", "name", link=True, sub="id_number"), Col("الهاتف", "phone"), Col("البريد", "email"),
             Col("العمولة الافتراضية %", "default_commission_percent"),
             Col("عمولات غير مدفوعة", "unpaid_commissions", "money"), Col("نشط", "is_active", "bool")],
    fieldsets=[("بيانات السمسار", ["name", "phone", "email", "id_number", "is_active"]),
               ("العمولة والحساب البنكي", ["default_commission_percent", "bank_name", "iban"]),
               ("ملاحظات", ["notes"])],
)

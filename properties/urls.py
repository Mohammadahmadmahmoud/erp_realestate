from django.db.models import Count, Q
from django.urls import path
from django.views.generic import DetailView

from core.columns import Col
from core.crud import ModuleAccessMixin, crud_urls
from . import forms, filters
from .models import Owner, Property, Unit

app_name = "properties"


class OwnerDetail(ModuleAccessMixin, DetailView):
    module = "properties"
    model = Owner
    template_name = "properties/owner_detail.html"


class PropertyDetail(ModuleAccessMixin, DetailView):
    module = "properties"
    model = Property
    template_name = "properties/property_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["units"] = self.object.units.prefetch_related("contracts__tenant")
        ctx["requests"] = self.object.maintenance_requests.select_related("category")[:8]
        ctx["schedules"] = self.object.schedules.filter(is_active=True).select_related("category")[:8]
        return ctx


class UnitDetail(ModuleAccessMixin, DetailView):
    module = "properties"
    model = Unit
    template_name = "properties/unit_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        u = self.object
        ctx["contracts"] = u.contracts.select_related("tenant")
        ctx["requests"] = u.maintenance_requests.select_related("category")[:8]
        ctx["invoices"] = u.maintenance_invoices.select_related("category")[:8]
        return ctx


def prop_summary(qs):
    return [("عدد العقارات", qs.count())]


urlpatterns = []
urlpatterns += crud_urls(
    base="owners", name="owner", model=Owner, form=forms.OwnerForm, filterset=filters.OwnerFilter, module="properties",
    title="الملاك", singular="المالك", detail_view=OwnerDetail.as_view(),
    columns=[Col("المالك", "name", link=True, sub="id_number"), Col("الهاتف", "phone"), Col("البريد", "email"),
             Col("أتعاب الإدارة %", "management_fee_percent"),
             Col("عدد العقارات", "properties.count"), Col("نشط", "is_active", "bool")],
    fieldsets=[("بيانات المالك", ["name", "id_number", "phone", "email", "address", "is_active"]),
               ("الحساب البنكي وأتعاب الإدارة", ["bank_name", "iban", "management_fee_percent"]),
               ("ملاحظات", ["notes"])],
)
urlpatterns += crud_urls(
    base="buildings", name="property", model=Property, form=forms.PropertyForm, filterset=filters.PropertyFilter,
    module="properties", title="العقارات", singular="العقار", detail_view=PropertyDetail.as_view(),
    select=("owner",),
    columns=[Col("العقار", "name", link=True, sub="code"), Col("المالك", "owner.name"),
             Col("النوع", "property_type", "badge", label_accessor="get_property_type_display"),
             Col("الضريبة", "vat_label"), Col("المدينة", "city", sub="district"),
             Col("الوحدات", "units_count"), Col("المؤجرة", "occupied_count"),
             Col("الإشغال %", "occupancy"), Col("نشط", "is_active", "bool")],
    fieldsets=[("بيانات العقار", ["code", "name", "owner", "property_type", "is_active"]),
               ("الوضع الضريبي", ["is_taxable"]),
               ("الموقع", ["city", "district", "address", "deed_number"]),
               ("تفاصيل إضافية", ["floors", "year_built", "notes"])],
)
urlpatterns += crud_urls(
    base="units", name="unit", model=Unit, form=forms.UnitForm, filterset=filters.UnitFilter, module="properties",
    title="الوحدات", singular="الوحدة", detail_view=UnitDetail.as_view(), select=("property", "property__owner"),
    columns=[Col("الوحدة", "unit_number", link=True, sub="property.name"),
             Col("النوع", "unit_type", "badge", label_accessor="get_unit_type_display"),
             Col("الطابق", "floor"), Col("المساحة م²", "area_sqm"),
             Col("الإيجار السنوي", "base_annual_rent", "money"),
             Col("الضريبة", "property.vat_label"),
             Col("الإشغال", "occupancy_status", "badge", label_accessor="occupancy_label"),
             Col("المستأجر الحالي", "current_contract.tenant.name")],
    fieldsets=[("الوحدة", ["property", "unit_number", "unit_type", "floor", "is_active"]),
               ("المواصفات", ["area_sqm", "bedrooms", "bathrooms"]),
               ("الإيجار", ["base_annual_rent"]), ("ملاحظات", ["notes"])],
)

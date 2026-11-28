from core.forms import StyledModelForm
from .models import Owner, Property, Unit, UtilityAccount


class OwnerForm(StyledModelForm):
    class Meta:
        model = Owner
        fields = ["name", "id_number", "phone", "email", "address", "bank_name", "iban",
                  "management_fee_percent", "notes", "is_active"]


class PropertyForm(StyledModelForm):
    class Meta:
        model = Property
        fields = ["code", "name", "owner", "property_type", "is_taxable", "city", "district", "address",
                  "deed_number", "floors", "year_built", "notes", "is_active"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["code"].required = False
        self.fields["code"].help_text = "اتركه فارغاً للترقيم التلقائي"
        self.fields["owner"].queryset = Owner.objects.filter(is_active=True) | Owner.objects.filter(pk=self.instance.owner_id or 0)


class UnitForm(StyledModelForm):
    class Meta:
        model = Unit
        fields = ["property", "unit_number", "unit_type", "floor", "area_sqm", "bedrooms", "bathrooms",
                  "base_annual_rent", "notes", "is_active"]


class UtilityAccountForm(StyledModelForm):
    class Meta:
        model = UtilityAccount
        fields = ["unit", "kind", "provider", "account_number", "notes"]

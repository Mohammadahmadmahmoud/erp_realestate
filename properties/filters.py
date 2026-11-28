import django_filters as df

from core.filters import SearchFilterSet
from .models import Owner, Property, Unit


class OwnerFilter(SearchFilterSet):
    search_fields = ("name", "phone", "email", "id_number", "iban")

    class Meta:
        model = Owner
        fields = ["is_active"]


class PropertyFilter(SearchFilterSet):
    search_fields = ("name", "code", "city", "district", "address", "owner__name", "deed_number")

    class Meta:
        model = Property
        fields = ["owner", "property_type", "is_taxable", "city", "is_active"]


class UnitFilter(SearchFilterSet):
    occupancy = df.ChoiceFilter(label="الإشغال", choices=[("rented", "مؤجرة"), ("vacant", "شاغرة")], method="by_occupancy")
    property__owner = df.ModelChoiceFilter(label="المالك", queryset=Owner.objects.all())
    tax = df.ChoiceFilter(label="الضريبة", choices=[("1", "خاضع للضريبة"), ("0", "غير خاضع")], method="by_tax")
    search_fields = ("unit_number", "property__name", "property__code", "floor", "contracts__tenant__name")

    class Meta:
        model = Unit
        fields = ["property", "unit_type", "is_active"]

    def by_occupancy(self, qs, name, value):
        occupied = Unit.objects.filter(contracts__status="active").values("pk")
        return qs.filter(pk__in=occupied) if value == "rented" else qs.exclude(pk__in=occupied)

    def by_tax(self, qs, name, value):
        return qs.filter(property__is_taxable=(value == "1"))

from decimal import Decimal

from django.db import models
from django.urls import reverse

from core.models import TimeStamped, next_number


py_property = property  # model fields named `property` shadow the builtin inside class bodies


class Owner(TimeStamped):
    name = models.CharField("اسم المالك", max_length=200)
    id_number = models.CharField("رقم الهوية / السجل", max_length=50, blank=True)
    phone = models.CharField("الهاتف", max_length=50, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    address = models.CharField("العنوان", max_length=300, blank=True)
    iban = models.CharField("رقم الآيبان (IBAN)", max_length=50, blank=True)
    bank_name = models.CharField("البنك", max_length=100, blank=True)
    management_fee_percent = models.DecimalField("نسبة أتعاب الإدارة %", max_digits=5, decimal_places=2, default=Decimal("0"))
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "مالك"
        verbose_name_plural = "الملاك"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("properties:owner_detail", args=[self.pk])


class Property(TimeStamped):
    RESIDENTIAL, COMMERCIAL = "residential", "commercial"
    TYPES = [(RESIDENTIAL, "سكني"), (COMMERCIAL, "تجاري")]

    code = models.CharField("رمز العقار", max_length=30, unique=True, blank=True)
    name = models.CharField("اسم العقار", max_length=200)
    owner = models.ForeignKey(Owner, verbose_name="المالك", on_delete=models.PROTECT, related_name="properties")
    property_type = models.CharField("نوع العقار", max_length=12, choices=TYPES, default=RESIDENTIAL)
    is_taxable = models.BooleanField("خاضع لضريبة القيمة المضافة", default=False,
                                     help_text="عند التفعيل تُضاف الضريبة تلقائياً على عقود هذا العقار (يمكن تعديلها لكل عقد).")
    city = models.CharField("المدينة / الإمارة", max_length=100, blank=True)
    district = models.CharField("المنطقة", max_length=100, blank=True)
    address = models.CharField("العنوان التفصيلي", max_length=300, blank=True)
    deed_number = models.CharField("رقم الصك / الملكية", max_length=50, blank=True)
    floors = models.PositiveSmallIntegerField("عدد الطوابق", null=True, blank=True)
    year_built = models.PositiveSmallIntegerField("سنة البناء", null=True, blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "عقار"
        verbose_name_plural = "العقارات"
        ordering = ["code"]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = next_number("PR", width=3)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("properties:property_detail", args=[self.pk])

    @py_property
    def vat_label(self):
        return "خاضع للضريبة" if self.is_taxable else "غير خاضع"

    def units_count(self):
        return self.units.count()

    def occupied_count(self):
        return self.units.filter(contracts__status="active").distinct().count()

    def occupancy(self):
        total = self.units_count()
        return round(self.occupied_count() * 100 / total) if total else 0


class Unit(TimeStamped):
    TYPES = [("apartment", "شقة"), ("villa", "فيلا"), ("studio", "استوديو"), ("shop", "محل"),
             ("office", "مكتب"), ("warehouse", "مستودع"), ("showroom", "معرض"), ("other", "أخرى")]

    property = models.ForeignKey(Property, verbose_name="العقار", on_delete=models.PROTECT, related_name="units")
    unit_number = models.CharField("رقم الوحدة", max_length=30)
    unit_type = models.CharField("نوع الوحدة", max_length=12, choices=TYPES, default="apartment")
    floor = models.CharField("الطابق", max_length=20, blank=True)
    area_sqm = models.DecimalField("المساحة (م²)", max_digits=9, decimal_places=2, null=True, blank=True)
    bedrooms = models.PositiveSmallIntegerField("غرف النوم", null=True, blank=True)
    bathrooms = models.PositiveSmallIntegerField("دورات المياه", null=True, blank=True)
    base_annual_rent = models.DecimalField("الإيجار السنوي المعتمد (بدون ضريبة)", max_digits=12, decimal_places=2, default=Decimal("0"))
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "وحدة"
        verbose_name_plural = "الوحدات"
        ordering = ["property__code", "unit_number"]
        constraints = [models.UniqueConstraint(fields=["property", "unit_number"], name="uniq_unit_per_property")]

    def __str__(self):
        return f"{self.property.name} - {self.unit_number}"

    def get_absolute_url(self):
        return reverse("properties:unit_detail", args=[self.pk])

    def current_contract(self):
        return self.contracts.filter(status="active").order_by("-start_date").first()

    @py_property
    def occupancy_status(self):
        return "rented" if self.current_contract() else "vacant"

    @py_property
    def occupancy_label(self):
        return "مؤجرة" if self.occupancy_status == "rented" else "شاغرة"


class UtilityAccount(TimeStamped):
    KINDS = [("electricity", "كهرباء"), ("water", "مياه"), ("internet", "إنترنت"), ("gas", "غاز"), ("other", "أخرى")]
    unit = models.ForeignKey(Unit, verbose_name="الوحدة", on_delete=models.CASCADE, related_name="utilities")
    kind = models.CharField("نوع الخدمة", max_length=12, choices=KINDS)
    provider = models.CharField("مزود الخدمة", max_length=100, blank=True)
    account_number = models.CharField("رقم الحساب / العداد", max_length=60)
    notes = models.CharField("ملاحظات", max_length=200, blank=True)

    class Meta:
        verbose_name = "حساب خدمة"
        verbose_name_plural = "حسابات الخدمات"

    def __str__(self):
        return f"{self.get_kind_display()} - {self.account_number}"

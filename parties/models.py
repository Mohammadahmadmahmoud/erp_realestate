from decimal import Decimal

from django.db import models
from django.urls import reverse

from core.models import TimeStamped


class Tenant(TimeStamped):
    INDIVIDUAL, COMPANY = "individual", "company"
    TYPES = [(INDIVIDUAL, "فرد"), (COMPANY, "شركة")]

    name = models.CharField("اسم المستأجر", max_length=200)
    tenant_type = models.CharField("النوع", max_length=12, choices=TYPES, default=INDIVIDUAL)
    id_number = models.CharField("رقم الهوية / الإقامة", max_length=50, blank=True)
    nationality = models.CharField("الجنسية", max_length=60, blank=True)
    trade_license = models.CharField("رقم الرخصة التجارية", max_length=60, blank=True)
    tax_number = models.CharField("الرقم الضريبي (TRN)", max_length=50, blank=True)
    phone = models.CharField("الهاتف", max_length=50)
    phone2 = models.CharField("هاتف آخر", max_length=50, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    address = models.CharField("العنوان", max_length=300, blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "مستأجر"
        verbose_name_plural = "المستأجرون"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("parties:tenant_detail", args=[self.pk])

    def active_contracts(self):
        return self.contracts.filter(status="active")

    def outstanding(self):
        total = Decimal("0")
        for c in self.contracts.exclude(status="draft"):
            total += c.outstanding()
        return total


class Broker(TimeStamped):
    name = models.CharField("اسم السمسار", max_length=200)
    phone = models.CharField("الهاتف", max_length=50, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    id_number = models.CharField("رقم الهوية / الرخصة", max_length=50, blank=True)
    default_commission_percent = models.DecimalField("نسبة العمولة الافتراضية %", max_digits=5, decimal_places=2, default=Decimal("0"))
    bank_name = models.CharField("البنك", max_length=100, blank=True)
    iban = models.CharField("رقم الآيبان (IBAN)", max_length=50, blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "سمسار"
        verbose_name_plural = "السماسرة"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("parties:broker_detail", args=[self.pk])

    def unpaid_commissions(self):
        return sum((c.amount for c in self.commissions.filter(status="unpaid")), Decimal("0"))

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import CreatedByMixin, TimeStamped, next_number
from core.utils import q2

METHODS = [("cash", "نقداً"), ("cheque", "شيك"), ("bank_transfer", "تحويل بنكي"), ("card", "بطاقة / شبكة")]


class BankAccount(TimeStamped):
    bank_name = models.CharField("اسم البنك", max_length=100)
    account_name = models.CharField("اسم الحساب", max_length=150)
    account_number = models.CharField("رقم الحساب", max_length=50)
    iban = models.CharField("آيبان (IBAN)", max_length=50, blank=True)
    swift = models.CharField("SWIFT", max_length=20, blank=True)
    currency = models.CharField("العملة", max_length=10, default="AED")
    opening_balance = models.DecimalField("الرصيد الافتتاحي", max_digits=14, decimal_places=2, default=Decimal("0"))
    is_active = models.BooleanField("نشط", default=True)
    notes = models.CharField("ملاحظات", max_length=300, blank=True)

    class Meta:
        verbose_name = "حساب بنكي"
        verbose_name_plural = "الحسابات البنكية"
        ordering = ["bank_name", "account_name"]

    def __str__(self):
        return f"{self.bank_name} - {self.account_number}"

    def get_absolute_url(self):
        return reverse("accounting:bank_detail", args=[self.pk])

    def total_in(self):
        return q2(self.receipts.filter(status="valid").aggregate(s=models.Sum("amount"))["s"] or 0)

    def total_out(self):
        return q2(self.payments.filter(status="valid").aggregate(s=models.Sum("amount"))["s"] or 0)

    def balance(self):
        return q2(self.opening_balance + self.total_in() - self.total_out())


class Receipt(TimeStamped, CreatedByMixin):
    VALID, CANCELLED = "valid", "cancelled"
    STATUSES = [(VALID, "ساري"), (CANCELLED, "ملغي")]
    PURPOSES = [("rent", "دفعة إيجار"), ("deposit", "تأمين"), ("fee", "رسوم"), ("other", "أخرى")]

    number = models.CharField("رقم السند", max_length=30, unique=True, blank=True)
    date = models.DateField("التاريخ", default=timezone.localdate)
    contract = models.ForeignKey("contracts.Contract", verbose_name="العقد", null=True, blank=True,
                                 on_delete=models.PROTECT, related_name="receipts")
    tenant = models.ForeignKey("parties.Tenant", verbose_name="المستأجر / الدافع", on_delete=models.PROTECT,
                               related_name="receipts")
    purpose = models.CharField("الغرض", max_length=10, choices=PURPOSES, default="rent")
    method = models.CharField("طريقة الدفع", max_length=14, choices=METHODS, default="cash")
    bank_account = models.ForeignKey(BankAccount, verbose_name="الحساب البنكي المستلم", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="receipts")
    reference_no = models.CharField("رقم الحوالة / المرجع", max_length=60, blank=True)
    cheque_no = models.CharField("رقم الشيك", max_length=40, blank=True)
    cheque_date = models.DateField("تاريخ استحقاق الشيك", null=True, blank=True)
    cheque_bank = models.CharField("بنك الشيك", max_length=100, blank=True)
    amount = models.DecimalField("المبلغ", max_digits=12, decimal_places=2)
    notes = models.TextField("ملاحظات / البيان", blank=True)
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default=VALID)
    cancelled_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancel_reason = models.CharField("سبب الإلغاء", max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "سند قبض"
        verbose_name_plural = "سندات القبض"
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.number

    def get_absolute_url(self):
        return reverse("accounting:receipt_detail", args=[self.pk])

    def clean(self):
        errors = {}
        if self.amount is not None and self.amount <= 0:
            errors["amount"] = "المبلغ يجب أن يكون أكبر من صفر"
        if self.method == "bank_transfer":
            if not self.bank_account_id:
                errors["bank_account"] = "اختر الحساب البنكي الذي استلم التحويل"
            if not self.reference_no:
                errors["reference_no"] = "أدخل رقم الحوالة / المرجع"
        elif self.method == "cheque" and not self.cheque_no:
            errors["cheque_no"] = "أدخل رقم الشيك"
        if self.contract_id and self.tenant_id and self.contract.tenant_id != self.tenant_id:
            errors["tenant"] = "المستأجر لا يطابق مستأجر العقد"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number("RC")
        if self.method != "bank_transfer" and self.method != "cheque" and self.method != "card":
            self.bank_account = None
        super().save(*args, **kwargs)

    def allocated_total(self):
        return q2(self.allocations.aggregate(s=models.Sum("amount"))["s"] or 0)

    def unallocated(self):
        return q2(self.amount - self.allocated_total()) if self.status == self.VALID else Decimal("0")


class ReceiptAllocation(models.Model):
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name="allocations")
    installment = models.ForeignKey("contracts.Installment", on_delete=models.PROTECT, related_name="allocations")
    amount = models.DecimalField(max_digits=12, decimal_places=2)


class PaymentVoucher(TimeStamped, CreatedByMixin):
    VALID, CANCELLED = "valid", "cancelled"
    STATUSES = [(VALID, "ساري"), (CANCELLED, "ملغي")]
    PAYEE = [("owner", "مالك (تحويل إيجارات)"), ("broker", "سمسار (عمولة)"), ("vendor", "مقاول / مورد (فاتورة صيانة)"),
             ("other", "جهة أخرى")]

    number = models.CharField("رقم السند", max_length=30, unique=True, blank=True)
    date = models.DateField("التاريخ", default=timezone.localdate)
    payee_type = models.CharField("نوع المستفيد", max_length=8, choices=PAYEE, default="other")
    owner = models.ForeignKey("properties.Owner", verbose_name="المالك", null=True, blank=True,
                              on_delete=models.PROTECT, related_name="payments")
    commission = models.ForeignKey("contracts.Commission", verbose_name="العمولة", null=True, blank=True,
                                   on_delete=models.PROTECT, related_name="payments")
    maintenance_invoice = models.ForeignKey("maintenance.MaintenanceInvoice", verbose_name="فاتورة الصيانة", null=True,
                                            blank=True, on_delete=models.PROTECT, related_name="payments")
    payee_name = models.CharField("اسم المستفيد", max_length=200, blank=True)
    method = models.CharField("طريقة الدفع", max_length=14, choices=METHODS, default="cash")
    bank_account = models.ForeignKey(BankAccount, verbose_name="الحساب البنكي المحوَّل منه", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="payments")
    reference_no = models.CharField("رقم الحوالة / الشيك", max_length=60, blank=True)
    amount = models.DecimalField("المبلغ", max_digits=12, decimal_places=2)
    description = models.TextField("البيان", blank=True)
    status = models.CharField("الحالة", max_length=10, choices=STATUSES, default=VALID)

    class Meta:
        verbose_name = "سند صرف"
        verbose_name_plural = "سندات الصرف"
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.number

    def get_absolute_url(self):
        return reverse("accounting:payment_detail", args=[self.pk])

    @property
    def payee_display(self):
        if self.owner_id:
            return str(self.owner)
        if self.commission_id:
            return str(self.commission.broker)
        if self.maintenance_invoice_id and self.maintenance_invoice.vendor_id:
            return str(self.maintenance_invoice.vendor)
        return self.payee_name or "—"

    def clean(self):
        errors = {}
        if self.amount is not None and self.amount <= 0:
            errors["amount"] = "المبلغ يجب أن يكون أكبر من صفر"
        if self.method == "bank_transfer" and not self.bank_account_id:
            errors["bank_account"] = "اختر الحساب البنكي المحوَّل منه"
        if self.payee_type == "owner" and not self.owner_id:
            errors["owner"] = "اختر المالك"
        if self.payee_type == "broker" and not self.commission_id:
            errors["commission"] = "اختر العمولة المراد سدادها"
        if self.payee_type == "vendor" and not self.maintenance_invoice_id:
            errors["maintenance_invoice"] = "اختر فاتورة الصيانة"
        if self.payee_type == "other" and not self.payee_name:
            errors["payee_name"] = "أدخل اسم المستفيد"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number("PV")
        super().save(*args, **kwargs)

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import CompanySettings, CreatedByMixin, TimeStamped, next_number
from core.utils import add_months, contract_end, q2


class Contract(TimeStamped, CreatedByMixin):
    DRAFT, ACTIVE, EXPIRED, TERMINATED = "draft", "active", "expired", "terminated"
    STATUSES = [(DRAFT, "مسودة"), (ACTIVE, "ساري"), (EXPIRED, "منتهي"), (TERMINATED, "مفسوخ")]
    INTERVALS = [(1, "شهري"), (2, "كل شهرين"), (3, "ربع سنوي"), (4, "كل 4 أشهر"), (6, "نصف سنوي"), (12, "سنوي (دفعة واحدة)")]
    COMM_TYPES = [("percent", "نسبة من الإيجار %"), ("fixed", "مبلغ ثابت")]

    number = models.CharField("رقم العقد", max_length=30, unique=True, blank=True)
    unit = models.ForeignKey("properties.Unit", verbose_name="الوحدة", on_delete=models.PROTECT, related_name="contracts")
    tenant = models.ForeignKey("parties.Tenant", verbose_name="المستأجر", on_delete=models.PROTECT, related_name="contracts")
    broker = models.ForeignKey("parties.Broker", verbose_name="السمسار", null=True, blank=True,
                               on_delete=models.PROTECT, related_name="contracts")
    status = models.CharField("الحالة", max_length=12, choices=STATUSES, default=ACTIVE)

    start_date = models.DateField("تاريخ البداية")
    duration_months = models.PositiveSmallIntegerField("المدة (بالأشهر)", default=12)
    end_date = models.DateField("تاريخ النهاية", editable=False)
    annual_rent = models.DecimalField("الإيجار السنوي (بدون ضريبة)", max_digits=12, decimal_places=2)
    payment_interval = models.PositiveSmallIntegerField("دورة السداد", choices=INTERVALS, default=1)
    security_deposit = models.DecimalField("مبلغ التأمين", max_digits=12, decimal_places=2, default=Decimal("0"))
    is_taxable = models.BooleanField("خاضع لضريبة القيمة المضافة", default=False)
    vat_rate = models.DecimalField("نسبة الضريبة %", max_digits=5, decimal_places=2, default=Decimal("5.00"))

    commission_type = models.CharField("نوع العمولة", max_length=8, choices=COMM_TYPES, default="percent")
    commission_value = models.DecimalField("قيمة العمولة", max_digits=12, decimal_places=2, default=Decimal("0"))

    terms = models.TextField("بنود وشروط العقد", blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    renewed_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="renewals", editable=False)
    terminated_at = models.DateField("تاريخ الفسخ", null=True, blank=True, editable=False)
    termination_reason = models.CharField("سبب الفسخ", max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "عقد"
        verbose_name_plural = "العقود"
        ordering = ["-start_date", "-id"]

    def __str__(self):
        return f"{self.number} - {self.tenant}"

    def get_absolute_url(self):
        return reverse("contracts:contract_detail", args=[self.pk])

    # ---------- validation ----------
    def clean(self):
        errors = {}
        if self.start_date and self.duration_months:
            self.end_date = contract_end(self.start_date, self.duration_months)
        if self.duration_months is not None and self.duration_months < 1:
            errors["duration_months"] = "المدة يجب أن تكون شهراً واحداً على الأقل"
        if self.annual_rent is not None and self.annual_rent <= 0:
            errors["annual_rent"] = "قيمة الإيجار يجب أن تكون أكبر من صفر"
        if self.status == self.ACTIVE and self.unit_id and self.start_date and self.end_date:
            overlap = Contract.objects.filter(unit_id=self.unit_id, status=self.ACTIVE,
                                              start_date__lte=self.end_date, end_date__gte=self.start_date)
            if self.pk:
                overlap = overlap.exclude(pk=self.pk)
            other = overlap.first()
            if other:
                errors["unit"] = f"الوحدة مؤجرة بالفعل بموجب العقد {other.number} ({other.start_date} → {other.end_date})"
        if self.broker_id is None and self.commission_value:
            self.commission_value = Decimal("0")
        if self.commission_type == "percent" and self.commission_value and self.commission_value > 100:
            errors["commission_value"] = "النسبة لا يمكن أن تتجاوز 100%"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number("CT")
        if not self.terms:
            self.terms = CompanySettings.get().default_terms
        self.end_date = contract_end(self.start_date, self.duration_months)
        super().save(*args, **kwargs)
        self.sync_commission()

    # ---------- money ----------
    @property
    def total_rent(self) -> Decimal:
        return q2(self.annual_rent * self.duration_months / 12)

    @property
    def tax_label(self):
        return f"خاضع {self.vat_rate:g}%" if self.is_taxable else "غير خاضع"

    @property
    def installments_count(self) -> int:
        return -(-self.duration_months // self.payment_interval)  # ceil

    @property
    def effective_vat_rate(self):
        return self.vat_rate if self.is_taxable else Decimal("0")

    @property
    def vat_total(self) -> Decimal:
        return q2(sum((i.vat_amount for i in self.installments.all()), Decimal("0")))

    @property
    def grand_total(self) -> Decimal:
        return q2(sum((i.total for i in self.installments.all()), Decimal("0")))

    def outstanding(self) -> Decimal:
        return q2(sum((i.balance for i in self.installments.all()), Decimal("0")))

    def paid_total(self) -> Decimal:
        return q2(sum((i.paid_amount for i in self.installments.all()), Decimal("0")))

    def overdue_amount(self) -> Decimal:
        return q2(sum((i.balance for i in self.installments.all() if i.is_overdue), Decimal("0")))

    @property
    def commission_amount(self) -> Decimal:
        if not self.broker_id or not self.commission_value:
            return Decimal("0")
        if self.commission_type == "percent":
            return q2(self.total_rent * self.commission_value / 100)
        return q2(self.commission_value)

    def sync_commission(self):
        """Keep a single commission record in line with the contract (never touches a paid one)."""
        try:
            existing = self.commission
        except Commission.DoesNotExist:
            existing = None
        amount = self.commission_amount
        if self.status in (self.DRAFT,) or not self.broker_id or amount <= 0:
            if existing and existing.status == "unpaid":
                existing.delete()
            return
        if existing is None:
            Commission.objects.create(contract=self, broker=self.broker, amount=amount)
        elif existing.status == "unpaid":
            existing.broker, existing.amount = self.broker, amount
            existing.save()

    @property
    def days_left(self):
        return (self.end_date - timezone.localdate()).days

    @property
    def is_expiring_soon(self):
        return self.status == self.ACTIVE and 0 <= self.days_left <= 60


class Installment(TimeStamped):
    PENDING, PARTIAL, PAID, RESCHEDULED = "pending", "partial", "paid", "rescheduled"
    STATUSES = [(PENDING, "مستحقة"), (PARTIAL, "مدفوعة جزئياً"), (PAID, "مدفوعة"), (RESCHEDULED, "أُعيدت جدولتها")]

    contract = models.ForeignKey(Contract, verbose_name="العقد", on_delete=models.CASCADE, related_name="installments")
    seq = models.PositiveSmallIntegerField("الرقم", default=1)
    label = models.CharField("البيان", max_length=100, blank=True)
    due_date = models.DateField("تاريخ الاستحقاق")
    base_amount = models.DecimalField("الإيجار", max_digits=12, decimal_places=2, default=Decimal("0"))
    vat_amount = models.DecimalField("الضريبة", max_digits=12, decimal_places=2, default=Decimal("0"))
    carried_base = models.DecimalField("متأخرات مرحّلة (إيجار)", max_digits=12, decimal_places=2, default=Decimal("0"))
    carried_vat = models.DecimalField("متأخرات مرحّلة (ضريبة)", max_digits=12, decimal_places=2, default=Decimal("0"))
    paid_amount = models.DecimalField("المدفوع", max_digits=12, decimal_places=2, default=Decimal("0"))
    written_forward = models.DecimalField("المرحّل لدفعة أخرى", max_digits=12, decimal_places=2, default=Decimal("0"))
    status = models.CharField("الحالة", max_length=12, choices=STATUSES, default=PENDING)
    rescheduled_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="rescheduled_from", verbose_name="رُحّلت إلى")
    notes = models.CharField("ملاحظات", max_length=300, blank=True)

    class Meta:
        verbose_name = "دفعة"
        verbose_name_plural = "الدفعات"
        ordering = ["due_date", "seq"]

    def __str__(self):
        return f"{self.contract.number} / {self.seq}"

    @property
    def total(self) -> Decimal:
        return q2(self.base_amount + self.vat_amount + self.carried_base + self.carried_vat)

    @property
    def vat_total(self) -> Decimal:
        return q2(self.vat_amount + self.carried_vat)

    @property
    def balance(self) -> Decimal:
        return q2(self.total - self.paid_amount - self.written_forward)

    @property
    def is_overdue(self) -> bool:
        return self.status in (self.PENDING, self.PARTIAL) and self.balance > 0 and self.due_date < timezone.localdate()

    @property
    def display_status(self) -> str:
        return "overdue" if self.is_overdue else self.status

    @property
    def display_status_label(self) -> str:
        return "متأخرة" if self.is_overdue else self.get_status_display()

    @property
    def days_overdue(self) -> int:
        return max((timezone.localdate() - self.due_date).days, 0) if self.is_overdue else 0

    def refresh_status(self, save=True):
        if self.balance <= 0:
            self.status = self.RESCHEDULED if self.written_forward > 0 else self.PAID
        elif self.paid_amount > 0:
            self.status = self.PARTIAL
        else:
            self.status = self.PENDING
        if save:
            self.save()

    def get_absolute_url(self):
        return self.contract.get_absolute_url()

    @property
    def actions_html(self):
        from django.utils.html import format_html
        parts = []
        if self.balance > 0 and self.status in (self.PENDING, self.PARTIAL):
            parts.append(format_html(
                '<a class="btn btn-sm btn-success" title="سند قبض" href="{}?contract={}&tenant={}&purpose=rent&installment={}"><i class="bi bi-receipt"></i> قبض</a>',
                reverse("accounting:receipt_create"), self.contract_id, self.contract.tenant_id, self.pk))
            parts.append(format_html(
                '<a class="btn btn-sm btn-outline-secondary" title="إعادة جدولة" href="{}?pre={}"><i class="bi bi-calendar2-plus"></i></a>',
                reverse("contracts:reschedule", args=[self.contract_id]), self.pk))
        parts.append(format_html('<a class="btn btn-sm btn-outline-secondary" title="تعديل" href="{}"><i class="bi bi-pencil"></i></a>',
                                 reverse("contracts:installment_update", args=[self.pk])))
        return format_html('<div class="d-flex gap-1 justify-content-end">{}</div>', format_html("".join("{}" for _ in parts), *parts))


class RescheduleLog(TimeStamped, CreatedByMixin):
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="reschedules", verbose_name="العقد")
    from_installment = models.ForeignKey(Installment, on_delete=models.CASCADE, related_name="+", verbose_name="من دفعة")
    to_installment = models.ForeignKey(Installment, on_delete=models.CASCADE, related_name="+", verbose_name="إلى دفعة")
    amount = models.DecimalField("المبلغ المرحّل", max_digits=12, decimal_places=2)
    reason = models.CharField("السبب", max_length=300, blank=True)

    class Meta:
        verbose_name = "إعادة جدولة"
        verbose_name_plural = "سجل إعادة الجدولة"
        ordering = ["-created_at"]


class Commission(TimeStamped):
    UNPAID, PAID = "unpaid", "paid"
    STATUSES = [(UNPAID, "غير مدفوعة"), (PAID, "مدفوعة")]
    contract = models.OneToOneField(Contract, on_delete=models.CASCADE, related_name="commission", verbose_name="العقد")
    broker = models.ForeignKey("parties.Broker", on_delete=models.PROTECT, related_name="commissions", verbose_name="السمسار")
    amount = models.DecimalField("مبلغ العمولة", max_digits=12, decimal_places=2)
    status = models.CharField("الحالة", max_length=8, choices=STATUSES, default=UNPAID)
    paid_date = models.DateField("تاريخ الدفع", null=True, blank=True)
    notes = models.CharField("ملاحظات", max_length=300, blank=True)

    class Meta:
        verbose_name = "عمولة"
        verbose_name_plural = "العمولات"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.broker} - {self.contract.number}"

    def get_absolute_url(self):
        return reverse("accounting:commission_detail", args=[self.pk])

    @property
    def actions_html(self):
        from django.utils.html import format_html
        if self.status == self.UNPAID:
            return format_html('<a class="btn btn-sm btn-success" href="{}?commission={}"><i class="bi bi-cash-stack"></i> سداد</a>',
                               reverse("accounting:payment_create"), self.pk)
        return ""


class DeliveryVoucher(TimeStamped, CreatedByMixin):
    HANDOVER, RETURN = "handover", "return"
    KINDS = [(HANDOVER, "تسليم الوحدة للمستأجر"), (RETURN, "استلام الوحدة من المستأجر")]

    number = models.CharField("رقم السند", max_length=30, unique=True, blank=True)
    date = models.DateField("التاريخ", default=timezone.localdate)
    kind = models.CharField("نوع السند", max_length=10, choices=KINDS, default=HANDOVER)
    contract = models.ForeignKey(Contract, verbose_name="العقد", on_delete=models.PROTECT, related_name="deliveries")
    keys_count = models.PositiveSmallIntegerField("عدد المفاتيح", default=1)
    remotes_count = models.PositiveSmallIntegerField("عدد الريموتات / البطاقات", default=0)
    electricity_reading = models.CharField("قراءة الكهرباء", max_length=30, blank=True)
    water_reading = models.CharField("قراءة المياه", max_length=30, blank=True)
    gas_reading = models.CharField("قراءة الغاز", max_length=30, blank=True)
    condition_notes = models.TextField("حالة الوحدة والملاحظات", blank=True,
                                       help_text="مثال: حالة الدهان، التكييف، الأجهزة، أي أضرار قائمة")
    delivered_by = models.CharField("المسلِّم", max_length=120, blank=True)
    received_by = models.CharField("المستلِم", max_length=120, blank=True)

    class Meta:
        verbose_name = "سند تسليم"
        verbose_name_plural = "سندات التسليم"
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.number

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number("DL")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("contracts:delivery_detail", args=[self.pk])

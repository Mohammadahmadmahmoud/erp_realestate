from decimal import Decimal

from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import CompanySettings, CreatedByMixin, TimeStamped, next_number
from core.utils import add_months, q2
from datetime import timedelta


py_property = property  # model fields named `property` shadow the builtin inside class bodies


class MaintenanceCategory(TimeStamped):
    name = models.CharField("اسم القسم", max_length=100, unique=True)
    icon = models.CharField("أيقونة (Bootstrap Icons)", max_length=40, default="bi-tools")
    is_utility = models.BooleanField("قسم فواتير خدمات", default=False,
                                     help_text="مثل الكهرباء والمياه والإنترنت والغاز")
    order = models.PositiveSmallIntegerField("الترتيب", default=0)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "قسم صيانة"
        verbose_name_plural = "أقسام الصيانة"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("maintenance:category_detail", args=[self.pk])

    @py_property
    def kind_label(self):
        return "فواتير خدمات" if self.is_utility else "صيانة"


class Vendor(TimeStamped):
    name = models.CharField("الاسم", max_length=200)
    specialty = models.CharField("التخصص", max_length=100, blank=True)
    phone = models.CharField("الهاتف", max_length=50, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    tax_number = models.CharField("الرقم الضريبي", max_length=50, blank=True)
    notes = models.TextField("ملاحظات", blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "مقاول / مورد"
        verbose_name_plural = "المقاولون والموردون"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("maintenance:vendor_detail", args=[self.pk])


class MaintenanceRequest(TimeStamped, CreatedByMixin):
    PRIORITIES = [("low", "منخفضة"), ("medium", "متوسطة"), ("high", "عالية"), ("urgent", "عاجلة")]
    STATUSES = [("new", "جديد"), ("assigned", "مُسند"), ("in_progress", "قيد التنفيذ"),
                ("completed", "مكتمل"), ("cancelled", "ملغي")]

    number = models.CharField("رقم الطلب", max_length=30, unique=True, blank=True)
    property = models.ForeignKey("properties.Property", verbose_name="العقار", on_delete=models.PROTECT, related_name="maintenance_requests")
    unit = models.ForeignKey("properties.Unit", verbose_name="الوحدة", null=True, blank=True, on_delete=models.PROTECT, related_name="maintenance_requests")
    category = models.ForeignKey(MaintenanceCategory, verbose_name="القسم", on_delete=models.PROTECT, related_name="requests")
    title = models.CharField("عنوان الطلب", max_length=200)
    description = models.TextField("الوصف", blank=True)
    priority = models.CharField("الأولوية", max_length=8, choices=PRIORITIES, default="medium")
    status = models.CharField("الحالة", max_length=12, choices=STATUSES, default="new")
    reported_by = models.CharField("مقدّم الطلب", max_length=120, blank=True)
    reported_date = models.DateField("تاريخ الطلب", default=timezone.localdate)
    scheduled_date = models.DateField("موعد التنفيذ", null=True, blank=True)
    completed_date = models.DateField("تاريخ الإنجاز", null=True, blank=True)
    vendor = models.ForeignKey(Vendor, verbose_name="المقاول / الفني", null=True, blank=True, on_delete=models.SET_NULL, related_name="requests")
    estimated_cost = models.DecimalField("التكلفة التقديرية", max_digits=12, decimal_places=2, default=Decimal("0"))
    schedule = models.ForeignKey("maintenance.PeriodicSchedule", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="requests", editable=False)
    notes = models.TextField("ملاحظات", blank=True)

    class Meta:
        verbose_name = "طلب صيانة"
        verbose_name_plural = "طلبات الصيانة"
        ordering = ["-reported_date", "-id"]

    def __str__(self):
        return f"{self.number} - {self.title}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.unit_id and self.property_id and self.unit.property_id != self.property_id:
            raise ValidationError({"unit": "الوحدة لا تتبع العقار المختار"})

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number("MR")
        if self.status == "completed" and not self.completed_date:
            self.completed_date = timezone.localdate()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("maintenance:request_detail", args=[self.pk])

    @py_property
    def is_late(self):
        return self.status in ("new", "assigned", "in_progress") and bool(self.scheduled_date) and self.scheduled_date < timezone.localdate()

    def invoices_total(self):
        return q2(sum((i.total for i in self.invoices.all()), Decimal("0")))


class MaintenanceInvoice(TimeStamped, CreatedByMixin):
    CHARGED = [("company", "الشركة"), ("owner", "المالك"), ("tenant", "المستأجر")]
    PAY = [("unpaid", "غير مدفوعة"), ("paid", "مدفوعة")]

    number = models.CharField("رقم الفاتورة الداخلي", max_length=30, unique=True, blank=True)
    category = models.ForeignKey(MaintenanceCategory, verbose_name="القسم", on_delete=models.PROTECT, related_name="invoices")
    property = models.ForeignKey("properties.Property", verbose_name="العقار", on_delete=models.PROTECT, related_name="maintenance_invoices")
    unit = models.ForeignKey("properties.Unit", verbose_name="الوحدة", null=True, blank=True, on_delete=models.PROTECT, related_name="maintenance_invoices")
    request = models.ForeignKey(MaintenanceRequest, verbose_name="طلب الصيانة", null=True, blank=True, on_delete=models.SET_NULL, related_name="invoices")
    vendor = models.ForeignKey(Vendor, verbose_name="المقاول / المزوّد", null=True, blank=True, on_delete=models.SET_NULL, related_name="invoices")
    supplier_invoice_no = models.CharField("رقم فاتورة المورد / الحساب", max_length=60, blank=True)
    invoice_date = models.DateField("تاريخ الفاتورة", default=timezone.localdate)
    due_date = models.DateField("تاريخ الاستحقاق", null=True, blank=True)
    period_from = models.DateField("فترة الفاتورة من", null=True, blank=True)
    period_to = models.DateField("فترة الفاتورة إلى", null=True, blank=True)
    description = models.CharField("البيان", max_length=300, blank=True)
    amount = models.DecimalField("المبلغ (بدون ضريبة)", max_digits=12, decimal_places=2)
    is_taxable = models.BooleanField("تخضع للضريبة", default=False)
    vat_amount = models.DecimalField("الضريبة", max_digits=12, decimal_places=2, default=Decimal("0"), editable=False)
    charged_to = models.CharField("تُحمَّل على", max_length=8, choices=CHARGED, default="company")
    payment_status = models.CharField("حالة السداد", max_length=8, choices=PAY, default="unpaid")
    paid_date = models.DateField("تاريخ السداد", null=True, blank=True, editable=False)
    attachment = models.FileField("مرفق الفاتورة", upload_to="invoices/%Y/%m/", blank=True)
    notes = models.TextField("ملاحظات", blank=True)

    class Meta:
        verbose_name = "فاتورة صيانة / خدمة"
        verbose_name_plural = "فواتير الصيانة والخدمات"
        ordering = ["-invoice_date", "-id"]

    def __str__(self):
        return f"{self.number} - {self.category}"

    @py_property
    def total(self):
        return q2(self.amount + self.vat_amount)

    @py_property
    def status(self):  # for generic badge columns
        return self.payment_status

    @py_property
    def is_overdue(self):
        return self.payment_status == "unpaid" and bool(self.due_date) and self.due_date < timezone.localdate()

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.amount is not None and self.amount < 0:
            errors["amount"] = "المبلغ لا يمكن أن يكون سالباً"
        if self.unit_id and self.property_id and self.unit.property_id != self.property_id:
            errors["unit"] = "الوحدة لا تتبع العقار المختار"
        if self.period_from and self.period_to and self.period_to < self.period_from:
            errors["period_to"] = "نهاية الفترة قبل بدايتها"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = next_number("MI")
        rate = CompanySettings.get().vat_rate
        self.vat_amount = q2(self.amount * rate / 100) if self.is_taxable else Decimal("0")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("maintenance:invoice_detail", args=[self.pk])


class PeriodicSchedule(TimeStamped):
    FREQ = [("weekly", "أسبوعي"), ("monthly", "شهري"), ("quarterly", "ربع سنوي"), ("semiannual", "نصف سنوي"), ("annual", "سنوي")]

    title = models.CharField("عنوان المتابعة", max_length=200, help_text="مثال: تنظيف مكيفات المبنى، فحص خزانات المياه")
    property = models.ForeignKey("properties.Property", verbose_name="العقار", on_delete=models.PROTECT, related_name="schedules")
    unit = models.ForeignKey("properties.Unit", verbose_name="الوحدة (اختياري)", null=True, blank=True, on_delete=models.PROTECT, related_name="schedules")
    category = models.ForeignKey(MaintenanceCategory, verbose_name="القسم", on_delete=models.PROTECT, related_name="schedules")
    frequency = models.CharField("التكرار", max_length=12, choices=FREQ, default="quarterly")
    next_due_date = models.DateField("موعد التنفيذ القادم")
    last_done_date = models.DateField("آخر تنفيذ", null=True, blank=True, editable=False)
    vendor = models.ForeignKey(Vendor, verbose_name="المقاول المعتاد", null=True, blank=True, on_delete=models.SET_NULL, related_name="schedules")
    estimated_cost = models.DecimalField("التكلفة التقديرية", max_digits=12, decimal_places=2, default=Decimal("0"))
    is_active = models.BooleanField("نشط", default=True)
    notes = models.TextField("ملاحظات", blank=True)

    class Meta:
        verbose_name = "متابعة دورية"
        verbose_name_plural = "المتابعة الدورية"
        ordering = ["next_due_date"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("maintenance:schedule_detail", args=[self.pk])

    def advance(self, d):
        return {"weekly": lambda x: x + timedelta(days=7), "monthly": lambda x: add_months(x, 1),
                "quarterly": lambda x: add_months(x, 3), "semiannual": lambda x: add_months(x, 6),
                "annual": lambda x: add_months(x, 12)}[self.frequency](d)

    @py_property
    def days_left(self):
        return (self.next_due_date - timezone.localdate()).days

    @py_property
    def due_state(self):
        if not self.is_active:
            return "closed"
        d = self.days_left
        return "overdue" if d < 0 else "due" if d <= 7 else "upcoming" if d <= 30 else "active"

    @py_property
    def due_state_label(self):
        d = self.days_left
        if not self.is_active:
            return "متوقف"
        return f"متأخرة {-d} يوم" if d < 0 else "اليوم" if d == 0 else f"بعد {d} يوم"

    @py_property
    def actions_html(self):
        from django.utils.html import format_html
        if not self.is_active:
            return ""
        return format_html('<button type="button" class="btn btn-sm btn-success" data-post="{}" data-confirm="تسجيل تنفيذ «{}» وترحيل الموعد القادم؟">'
                           '<i class="bi bi-check2-circle"></i> تم التنفيذ</button>',
                           reverse("maintenance:schedule_done", args=[self.pk]), self.title)

    def mark_done(self, done_on=None, user=None):
        """Log a completed request for history and roll the schedule to the next occurrence."""
        done_on = done_on or timezone.localdate()
        req = MaintenanceRequest.objects.create(
            property=self.property, unit=self.unit, category=self.category, title=self.title,
            description="تنفيذ متابعة دورية", status="completed", completed_date=done_on,
            reported_date=done_on, vendor=self.vendor, estimated_cost=self.estimated_cost,
            schedule=self, created_by=user, reported_by="نظام المتابعة الدورية")
        nxt = self.advance(max(self.next_due_date, done_on) if self.next_due_date > done_on else done_on)
        # never schedule in the past (e.g. several missed cycles)
        while nxt <= done_on:
            nxt = self.advance(nxt)
        self.last_done_date, self.next_due_date = done_on, nxt
        self.save()
        return req

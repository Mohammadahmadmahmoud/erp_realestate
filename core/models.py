from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.db.models import F
from django.utils import timezone

DEFAULT_TERMS = """١. يلتزم المستأجر باستخدام العين المؤجرة في الغرض المخصص لها بموجب هذا العقد، ولا يحق له تغيير النشاط أو التأجير من الباطن إلا بموافقة كتابية مسبقة من المؤجر.
٢. يلتزم المستأجر بسداد الأجرة في المواعيد المحددة في جدول الدفعات، وفي حال التأخر يحق للمؤجر المطالبة بالأجرة المتأخرة واتخاذ الإجراءات النظامية.
٣. يدفع المستأجر مبلغ التأمين المحدد في العقد، ويُرد له عند انتهاء العقد وتسليم العين بالحالة التي استلمها بها، بعد خصم أي أضرار أو مستحقات.
٤. يتحمل المستأجر فواتير الكهرباء والمياه والغاز والإنترنت وأي خدمات أخرى طوال مدة العقد ما لم يُنص على خلاف ذلك.
٥. تقع أعمال الصيانة الدورية والتشغيلية البسيطة (التكييف، التنظيف، السباكة الخفيفة) على المستأجر، وتقع الصيانة الإنشائية على المؤجر.
٦. لا يجوز للمستأجر إجراء أي تعديلات أو إضافات على العين المؤجرة دون موافقة كتابية من المؤجر.
٧. يلتزم المستأجر بتسليم العين المؤجرة عند انتهاء العقد بالحالة التي استلمها بها، مع مراعاة الاستهلاك العادي.
٨. يجوز تجديد العقد باتفاق الطرفين قبل انتهائه بمدة لا تقل عن ٣٠ يوماً.
٩. تخضع الأجرة لضريبة القيمة المضافة وفق النظام المعمول به متى كانت العين خاضعة للضريبة، وتُضاف إلى كل دفعة.
١٠. في حال النزاع يتم اللجوء إلى الجهات القضائية المختصة وفق القوانين المعمول بها."""


class TimeStamped(models.Model):
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("آخر تعديل", auto_now=True)

    class Meta:
        abstract = True


class CompanySettings(models.Model):
    """Singleton holding company identity, VAT defaults and default contract terms."""

    name = models.CharField("اسم الشركة", max_length=200, default="شركة إدارة العقارات")
    trn = models.CharField("الرقم الضريبي (TRN)", max_length=50, blank=True)
    address = models.CharField("العنوان", max_length=300, blank=True)
    phone = models.CharField("الهاتف", max_length=50, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    vat_rate = models.DecimalField("نسبة ضريبة القيمة المضافة %", max_digits=5, decimal_places=2, default=Decimal("5.00"))
    currency = models.CharField("رمز العملة", max_length=10, default="AED")
    currency_name = models.CharField("اسم العملة (للتفقيط)", max_length=30, default="درهم")
    default_terms = models.TextField("شروط العقد الافتراضية", default=DEFAULT_TERMS)
    logo = models.ImageField("الشعار", upload_to="logo/", blank=True)

    class Meta:
        verbose_name = "إعدادات الشركة"
        verbose_name_plural = "إعدادات الشركة"

    def __str__(self):
        return self.name

    @classmethod
    def get(cls):
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create()
        return obj


class NumberSequence(models.Model):
    key = models.CharField(max_length=50, unique=True)
    last_value = models.PositiveIntegerField(default=0)


@transaction.atomic
def next_number(prefix: str, width: int = 4) -> str:
    """Gap-free per-year document numbers, e.g. RC-2026-0001 (atomic UPDATE, safe under concurrency)."""
    year = timezone.localdate().year
    key = f"{prefix}-{year}"
    seq, _ = NumberSequence.objects.get_or_create(key=key)
    NumberSequence.objects.filter(pk=seq.pk).update(last_value=F("last_value") + 1)
    seq.refresh_from_db()
    return f"{key}-{seq.last_value:0{width}d}"


class CreatedByMixin(models.Model):
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="أنشئ بواسطة", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", editable=False,
    )

    class Meta:
        abstract = True

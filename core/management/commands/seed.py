"""Base data (groups, maintenance sections) and optional demo data.

    python manage.py seed            # production-safe: groups + maintenance sections + company settings
    python manage.py seed --demo     # + demo owners, properties, contracts, receipts, maintenance
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.access import ACCOUNTANT, MAINTENANCE, MANAGER
from core.models import CompanySettings
from core.utils import add_months, q2

CATEGORIES = [
    ("صيانة التكييف", "bi-snow2", False), ("تنظيف", "bi-stars", False), ("صيانة التسريب", "bi-droplet-half", False),
    ("فواتير الكهرباء والمياه", "bi-lightning-charge", True), ("فاتورة الإنترنت", "bi-wifi", True),
    ("الغاز", "bi-fire", True), ("أعمال أخرى", "bi-tools", False),
]


class Command(BaseCommand):
    help = "Create groups, maintenance sections and (optionally) demo data"

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true")

    def handle(self, *a, demo=False, **o):
        from maintenance.models import MaintenanceCategory
        for g in (MANAGER, ACCOUNTANT, MAINTENANCE):
            Group.objects.get_or_create(name=g)
        for i, (name, icon, util) in enumerate(CATEGORIES):
            MaintenanceCategory.objects.get_or_create(name=name, defaults=dict(icon=icon, is_utility=util, order=i))
        CompanySettings.get()
        self.stdout.write("base data ready")
        if demo:
            self.demo()

    def user(self, username, group, superuser=False):
        u, created = User.objects.get_or_create(username=username, defaults=dict(
            is_staff=superuser, is_superuser=superuser, first_name=username))
        if created:
            u.set_password(f"{username}@12345")
            u.save()
        if group:
            u.groups.add(Group.objects.get(name=group))
        return u

    @transaction.atomic
    def demo(self):
        from accounting.models import BankAccount
        from accounting.models import Receipt
        from accounting import services as acc
        from contracts.models import Contract, DeliveryVoucher
        from contracts import services as cs
        from maintenance.models import MaintenanceCategory as C, MaintenanceInvoice, MaintenanceRequest, PeriodicSchedule, Vendor
        from parties.models import Broker, Tenant
        from properties.models import Owner, Property, Unit, UtilityAccount

        if Owner.objects.exists():
            self.stdout.write("demo data already present — skipped")
            return
        admin = self.user("admin", None, True)
        self.user("accountant", ACCOUNTANT)
        self.user("maintenance", MAINTENANCE)
        self.user("manager", MANAGER)
        s = CompanySettings.get()
        s.name, s.trn, s.phone, s.address = "شركة الأفق لإدارة العقارات", "100234567800003", "+971 4 000 0000", "دبي - الخليج التجاري"
        s.save()
        today = timezone.localdate()

        bank = BankAccount.objects.create(bank_name="بنك الإمارات دبي الوطني", account_name="شركة الأفق لإدارة العقارات",
                                          account_number="1012345678", iban="AE070331234567890123456", opening_balance=Decimal("50000"))
        BankAccount.objects.create(bank_name="بنك أبوظبي الأول", account_name="شركة الأفق - حساب الملاك",
                                   account_number="9876543210", iban="AE260351234567890123456")
        o1 = Owner.objects.create(name="عبدالله الراشد", phone="0501110000", management_fee_percent=5, bank_name="ENBD", iban="AE110260001234567890123")
        o2 = Owner.objects.create(name="شركة النخبة للاستثمار", phone="0502220000", management_fee_percent=7)
        p1 = Property.objects.create(name="برج الياسمين", owner=o1, property_type="residential", is_taxable=False, city="دبي", district="الخليج التجاري", floors=12)
        p2 = Property.objects.create(name="مركز الأعمال", owner=o2, property_type="commercial", is_taxable=True, city="دبي", district="شارع الشيخ زايد", floors=6)
        units = []
        for n in range(101, 107):
            units.append(Unit.objects.create(property=p1, unit_number=str(n), unit_type="apartment", floor=str(n // 100), area_sqm=95, bedrooms=2, bathrooms=2, base_annual_rent=Decimal("60000") + (n - 101) * 2000))
        for n in range(1, 5):
            units.append(Unit.objects.create(property=p2, unit_number=f"S-{n}", unit_type="shop" if n < 3 else "office", floor="1", area_sqm=70 + n * 10, base_annual_rent=Decimal("120000") + n * 5000))
        UtilityAccount.objects.create(unit=units[0], kind="electricity", provider="DEWA", account_number="2012345678")
        UtilityAccount.objects.create(unit=units[0], kind="internet", provider="Etisalat", account_number="EI-448821")

        b1 = Broker.objects.create(name="سالم المنصوري", phone="0503330000", default_commission_percent=Decimal("2.5"))
        b2 = Broker.objects.create(name="مكتب الريادة العقاري", phone="0504440000", default_commission_percent=Decimal("5"))
        names = ["أحمد خالد", "مريم الكعبي", "شركة البناء الحديث ذ.م.م", "يوسف حداد", "نورة السويدي", "خالد المطيري", "شركة رؤية للتجارة"]
        tenants = [Tenant.objects.create(name=n, phone=f"05011{i:05d}", tenant_type="company" if "شركة" in n else "individual",
                                         id_number=f"784-1990-{1000000+i}") for i, n in enumerate(names)]

        specs = [(0, 0, -5, 12, 1, b1), (1, 1, -3, 12, 1, None), (2, 6, -4, 12, 3, b2), (3, 7, -2, 12, 1, b1),
                 (4, 2, -7, 12, 12, None), (5, 8, -1, 12, 6, b2), (6, 9, -2, 12, 1, None)]
        contracts = []
        for ti, ui, off, dur, interval, br in specs:
            u = units[ui]
            c = Contract(unit=u, tenant=tenants[ti], broker=br, start_date=add_months(today.replace(day=1), off), duration_months=dur,
                         annual_rent=u.base_annual_rent, payment_interval=interval, security_deposit=q2(u.base_annual_rent / 12),
                         is_taxable=u.property.is_taxable, vat_rate=Decimal("5"), status="active",
                         commission_type="percent", commission_value=br.default_commission_percent if br else 0, created_by=admin)
            c.full_clean()
            c.save()
            cs.generate_schedule(c)
            contracts.append(c)
        # payments: contract 0 fully paid to date except last 2 (overdue), others partly
        for idx, c in enumerate(contracts):
            due = [i for i in c.installments.all() if i.due_date <= today]
            pay_n = max(len(due) - (2 if idx in (0, 3) else 0), 0)
            for inst in due[:pay_n]:
                r = Receipt(contract=c, tenant=c.tenant, date=inst.due_date, purpose="rent", amount=inst.total,
                            method="bank_transfer" if idx % 2 else "cash", bank_account=bank if idx % 2 else None,
                            reference_no=f"TRX{idx}{inst.seq:03d}" if idx % 2 else "", created_by=admin)
                acc.post_receipt(r, auto=True)
        DeliveryVoucher.objects.create(contract=contracts[0], kind="handover", date=contracts[0].start_date, keys_count=3,
                                       electricity_reading="12045", water_reading="330", condition_notes="الوحدة بحالة ممتازة", delivered_by="شركة الأفق", received_by="أحمد خالد")

        v1 = Vendor.objects.create(name="شركة النسيم للتكييف", specialty="تكييف", phone="0505550000")
        v2 = Vendor.objects.create(name="مؤسسة الصفاء للنظافة", specialty="تنظيف", phone="0506660000")
        cat = {c.name: c for c in C.objects.all()}
        r1 = MaintenanceRequest.objects.create(property=p1, unit=units[0], category=cat["صيانة التكييف"], title="المكيف لا يبرّد في غرفة النوم", priority="high", status="in_progress", vendor=v1, scheduled_date=today + timedelta(days=1), reported_by="أحمد خالد", estimated_cost=350)
        MaintenanceRequest.objects.create(property=p1, unit=units[1], category=cat["صيانة التسريب"], title="تسريب تحت مغسلة المطبخ", priority="urgent", status="new", scheduled_date=today - timedelta(days=1))
        MaintenanceInvoice.objects.create(category=cat["صيانة التكييف"], property=p1, unit=units[0], request=r1, vendor=v1, invoice_date=today, amount=Decimal("380"), charged_to="tenant", description="تغيير مكثف + شحن غاز")
        MaintenanceInvoice.objects.create(category=cat["فواتير الكهرباء والمياه"], property=p2, invoice_date=today - timedelta(days=10), due_date=today - timedelta(days=2), amount=Decimal("4200"), is_taxable=True, charged_to="owner", supplier_invoice_no="DEWA-77120", description="فاتورة كهرباء ومياه للمبنى")
        MaintenanceInvoice.objects.create(category=cat["فاتورة الإنترنت"], property=p1, unit=units[0], invoice_date=today - timedelta(days=5), due_date=today + timedelta(days=10), amount=Decimal("389"), supplier_invoice_no="EI-448821")
        MaintenanceInvoice.objects.create(category=cat["الغاز"], property=p1, invoice_date=today - timedelta(days=3), amount=Decimal("1150"), charged_to="owner", vendor=None)
        PeriodicSchedule.objects.create(title="تنظيف وفحص مكيفات المبنى", property=p1, category=cat["صيانة التكييف"], frequency="quarterly", next_due_date=today + timedelta(days=4), vendor=v1, estimated_cost=2400)
        PeriodicSchedule.objects.create(title="تنظيف المناطق المشتركة", property=p2, category=cat["تنظيف"], frequency="weekly", next_due_date=today - timedelta(days=2), vendor=v2, estimated_cost=600)
        PeriodicSchedule.objects.create(title="فحص خزانات المياه والتسريب", property=p1, category=cat["صيانة التسريب"], frequency="semiannual", next_due_date=today + timedelta(days=25))
        self.stdout.write(self.style.SUCCESS("demo data created — users: admin/accountant/maintenance/manager, password: <username>@12345"))

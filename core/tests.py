from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounting import services as acc
from accounting.models import BankAccount, PaymentVoucher, Receipt
from contracts import services as cs
from contracts.models import Commission, Contract, Installment
from maintenance.models import MaintenanceCategory, MaintenanceInvoice, PeriodicSchedule
from parties.models import Broker, Tenant
from properties.models import Owner, Property, Unit


def make_contract(taxable=True, months=12, interval=1, rent="100000", start=None, unit=None, broker=None, comm="0", status="active"):
    owner = Owner.objects.first() or Owner.objects.create(name="مالك")
    prop = Property.objects.first() or Property.objects.create(name="عقار", owner=owner, is_taxable=taxable)
    unit = unit or Unit.objects.create(property=prop, unit_number=str(Unit.objects.count() + 1), base_annual_rent=Decimal(rent))
    tenant = Tenant.objects.first() or Tenant.objects.create(name="مستأجر", phone="050")
    c = Contract(unit=unit, tenant=tenant, broker=broker, start_date=start or date(2025, 1, 31), duration_months=months,
                 annual_rent=Decimal(rent), payment_interval=interval, is_taxable=taxable, vat_rate=Decimal("5"),
                 status=status, commission_type="percent", commission_value=Decimal(comm))
    c.full_clean()
    c.save()
    cs.generate_schedule(c)
    return c


class ScheduleTests(TestCase):
    def test_sum_equals_total_and_rounding(self):
        c = make_contract(rent="100000", months=12, interval=3)  # 4 installments of 25000
        rows = list(c.installments.all())
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(r.base_amount for r in rows), c.total_rent)
        c2 = make_contract(rent="10000", months=12, interval=1, start=date(2025, 3, 1), unit=Unit.objects.create(property=Property.objects.first(), unit_number="X", base_annual_rent=1))
        self.assertEqual(sum(r.base_amount for r in c2.installments.all()), Decimal("10000.00"))

    def test_vat_only_when_taxable(self):
        c = make_contract(taxable=True)
        self.assertEqual(c.installments.first().vat_amount, (c.installments.first().base_amount * Decimal("0.05")).quantize(Decimal("0.01")))
        n = make_contract(taxable=False, start=date(2026, 1, 1), unit=Unit.objects.create(property=Property.objects.first(), unit_number="N", base_annual_rent=1))
        self.assertEqual(n.vat_total, 0)

    def test_month_end_dates_clip(self):
        c = make_contract(start=date(2025, 1, 31), interval=1)
        dues = [i.due_date for i in c.installments.all()]
        self.assertEqual(dues[1], date(2025, 2, 28))
        self.assertEqual(c.end_date, date(2026, 1, 30))

    def test_overlap_blocked(self):
        c = make_contract()
        dup = Contract(unit=c.unit, tenant=c.tenant, start_date=c.start_date, duration_months=6, annual_rent=1000, status="active")
        with self.assertRaises(ValidationError):
            dup.full_clean()

    def test_regenerate_refused_after_payment(self):
        c = make_contract()
        acc.post_receipt(Receipt(contract=c, tenant=c.tenant, amount=Decimal("500"), method="cash"), auto=True)
        with self.assertRaises(ValidationError):
            cs.generate_schedule(c)


class ReceiptTests(TestCase):
    def test_fifo_allocation_and_cancel(self):
        c = make_contract(rent="12000", taxable=False, start=date(2025, 1, 1))
        first = c.installments.first()
        r = Receipt(contract=c, tenant=c.tenant, amount=Decimal("1500"), method="cash")
        acc.post_receipt(r, auto=True)
        a = list(c.installments.all())
        self.assertEqual(a[0].status, "paid")
        self.assertEqual(a[1].paid_amount, Decimal("500.00"))
        self.assertEqual(a[1].status, "partial")
        acc.cancel_receipt(r)
        a = list(c.installments.all())
        self.assertTrue(all(i.paid_amount == 0 and i.status == "pending" for i in a))

    def test_over_allocation_rejected(self):
        c = make_contract(rent="12000", taxable=False)
        inst = c.installments.first()
        with self.assertRaises(ValidationError):
            acc.post_receipt(Receipt(contract=c, tenant=c.tenant, amount=Decimal("5000"), method="cash"), allocations={inst.pk: Decimal("2000")})

    def test_transfer_requires_bank(self):
        c = make_contract()
        r = Receipt(contract=c, tenant=c.tenant, amount=10, method="bank_transfer")
        with self.assertRaises(ValidationError):
            r.full_clean()


class RescheduleTests(TestCase):
    def setUp(self):
        self.c = make_contract(rent="12000", taxable=True, start=timezone.localdate().replace(day=1) - timedelta(days=95))

    def total(self):
        return sum(i.balance for i in self.c.installments.all())

    def test_merge_keeps_total_balance(self):
        before = self.total()
        overdue = [i for i in self.c.installments.all() if i.is_overdue]
        self.assertTrue(len(overdue) >= 2)
        ids = [i.pk for i in overdue[:2]]
        moved = sum(i.balance for i in overdue[:2])
        target, m = cs.reschedule_arrears(self.c, ids, "merge")
        self.assertEqual(m, moved)
        self.assertEqual(self.total(), before)  # nothing lost, nothing created
        target.refresh_from_db()
        self.assertEqual(target.carried_base + target.carried_vat, moved)
        for i in Installment.objects.filter(pk__in=ids):
            self.assertEqual(i.balance, 0)
            self.assertEqual(i.status, "rescheduled")
        self.assertEqual(self.c.reschedules.count(), 2)

    def test_new_installment_next_month_and_vat_proportional(self):
        inst = [i for i in self.c.installments.all() if i.is_overdue][0]
        acc.post_receipt(Receipt(contract=self.c, tenant=self.c.tenant, amount=Decimal("300"), method="cash"), allocations={inst.pk: Decimal("300")})
        inst.refresh_from_db()
        bal = inst.balance
        new_date = timezone.localdate() + timedelta(days=30)
        target, moved = cs.reschedule_arrears(self.c, [inst.pk], "new", new_date)
        self.assertEqual(moved, bal)
        self.assertEqual(target.total, bal)
        self.assertEqual(target.vat_total, (bal * Decimal("0.05") / Decimal("1.05")).quantize(Decimal("0.01")), "VAT split must be proportional")
        self.assertEqual(target.base_amount, 0)

    def test_cannot_reschedule_twice_or_paid(self):
        inst = [i for i in self.c.installments.all() if i.is_overdue][0]
        cs.reschedule_arrears(self.c, [inst.pk], "new", timezone.localdate() + timedelta(days=20))
        with self.assertRaises(ValidationError):
            cs.reschedule_arrears(self.c, [inst.pk], "new", timezone.localdate() + timedelta(days=20))

    def test_pay_rescheduled_amount_via_target(self):
        inst = [i for i in self.c.installments.all() if i.is_overdue][0]
        target, moved = cs.reschedule_arrears(self.c, [inst.pk], "new", timezone.localdate() + timedelta(days=20))
        acc.post_receipt(Receipt(contract=self.c, tenant=self.c.tenant, amount=moved, method="cash"), allocations={target.pk: moved})
        target.refresh_from_db()
        self.assertEqual(target.status, "paid")


class CommissionAndPaymentTests(TestCase):
    def test_commission_sync_and_payment(self):
        b = Broker.objects.create(name="سمسار")
        c = make_contract(broker=b, comm="2.5", rent="100000", taxable=False)
        com = c.commission
        self.assertEqual(com.amount, Decimal("2500.00"))
        c.commission_value = Decimal("5")
        c.save()
        com.refresh_from_db()
        self.assertEqual(com.amount, Decimal("5000.00"))
        v = PaymentVoucher(payee_type="broker", commission=com, amount=com.amount, method="cash")
        v.full_clean()
        acc.post_payment(v)
        com.refresh_from_db()
        self.assertEqual(com.status, "paid")
        c.commission_value = Decimal("1")
        c.save()  # paid commission must not change
        com.refresh_from_db()
        self.assertEqual(com.amount, Decimal("5000.00"))
        acc.cancel_payment(v)
        com.refresh_from_db()
        self.assertEqual(com.status, "unpaid")

    def test_invoice_vat_and_paid(self):
        c = make_contract()
        cat = MaintenanceCategory.objects.create(name="تكييف")
        inv = MaintenanceInvoice.objects.create(category=cat, property=c.unit.property, amount=Decimal("200"), is_taxable=True)
        self.assertEqual(inv.vat_amount, Decimal("10.00"))
        v = PaymentVoucher(payee_type="vendor", maintenance_invoice=inv, amount=inv.total, method="cash")
        acc.post_payment(v)
        inv.refresh_from_db()
        self.assertEqual(inv.payment_status, "paid")


class ScheduleMaintTests(TestCase):
    def test_mark_done_advances(self):
        c = make_contract()
        cat = MaintenanceCategory.objects.create(name="تنظيف")
        s = PeriodicSchedule.objects.create(title="t", property=c.unit.property, category=cat, frequency="monthly",
                                            next_due_date=timezone.localdate() - timedelta(days=70))
        req = s.mark_done()
        s.refresh_from_db()
        self.assertGreater(s.next_due_date, timezone.localdate())
        self.assertEqual(req.status, "completed")


class AccessAndSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        call_command("seed", "--demo", verbosity=0)

    def test_pages_render_for_admin(self):
        self.client.login(username="admin", password="admin@12345")
        urls = ["/", "/search/?q=أحمد", "/settings/", "/owners/", "/owners/new/", "/buildings/", "/buildings/new/", "/units/", "/units/new/",
                "/tenants/", "/tenants/new/", "/brokers/", "/brokers/new/", "/contracts/", "/contracts/new/", "/installments/",
                "/installments/?state=overdue", "/delivery/", "/delivery/new/", "/receipts/", "/receipts/new/", "/payments/", "/payments/new/",
                "/commissions/", "/banks/", "/banks/new/", "/reports/", "/reports/overdue/", "/reports/collections/", "/reports/vat/",
                "/reports/owner-statement/", "/maintenance/requests/", "/maintenance/requests/new/", "/maintenance/invoices/",
                "/maintenance/invoices/new/", "/maintenance/schedules/", "/maintenance/schedules/new/", "/maintenance/vendors/",
                "/maintenance/categories/", "/maintenance/categories/new/"]
        for model_url in ["owners", "buildings", "units", "tenants", "brokers", "contracts", "delivery", "receipts", "payments", "commissions",
                          "banks", "maintenance/requests", "maintenance/invoices", "maintenance/schedules", "maintenance/vendors", "maintenance/categories"]:
            urls += [f"/{model_url}/?q=1", f"/{model_url}/?export=csv"]
        bad = []
        for u in urls:
            r = self.client.get(u)
            if r.status_code != 200:
                bad.append((u, r.status_code))
        self.assertEqual(bad, [])

    def test_detail_and_print_pages(self):
        self.client.login(username="admin", password="admin@12345")
        c = Contract.objects.first()
        o = Owner.objects.first()
        r = Receipt.objects.first()
        urls = [f"/contracts/{c.pk}/", f"/contracts/{c.pk}/print/", f"/contracts/{c.pk}/reschedule/", f"/contracts/{c.pk}/edit/",
                f"/owners/{o.pk}/", f"/buildings/{Property.objects.first().pk}/", f"/units/{Unit.objects.first().pk}/",
                f"/tenants/{Tenant.objects.first().pk}/", f"/brokers/{Broker.objects.first().pk}/", f"/receipts/{r.pk}/",
                f"/receipts/{r.pk}/print/", f"/banks/{BankAccount.objects.first().pk}/", f"/delivery/1/",
                f"/maintenance/requests/1/", f"/maintenance/invoices/1/", f"/maintenance/invoices/1/print/", f"/maintenance/schedules/1/",
                f"/commissions/{Commission.objects.first().pk}/", f"/reports/owner-statement/?owner={o.pk}&date_from=2020-01-01",
                f"/payments/new/?commission={Commission.objects.first().pk}", f"/receipts/new/?contract={c.pk}",
                f"/api/contract/{c.pk}/open/", f"/api/unit/{Unit.objects.first().pk}/", "/api/units/?property=1",
                f"/contracts/{c.pk}/renew/", f"/installments/{c.installments.first().pk}/edit/"]
        bad = []
        for u in urls:
            resp = self.client.get(u, follow=True)
            if resp.status_code != 200:
                bad.append((u, resp.status_code))
        self.assertEqual(bad, [])

    def test_role_restrictions(self):
        self.client.login(username="maintenance", password="maintenance@12345")
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/maintenance/requests/").status_code, 200)
        for u in ("/receipts/", "/contracts/", "/tenants/", "/reports/", "/payments/new/"):
            self.assertEqual(self.client.get(u).status_code, 403, u)
        self.client.logout()
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_receipt_post_flow(self):
        self.client.login(username="admin", password="admin@12345")
        c = Contract.objects.filter(status="active", is_taxable=False).first()
        inst = [i for i in c.installments.all() if i.balance > 0][0]
        resp = self.client.post("/receipts/new/", {"date": "2026-11-28", "purpose": "rent", "contract": c.pk, "tenant": c.tenant_id,
                                                   "amount": str(inst.balance), "method": "cash", f"alloc_{inst.pk}": str(inst.balance)})
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["form"].errors)
        inst.refresh_from_db()
        self.assertEqual(inst.status, "paid")

    def test_reschedule_post_flow(self):
        self.client.login(username="admin", password="admin@12345")
        c = Contract.objects.get(number__endswith="0001")
        ids = [i.pk for i in c.installments.all() if i.is_overdue]
        self.assertTrue(ids)
        resp = self.client.post(f"/contracts/{c.pk}/reschedule/", {"installments": ids, "mode": "merge", "reason": "اتفاق"})
        self.assertEqual(resp.status_code, 302)
        self.assertGreater(c.reschedules.count(), 0)

"""Business logic for contracts: schedule generation, rescheduling of arrears, status upkeep."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.utils import add_months, q2

from .models import Contract, Installment, RescheduleLog


@transaction.atomic
def generate_schedule(contract: Contract) -> int:
    """(Re)build the installment schedule. Refused when any payment/reschedule already touched it."""
    existing = contract.installments.all()
    if existing.filter(paid_amount__gt=0).exists() or existing.filter(written_forward__gt=0).exists():
        raise ValidationError("لا يمكن إعادة توليد الجدول بعد تسجيل دفعات أو إعادة جدولة. عدّل الدفعات يدوياً.")
    existing.delete()

    n = contract.installments_count
    total = contract.total_rent
    base_each = q2(total / n)
    rate = contract.effective_vat_rate
    rows = []
    allocated = Decimal("0")
    for i in range(n):
        base = base_each if i < n - 1 else q2(total - allocated)  # last one absorbs the rounding difference
        allocated += base
        rows.append(Installment(
            contract=contract, seq=i + 1,
            due_date=add_months(contract.start_date, i * contract.payment_interval),
            base_amount=base, vat_amount=q2(base * rate / 100),
            label=f"دفعة {i + 1} من {n}",
        ))
    Installment.objects.bulk_create(rows)
    return n


def carried_split(inst: Installment):
    """Split an installment's outstanding balance into (base, vat) proportionally."""
    bal = inst.balance
    if inst.total <= 0 or bal <= 0:
        return Decimal("0"), Decimal("0")
    vat = q2(bal * inst.vat_total / inst.total)
    return q2(bal - vat), vat


def default_reschedule_date(installments, today=None):
    """Next month relative to today, keeping the day-of-month of the earliest overdue installment."""
    today = today or timezone.localdate()
    day_ref = min(i.due_date for i in installments)
    nxt = add_months(today.replace(day=1), 1)
    try:
        return nxt.replace(day=min(day_ref.day, 28 if nxt.month == 2 else 30 if nxt.month in (4, 6, 9, 11) else 31))
    except ValueError:  # pragma: no cover
        return nxt


@transaction.atomic
def reschedule_arrears(contract: Contract, installment_ids, mode: str, new_date=None, reason="", user=None):
    """
    Move unpaid balances of the selected installments forward.
      mode='merge' → add them to the next upcoming installment of the contract
      mode='new'   → create a new installment due on `new_date`
    The originals keep their history (balance becomes 0, status = rescheduled); every move is logged.
    """
    sel = list(Installment.objects.select_for_update().filter(contract=contract, pk__in=installment_ids))
    sel = [i for i in sel if i.balance > 0 and i.status in (Installment.PENDING, Installment.PARTIAL)]
    if not sel:
        raise ValidationError("لا توجد دفعات صالحة لإعادة الجدولة (قد تكون مسددة أو سبق ترحيلها).")

    sel_ids = {i.pk for i in sel}
    last_due = max(i.due_date for i in sel)

    if mode == "merge":
        target = (contract.installments.exclude(pk__in=sel_ids)
                  .filter(status__in=[Installment.PENDING, Installment.PARTIAL], due_date__gt=last_due)
                  .order_by("due_date", "seq").first())
        if target is None:
            raise ValidationError("لا توجد دفعة قادمة لضم المتأخرات إليها. اختر «دفعة جديدة» وحدد التاريخ.")
    elif mode == "new":
        if not new_date:
            raise ValidationError("حدد تاريخ استحقاق الدفعة الجديدة.")
        if new_date <= timezone.localdate() - timezone.timedelta(days=0) and new_date < timezone.localdate():
            raise ValidationError("تاريخ الاستحقاق الجديد يجب ألا يكون في الماضي.")
        seq = (contract.installments.order_by("-seq").values_list("seq", flat=True).first() or 0) + 1
        target = Installment.objects.create(contract=contract, seq=seq, due_date=new_date, label="متأخرات معاد جدولتها")
    else:
        raise ValidationError("طريقة غير معروفة.")

    moved = Decimal("0")
    for inst in sel:
        base, vat = carried_split(inst)
        amount = q2(base + vat)
        target.carried_base = q2(target.carried_base + base)
        target.carried_vat = q2(target.carried_vat + vat)
        inst.written_forward = q2(inst.written_forward + amount)
        inst.rescheduled_to = target
        inst.refresh_status(save=False)
        inst.save()
        RescheduleLog.objects.create(contract=contract, from_installment=inst, to_installment=target,
                                     amount=amount, reason=reason, created_by=user)
        moved += amount
    target.save()
    target.refresh_status()
    return target, moved


def refresh_contract_statuses():
    """Expire active contracts whose end date passed. Cheap; called from dashboard / management command."""
    today = timezone.localdate()
    qs = Contract.objects.filter(status=Contract.ACTIVE, end_date__lt=today)
    count = qs.update(status=Contract.EXPIRED)
    return count


def terminate_contract(contract: Contract, when, reason=""):
    contract.status = Contract.TERMINATED
    contract.terminated_at = when
    contract.termination_reason = reason
    contract.save(update_fields=["status", "terminated_at", "termination_reason", "updated_at"])

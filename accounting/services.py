from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from contracts.models import Commission, Installment
from core.utils import q2

from .models import PaymentVoucher, Receipt, ReceiptAllocation


def open_installments(contract):
    return contract.installments.filter(status__in=[Installment.PENDING, Installment.PARTIAL]).order_by("due_date", "seq")


@transaction.atomic
def post_receipt(receipt: Receipt, allocations: dict | None = None, auto=False):
    """
    Save the receipt and apply it to installments.
      allocations = {installment_id: amount}  (manual)   or   auto=True → oldest due first.
    Anything not allocated stays on the receipt as an advance (shown on the receipt).
    """
    receipt.save()
    if receipt.purpose != "rent" or not receipt.contract_id:
        return receipt

    plan = []
    if allocations:
        insts = {i.pk: i for i in Installment.objects.select_for_update().filter(contract=receipt.contract, pk__in=allocations)}
        for pk, amt in allocations.items():
            amt = q2(amt)
            if amt <= 0:
                continue
            inst = insts.get(pk)
            if inst is None:
                raise ValidationError("دفعة غير تابعة لهذا العقد.")
            if amt > inst.balance:
                raise ValidationError(f"المبلغ المخصص للدفعة {inst.seq} يتجاوز المتبقي ({inst.balance}).")
            plan.append((inst, amt))
    elif auto:
        left = receipt.amount
        for inst in open_installments(receipt.contract).select_for_update():
            if left <= 0:
                break
            amt = min(left, inst.balance)
            if amt > 0:
                plan.append((inst, amt))
                left -= amt

    if sum((a for _, a in plan), Decimal("0")) > receipt.amount:
        raise ValidationError("مجموع المبالغ الموزعة أكبر من مبلغ السند.")

    for inst, amt in plan:
        ReceiptAllocation.objects.create(receipt=receipt, installment=inst, amount=amt)
        inst.paid_amount = q2(inst.paid_amount + amt)
        inst.refresh_status()
    return receipt


@transaction.atomic
def cancel_receipt(receipt: Receipt, reason=""):
    if receipt.status == Receipt.CANCELLED:
        return
    for al in receipt.allocations.select_related("installment"):
        inst = al.installment
        inst.paid_amount = q2(inst.paid_amount - al.amount)
        inst.refresh_status()
    receipt.status = Receipt.CANCELLED
    receipt.cancelled_at = timezone.now()
    receipt.cancel_reason = reason
    receipt.save(update_fields=["status", "cancelled_at", "cancel_reason", "updated_at"])


@transaction.atomic
def post_payment(voucher: PaymentVoucher):
    voucher.save()
    if voucher.commission_id:
        Commission.objects.filter(pk=voucher.commission_id).update(status="paid", paid_date=voucher.date)
    if voucher.maintenance_invoice_id:
        from maintenance.models import MaintenanceInvoice
        MaintenanceInvoice.objects.filter(pk=voucher.maintenance_invoice_id).update(payment_status="paid", paid_date=voucher.date)
    return voucher


@transaction.atomic
def cancel_payment(voucher: PaymentVoucher):
    if voucher.status == PaymentVoucher.CANCELLED:
        return
    voucher.status = PaymentVoucher.CANCELLED
    voucher.save(update_fields=["status", "updated_at"])
    if voucher.commission_id:
        Commission.objects.filter(pk=voucher.commission_id).update(status="unpaid", paid_date=None)
    if voucher.maintenance_invoice_id:
        from maintenance.models import MaintenanceInvoice
        MaintenanceInvoice.objects.filter(pk=voucher.maintenance_invoice_id).update(payment_status="unpaid", paid_date=None)

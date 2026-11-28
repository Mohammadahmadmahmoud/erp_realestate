import csv
from collections import OrderedDict, defaultdict
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, TemplateView

from contracts.models import Commission, Contract, Installment
from core.crud import ModuleAccessMixin
from core.utils import q2
from maintenance.models import MaintenanceInvoice
from properties.models import Owner
from . import forms, services
from .models import BankAccount, PaymentVoucher, Receipt, ReceiptAllocation


# ───────────────────────── Receipts ─────────────────────────
class ReceiptCreate(ModuleAccessMixin, View):
    module = "accounting"
    template_name = "accounting/receipt_form.html"

    def get_initial(self):
        g = self.request.GET
        initial = {k: g[k] for k in ("contract", "tenant", "purpose", "method") if g.get(k)}
        inst = Installment.objects.filter(pk=g["installment"]).first() if g.get("installment", "").isdigit() else None
        if inst:
            initial["amount"] = inst.balance
        return initial, (inst.pk if inst else None)

    def get(self, request):
        initial, inst_id = self.get_initial()
        return render(request, self.template_name, {"form": forms.ReceiptForm(initial=initial), "pre_installment": inst_id,
                                                    "title": "سند قبض جديد"})

    def post(self, request):
        form = forms.ReceiptForm(request.POST)
        alloc = {}
        for key, val in request.POST.items():
            if key.startswith("alloc_") and val.strip():
                try:
                    amt = Decimal(val)
                except Exception:
                    continue
                if amt > 0:
                    alloc[int(key[6:])] = amt
        if form.is_valid():
            receipt = form.save(commit=False)
            receipt.created_by = request.user
            try:
                services.post_receipt(receipt, allocations=alloc or None, auto=not alloc)
            except ValidationError as e:
                form.add_error(None, e)
            else:
                left = receipt.unallocated() if receipt.purpose == "rent" else 0
                messages.success(request, f"تم إصدار سند القبض {receipt.number}" +
                                 (f" — مبلغ غير موزع (دفعة مقدمة): {left:,.2f}" if left else ""))
                return redirect(receipt)
        return render(request, self.template_name, {"form": form, "alloc": alloc, "title": "سند قبض جديد"})


class ReceiptDetail(ModuleAccessMixin, DetailView):
    module = "accounting"
    model = Receipt
    template_name = "accounting/receipt_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["allocations"] = self.object.allocations.select_related("installment")
        return ctx


class ReceiptPrint(ReceiptDetail):
    template_name = "accounting/receipt_print.html"


class ReceiptCancel(ModuleAccessMixin, View):
    module = "accounting"

    def post(self, request, pk):
        r = get_object_or_404(Receipt, pk=pk)
        services.cancel_receipt(r, request.POST.get("reason", ""))
        messages.success(request, f"تم إلغاء السند {r.number} وعكس أثره على الدفعات")
        return redirect(r)


def contract_open_installments(request, pk):
    if not request.user.is_authenticated:
        raise Http404
    c = get_object_or_404(Contract.objects.select_related("tenant", "unit__property"), pk=pk)
    rows = [{"id": i.pk, "seq": i.seq, "label": i.label or f"دفعة {i.seq}", "due": i.due_date.isoformat(),
             "total": str(i.total), "balance": str(i.balance), "overdue": i.is_overdue}
            for i in services.open_installments(c)]
    return JsonResponse({"tenant": c.tenant_id, "tenant_name": c.tenant.name, "unit": str(c.unit), "taxable": c.is_taxable,
                         "installments": rows})


# ───────────────────────── Payments ─────────────────────────
class PaymentCreate(ModuleAccessMixin, CreateView):
    module = "accounting"
    model = PaymentVoucher
    form_class = forms.PaymentForm
    template_name = "accounting/payment_form.html"

    def get_initial(self):
        g, init = self.request.GET, {}
        if g.get("commission", "").isdigit():
            c = Commission.objects.filter(pk=g["commission"], status="unpaid").first()
            if c:
                init.update(payee_type="broker", commission=c.pk, amount=c.amount,
                            description=f"عمولة السمسار {c.broker} عن العقد {c.contract.number}")
        if g.get("invoice", "").isdigit():
            i = MaintenanceInvoice.objects.filter(pk=g["invoice"], payment_status="unpaid").first()
            if i:
                init.update(payee_type="vendor", maintenance_invoice=i.pk, amount=i.total,
                            description=f"سداد فاتورة {i.category} رقم {i.number}")
        if g.get("owner", "").isdigit():
            init.update(payee_type="owner", owner=g["owner"], description="تحويل صافي إيجارات المالك")
        return init

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        ctx["title"] = "سند صرف جديد"
        return ctx

    def form_valid(self, form):
        v = form.save(commit=False)
        v.created_by = self.request.user
        services.post_payment(v)
        self.object = v
        messages.success(self.request, f"تم إصدار سند الصرف {v.number}")
        return redirect(v)


class PaymentDetail(ModuleAccessMixin, DetailView):
    module = "accounting"
    model = PaymentVoucher
    template_name = "accounting/payment_detail.html"


class PaymentPrint(PaymentDetail):
    template_name = "accounting/payment_print.html"


class PaymentCancel(ModuleAccessMixin, View):
    module = "accounting"

    def post(self, request, pk):
        v = get_object_or_404(PaymentVoucher, pk=pk)
        services.cancel_payment(v)
        messages.success(request, f"تم إلغاء سند الصرف {v.number}")
        return redirect(v)


class BankDetail(ModuleAccessMixin, DetailView):
    module = "accounting"
    model = BankAccount
    template_name = "accounting/bank_detail.html"

    def get_context_data(self, **kw):
        ctx = super().get_context_data(**kw)
        b = self.object
        moves = [(r.date, "in", r.number, str(r.tenant), r.amount, r) for r in b.receipts.filter(status="valid")] + \
                [(p.date, "out", p.number, p.payee_display, p.amount, p) for p in b.payments.filter(status="valid")]
        ctx["moves"] = sorted(moves, key=lambda m: m[0], reverse=True)[:60]
        return ctx


class CommissionDetail(ModuleAccessMixin, DetailView):
    module = "accounting"
    model = Commission
    template_name = "accounting/commission_detail.html"


# ───────────────────────── Reports ─────────────────────────
def _vat_of(alloc: ReceiptAllocation) -> Decimal:
    inst = alloc.installment
    return q2(alloc.amount * inst.vat_total / inst.total) if inst.total else Decimal("0")


def _csv(filename, header, rows):
    resp = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    w = csv.writer(resp)
    w.writerow(header)
    w.writerows(rows)
    return resp


class ReportsIndex(ModuleAccessMixin, TemplateView):
    module = "reports"
    template_name = "accounting/reports_index.html"


class OverdueReport(ModuleAccessMixin, View):
    module = "reports"
    template_name = "accounting/report_overdue.html"

    def get(self, request):
        form = forms.ReportForm(request.GET or None, fields=["owner", "property", "tenant"])
        qs = Installment.objects.filter(status__in=["pending", "partial"], due_date__lt=timezone.localdate()) \
            .exclude(contract__status="draft").select_related("contract__tenant", "contract__unit__property__owner")
        if form.is_valid():
            cd = form.cleaned_data
            if cd["owner"]:
                qs = qs.filter(contract__unit__property__owner=cd["owner"])
            if cd["property"]:
                qs = qs.filter(contract__unit__property=cd["property"])
            if cd["tenant"]:
                qs = qs.filter(contract__tenant=cd["tenant"])
        today = timezone.localdate()
        buckets = ["0-30", "31-60", "61-90", "+90"]
        by_contract = OrderedDict()
        for i in qs.order_by("contract__tenant__name", "due_date"):
            if i.balance <= 0:
                continue
            d = (today - i.due_date).days
            b = buckets[0] if d <= 30 else buckets[1] if d <= 60 else buckets[2] if d <= 90 else buckets[3]
            row = by_contract.setdefault(i.contract_id, {"contract": i.contract, "b": dict.fromkeys(buckets, Decimal("0")), "total": Decimal("0"), "oldest": i.due_date})
            row["b"][b] += i.balance
            row["total"] += i.balance
        rows = sorted(by_contract.values(), key=lambda r: r["total"], reverse=True)
        totals = {b: sum((r["b"][b] for r in rows), Decimal("0")) for b in buckets}
        grand = sum((r["total"] for r in rows), Decimal("0"))
        if request.GET.get("export") == "csv":
            return _csv("overdue", ["العقد", "المستأجر", "الوحدة"] + buckets + ["الإجمالي"],
                        [[r["contract"].number, r["contract"].tenant, r["contract"].unit] + [r["b"][b] for b in buckets] + [r["total"]] for r in rows])
        return render(request, self.template_name, {"form": form, "rows": rows, "buckets": buckets, "totals": totals, "grand": grand})


class CollectionsReport(ModuleAccessMixin, View):
    module = "reports"
    template_name = "accounting/report_collections.html"

    def get(self, request):
        form = forms.ReportForm(request.GET or None, fields=["date_from", "date_to", "property", "tenant", "method", "bank_account"])
        today = timezone.localdate()
        qs = Receipt.objects.filter(status="valid").select_related("tenant", "contract__unit__property", "bank_account")
        d_from, d_to = today.replace(day=1), today
        if form.is_valid():
            cd = form.cleaned_data
            d_from, d_to = cd.get("date_from") or d_from, cd.get("date_to") or d_to
            for f, lookup in (("property", "contract__unit__property"), ("tenant", "tenant"), ("method", "method"), ("bank_account", "bank_account")):
                if cd.get(f):
                    qs = qs.filter(**{lookup: cd[f]})
        qs = qs.filter(date__gte=d_from, date__lte=d_to).prefetch_related("allocations__installment").order_by("date", "id")
        rows, by_method = [], defaultdict(Decimal)
        tot = {"amount": Decimal("0"), "vat": Decimal("0")}
        for r in qs:
            vat = sum((_vat_of(a) for a in r.allocations.all()), Decimal("0"))
            rows.append({"r": r, "vat": vat, "net": r.amount - vat})
            by_method[r.get_method_display()] += r.amount
            tot["amount"] += r.amount
            tot["vat"] += vat
        tot["net"] = tot["amount"] - tot["vat"]
        if request.GET.get("export") == "csv":
            return _csv("collections", ["السند", "التاريخ", "المستأجر", "العقد", "الطريقة", "الإجمالي", "الضريبة", "الصافي"],
                        [[x["r"].number, x["r"].date, x["r"].tenant, x["r"].contract or "", x["r"].get_method_display(), x["r"].amount, x["vat"], x["net"]] for x in rows])
        return render(request, self.template_name, {"form": form, "rows": rows, "tot": tot, "by_method": dict(by_method),
                                                    "d_from": d_from, "d_to": d_to})


class OwnerStatement(ModuleAccessMixin, View):
    module = "reports"
    template_name = "accounting/report_owner.html"

    def get(self, request):
        form = forms.ReportForm(request.GET or None, fields=["owner", "date_from", "date_to"])
        ctx = {"form": form}
        today = timezone.localdate()
        if form.is_valid() and form.cleaned_data.get("owner"):
            cd = form.cleaned_data
            owner = cd["owner"]
            d_from, d_to = cd.get("date_from") or today.replace(day=1), cd.get("date_to") or today
            allocs = ReceiptAllocation.objects.filter(
                receipt__status="valid", receipt__date__gte=d_from, receipt__date__lte=d_to,
                installment__contract__unit__property__owner=owner,
            ).select_related("receipt__tenant", "installment__contract__unit__property").order_by("receipt__date")
            lines, gross, vat = [], Decimal("0"), Decimal("0")
            for a in allocs:
                v = _vat_of(a)
                lines.append({"a": a, "vat": v, "net": a.amount - v})
                gross += a.amount
                vat += v
            net_rent = gross - vat
            fee = q2(net_rent * owner.management_fee_percent / 100)
            maint = MaintenanceInvoice.objects.filter(charged_to="owner", property__owner=owner,
                                                     invoice_date__gte=d_from, invoice_date__lte=d_to).select_related("category", "property")
            maint_total = sum((m.total for m in maint), Decimal("0"))
            paid = PaymentVoucher.objects.filter(owner=owner, status="valid", date__gte=d_from, date__lte=d_to)
            paid_total = paid.aggregate(s=Sum("amount"))["s"] or Decimal("0")
            due = net_rent - fee - maint_total
            ctx.update(owner=owner, d_from=d_from, d_to=d_to, lines=lines, gross=gross, vat=vat, net_rent=net_rent, fee=fee,
                       maint=maint, maint_total=maint_total, paid=paid, paid_total=paid_total, due=due, balance=due - paid_total)
            if request.GET.get("export") == "csv":
                return _csv("owner-statement", ["التاريخ", "السند", "المستأجر", "الوحدة", "المبلغ", "الضريبة", "الصافي"],
                            [[l["a"].receipt.date, l["a"].receipt.number, l["a"].receipt.tenant, l["a"].installment.contract.unit, l["a"].amount, l["vat"], l["net"]] for l in lines])
        return render(request, self.template_name, ctx)


class VatReport(ModuleAccessMixin, View):
    module = "reports"
    template_name = "accounting/report_vat.html"

    def get(self, request):
        form = forms.ReportForm(request.GET or None, fields=["date_from", "date_to"])
        today = timezone.localdate()
        d_from, d_to = today.replace(month=1, day=1), today
        if form.is_valid():
            d_from, d_to = form.cleaned_data.get("date_from") or d_from, form.cleaned_data.get("date_to") or d_to
        months = OrderedDict()
        def bucket(d):
            return months.setdefault(d.strftime("%Y-%m"), {"output_base": Decimal("0"), "output_vat": Decimal("0"), "input_vat": Decimal("0")})
        allocs = ReceiptAllocation.objects.filter(receipt__status="valid", receipt__date__gte=d_from, receipt__date__lte=d_to,
                                                  installment__vat_amount__gt=0).select_related("installment", "receipt").order_by("receipt__date")
        for a in allocs:
            v = _vat_of(a)
            b = bucket(a.receipt.date)
            b["output_vat"] += v
            b["output_base"] += a.amount - v
        for inv in MaintenanceInvoice.objects.filter(is_taxable=True, invoice_date__gte=d_from, invoice_date__lte=d_to).order_by("invoice_date"):
            bucket(inv.invoice_date)["input_vat"] += inv.vat_amount
        rows = [dict(month=k, **v, net=v["output_vat"] - v["input_vat"]) for k, v in sorted(months.items())]
        tot = {k: sum((r[k] for r in rows), Decimal("0")) for k in ("output_base", "output_vat", "input_vat", "net")}
        if request.GET.get("export") == "csv":
            return _csv("vat", ["الشهر", "الإيرادات الخاضعة", "ضريبة المخرجات", "ضريبة المدخلات", "الصافي المستحق"],
                        [[r["month"], r["output_base"], r["output_vat"], r["input_vat"], r["net"]] for r in rows])
        return render(request, self.template_name, {"form": form, "rows": rows, "tot": tot, "d_from": d_from, "d_to": d_to})

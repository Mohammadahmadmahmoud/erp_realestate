"""Declarative table columns used by the generic list / detail templates."""
from decimal import Decimal

from django.db.models.manager import BaseManager
from django.urls import reverse
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

# One shared status vocabulary → soft badge colour
STATUS_STYLES = {
    "active": "success", "valid": "success", "paid": "success", "completed": "success", "done": "success",
    "draft": "secondary", "expired": "secondary", "low": "secondary", "closed": "secondary",
    "pending": "warning", "unpaid": "warning", "vacant": "warning", "high": "warning", "upcoming": "warning",
    "new": "primary", "medium": "primary",
    "partial": "info", "assigned": "info", "in_progress": "info",
    "overdue": "danger", "cancelled": "danger", "terminated": "danger", "urgent": "danger",
    "rescheduled": "purple", "rented": "success", "due": "danger",
}


def resolve(obj, path):
    """Resolve 'a.b.c' on obj; callables are called; None-safe."""
    for part in path.split("."):
        if obj is None:
            return None
        obj = getattr(obj, part, None)
        if callable(obj) and not isinstance(obj, BaseManager):
            obj = obj()
    return obj


def fmt_money(value):
    if value is None or value == "":
        return "—"
    return f"{Decimal(value):,.2f}"


class Col:
    def __init__(self, label, accessor, kind="text", link=False, sub=None, label_accessor=None,
                 css="", sortable=None, export=True):
        self.label, self.accessor, self.kind = label, accessor, kind
        self.link, self.sub, self.label_accessor = link, sub, label_accessor
        self.css, self.export = css, export

    # ---- plain value (CSV export / search) ----
    def text(self, obj):
        value = resolve(self.accessor and obj, self.accessor) if self.accessor else obj
        if self.kind == "money":
            return fmt_money(value)
        if self.kind == "badge" and self.label_accessor:
            return str(resolve(obj, self.label_accessor) or "")
        if self.kind == "bool":
            return "نعم" if value else "لا"
        if self.kind == "date" and value:
            return value.strftime("%Y-%m-%d")
        return "" if value is None else str(value)

    # ---- html ----
    def html(self, obj):
        value = resolve(obj, self.accessor) if self.accessor else obj
        if self.kind == "money":
            body = format_html('<span class="num">{}</span>', fmt_money(value))
        elif self.kind == "date":
            body = value.strftime("%Y-%m-%d") if value else "—"
            body = format_html('<span class="num">{}</span>', body)
        elif self.kind == "bool":
            body = mark_safe('<i class="bi bi-check-circle-fill text-success"></i>' if value
                             else '<i class="bi bi-dash-circle text-muted"></i>')
        elif self.kind == "badge":
            style = STATUS_STYLES.get(str(value), "secondary")
            label = resolve(obj, self.label_accessor) if self.label_accessor else None
            if label is None:
                disp = getattr(obj, f"get_{self.accessor.split('.')[-1]}_display", None)
                label = disp() if callable(disp) else value
            body = format_html('<span class="st st-{}">{}</span>', style, label if label not in (None, "") else "—")
        elif self.kind == "html":
            body = mark_safe(value or "")
        else:
            body = conditional_escape(value) if value not in (None, "") else mark_safe('<span class="text-muted">—</span>')
        if self.link and hasattr(obj, "get_absolute_url"):
            body = format_html('<a class="row-link" href="{}">{}</a>', obj.get_absolute_url(), body)
        if self.sub:
            sub = resolve(obj, self.sub)
            if sub not in (None, ""):
                body = format_html('{}<div class="sub">{}</div>', body, sub)
        return body

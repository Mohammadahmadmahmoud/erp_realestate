from decimal import Decimal, InvalidOperation

from django import template
from django.utils.html import format_html

from core.columns import STATUS_STYLES, fmt_money
from core.utils import amount_in_words

register = template.Library()


@register.filter
def money(value):
    try:
        return fmt_money(value)
    except (InvalidOperation, TypeError, ValueError):
        return "—"


@register.simple_tag
def cell(obj, col):
    return col.html(obj)


@register.simple_tag(takes_context=True)
def qs_replace(context, **kwargs):
    """Rebuild the current query string with some params replaced (pagination keeps filters)."""
    params = context["request"].GET.copy()
    for k, v in kwargs.items():
        params[k] = v
    return params.urlencode()


@register.filter
def status_badge(value, label=None):
    style = STATUS_STYLES.get(str(value), "secondary")
    return format_html('<span class="st st-{}">{}</span>', style, label or value)


@register.filter
def words(value):
    from core.models import CompanySettings
    c = CompanySettings.get()
    return amount_in_words(value, c.currency_name)


@register.filter
def get_item(d, key):
    return d.get(key)


@register.filter
def pct(value, total):
    try:
        return round(Decimal(value) * 100 / Decimal(total))
    except (InvalidOperation, ZeroDivisionError, TypeError):
        return 0


@register.filter
def get_field(form, name):
    try:
        return form[name]
    except KeyError:
        return None

import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

TWO = Decimal("0.01")


def q2(value) -> Decimal:
    """Quantize to 2 decimals (half-up) – used for every monetary calculation."""
    return Decimal(value or 0).quantize(TWO, rounding=ROUND_HALF_UP)


def add_months(d: date, months: int) -> date:
    """Add calendar months, clipping the day (31 Jan + 1 month = 28/29 Feb)."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def contract_end(start: date, months: int) -> date:
    return add_months(start, months) - timedelta(days=1)


def amount_in_words(value, currency_name="درهم", fraction_name="فلس") -> str:
    """Arabic amount in words for vouchers. Falls back to empty string if num2words is missing."""
    try:
        from num2words import num2words
    except Exception:  # pragma: no cover
        return ""
    value = q2(value)
    whole = int(value)
    cents = int((value - whole) * 100)
    text = f"{num2words(whole, lang='ar')} {currency_name}"
    if cents:
        text += f" و{num2words(cents, lang='ar')} {fraction_name}"
    return text + " فقط لا غير"

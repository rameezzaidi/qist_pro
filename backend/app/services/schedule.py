"""Installment scheduler: builds due dates and amounts."""
import calendar
from datetime import date, timedelta

FREQUENCIES = ("weekly", "fortnightly", "monthly")


def add_months(d: date, months: int) -> date:
    year, month = divmod(d.month - 1 + months, 12)
    year, month = d.year + year, month + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def due_date(first: date, index: int, frequency: str) -> date:
    if frequency == "weekly":
        return first + timedelta(weeks=index)
    if frequency == "fortnightly":
        return first + timedelta(weeks=2 * index)
    return add_months(first, index)


def total_with_markup(cash_price: int, markup_percent: float, down_payment: int) -> int:
    """Markup applies only to the financed part (price minus down payment)."""
    financed = cash_price - down_payment
    return cash_price + int(financed * markup_percent / 100 + 0.5)


def build(amount: int, count: int, first: date, frequency: str) -> list[tuple[int, date, int]]:
    """Equal installments; the last one absorbs the rounding remainder."""
    if count < 1 or amount < count:
        raise ValueError("Financed amount must be at least Rs 1 per installment.")
    base = amount // count
    return [(i + 1, due_date(first, i, frequency),
             base if i < count - 1 else amount - base * (count - 1)) for i in range(count)]

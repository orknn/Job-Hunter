"""
salary.py — posted salary ranges and the salary alarm.

Only a range the posting itself states counts here. The scorer's tc_estimate
and Adzuna's predicted salaries are guesses and never trigger the alarm.

The alarm keys on the TOP of the range, not the bottom: a range's floor is
usually the junior end of the band, and a senior hire negotiates toward the
top. "€60K–€105K" can still pay €100K; "€80K–€90K" never will.

  top ≥ €120K          → ALARM_HIGH   (act on it this week)
  €100K ≤ top < €120K  → ALARM       (worth a look)
  top < €100K          → below the bar
"""

import re

ALARM_MIN_TOP = 100_000
ALARM_HIGH_TOP = 120_000

# Euro only. A USD band for a US-based remote role says nothing about a
# Barcelona offer, so other currencies are kept but never alarm.
ALARM_CURRENCY = "EUR"

_CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP"}


def _annual(value, interval):
    """Ashby/Lever intervals → yearly amount. Unknown intervals pass through."""
    if value is None:
        return None
    interval = (interval or "").upper()
    if "MONTH" in interval:
        return value * 12
    if "HOUR" in interval or "WEEK" in interval or "DAY" in interval:
        return None  # contractor rates — not a salary band
    return value


def parse_ashby_compensation(comp):
    """Ashby posting-api `compensation` object (requested with
    includeCompensation=true) → (min, max, currency) or (None, None, None).

    Reads the salary component of summaryComponents first, then the tiers,
    then the scrapeable summary string ("€91K - €145K") as a last resort."""
    if not isinstance(comp, dict):
        return None, None, None
    components = list(comp.get("summaryComponents") or [])
    for tier in comp.get("compensationTiers") or []:
        components += tier.get("components") or []
    for c in components:
        if (c.get("compensationType") or "").lower() not in ("salary", "base salary", ""):
            continue
        lo = _annual(c.get("minValue"), c.get("interval"))
        hi = _annual(c.get("maxValue"), c.get("interval"))
        if lo or hi:
            return lo, hi, (c.get("currencyCode") or "").upper() or None
    return parse_salary_text(comp.get("scrapeableCompensationSalarySummary")
                             or comp.get("compensationTierSummary") or "")


def parse_lever_salary(salary_range):
    """Lever postings API `salaryRange` → (min, max, currency)."""
    if not isinstance(salary_range, dict):
        return None, None, None
    interval = salary_range.get("interval") or ""
    lo = _annual(salary_range.get("min"), interval)
    hi = _annual(salary_range.get("max"), interval)
    if not (lo or hi):
        return None, None, None
    return lo, hi, (salary_range.get("currency") or "").upper() or None


_AMOUNT = r"([€$£])\s?(\d[\d.,]*)\s?([kK])?"


def _to_number(digits, k):
    digits = digits.strip().rstrip(".,")
    if k:
        return float(digits.replace(",", ".")) * 1000
    # "145,000.00" / "145.000" / "145000"
    digits = re.sub(r"[.,]\d{2}$", "", digits)
    return float(re.sub(r"[.,]", "", digits))


def parse_salary_text(text):
    """'€91K – €145K', '€91,000.00/yr - €145,000.00/yr' → (min, max, currency).
    Hourly and monthly figures are ignored: they are not an annual band."""
    if not text or re.search(r"/\s?(hr|hour|h|mo|month)\b", text, re.I):
        return None, None, None
    amounts = re.findall(_AMOUNT, text)
    if not amounts:
        return None, None, None
    currency = _CURRENCY_SYMBOLS.get(amounts[0][0])
    values = [_to_number(d, k) for _, d, k in amounts[:2]]
    values = [v for v in values if v >= 10_000]  # a stray "€5k bonus" is not a band
    if not values:
        return None, None, None
    return min(values), max(values), currency


def posted_top(job):
    """The top of the range the posting states, in EUR — None if the posting
    states no euro range (estimates and predictions never count)."""
    if job.get("salary_source", "posting") != "posting":
        return None
    if str(job.get("salary_is_predicted") or "") == "1":
        return None
    if (job.get("salary_currency") or ALARM_CURRENCY) != ALARM_CURRENCY:
        return None
    top = job.get("salary_max") or job.get("salary_min")
    try:
        return float(top) if top else None
    except (TypeError, ValueError):
        return None


def alarm_level(job):
    """'HIGH', 'ALARM' or None."""
    top = posted_top(job)
    if top is None or top < ALARM_MIN_TOP:
        return None
    return "HIGH" if top >= ALARM_HIGH_TOP else "ALARM"

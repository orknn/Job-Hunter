"""
Tests for the salary alarm (19 Dec 2026): posted pay bands from Ashby, Lever
and LinkedIn cards, and the top-of-range alarm in the digest.

The Joko Head of Finance posting (€91K–€145K on Ashby) is the case that
started this: the digest showed it with a model estimate, not its real band.

No test here makes a network call.

Run: python3 -m unittest discover -s tests -t .
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import dedupe  # noqa: E402
import fetch_ats  # noqa: E402
import fetch_linkedin  # noqa: E402
import generate_email  # noqa: E402
import salary  # noqa: E402

JOKO_COMP = {
    "compensationTierSummary": "€91K – €145K • Offers Equity",
    "scrapeableCompensationSalarySummary": "€91K - €145K",
    "compensationTiers": [],
    "summaryComponents": [
        {"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "EUR",
         "minValue": 91000, "maxValue": 145000},
        {"compensationType": "EquityPercentage", "interval": "NONE",
         "currencyCode": None, "minValue": None, "maxValue": None},
    ],
}


def job(**kw):
    base = {"title": "Head of Finance", "company": "Joko", "location": "Barcelona",
            "url": "https://x", "salary_source": "posting"}
    return {**base, **kw}


class ParseTests(unittest.TestCase):

    def test_ashby_salary_component(self):
        self.assertEqual(salary.parse_ashby_compensation(JOKO_COMP), (91000, 145000, "EUR"))

    def test_ashby_falls_back_to_summary_string(self):
        comp = {"scrapeableCompensationSalarySummary": "€60K - €95K", "summaryComponents": []}
        self.assertEqual(salary.parse_ashby_compensation(comp), (60000, 95000, "EUR"))

    def test_ashby_no_compensation(self):
        self.assertEqual(salary.parse_ashby_compensation(None), (None, None, None))
        self.assertEqual(salary.parse_ashby_compensation({}), (None, None, None))

    def test_monthly_band_is_annualised(self):
        comp = {"summaryComponents": [{"compensationType": "Salary", "interval": "1 MONTH",
                                       "currencyCode": "EUR", "minValue": 8000, "maxValue": 10000}]}
        self.assertEqual(salary.parse_ashby_compensation(comp), (96000, 120000, "EUR"))

    def test_lever_salary_range(self):
        rng = {"min": 100000, "max": 130000, "currency": "eur", "interval": "per-year-salary"}
        self.assertEqual(salary.parse_lever_salary(rng), (100000, 130000, "EUR"))

    def test_linkedin_salary_chip(self):
        self.assertEqual(salary.parse_salary_text("€91,000.00/yr - €145,000.00/yr"),
                         (91000, 145000, "EUR"))
        self.assertEqual(salary.parse_salary_text("$150K/yr - $180K/yr"), (150000, 180000, "USD"))

    def test_hourly_text_is_not_a_band(self):
        self.assertEqual(salary.parse_salary_text("€60/hr - €80/hr"), (None, None, None))


class AlarmTests(unittest.TestCase):

    def test_joko_band_is_high_alarm(self):
        self.assertEqual(salary.alarm_level(job(salary_min=91000, salary_max=145000)), "HIGH")

    def test_top_decides_not_floor(self):
        # Low floor, top over the bar → still an alarm.
        self.assertEqual(salary.alarm_level(job(salary_min=60000, salary_max=105000)), "ALARM")
        # Floor at 80k but top under the bar → no alarm.
        self.assertIsNone(salary.alarm_level(job(salary_min=80000, salary_max=90000)))

    def test_estimates_never_alarm(self):
        self.assertIsNone(salary.alarm_level(job(salary_source="model_estimate",
                                                 salary_min=150000, salary_max=180000)))
        self.assertIsNone(salary.alarm_level(job(salary_source="adzuna_predicted",
                                                 salary_min=150000, salary_max=180000)))

    def test_non_euro_band_never_alarms(self):
        self.assertIsNone(salary.alarm_level(job(salary_min=150000, salary_max=200000,
                                                 salary_currency="USD")))

    def test_alarm_section_lists_only_hits(self):
        html_out = generate_email.build_salary_alarm_html([
            job(salary_min=91000, salary_max=145000, salary_currency="EUR"),
            job(title="FP&A Manager", salary_min=60000, salary_max=80000),
            job(title="CFO", salary_source="model_estimate"),
        ])
        self.assertIn("Salary alarm", html_out)
        self.assertIn("Head of Finance", html_out)
        self.assertIn("€91k-€145k", html_out)
        self.assertNotIn("FP&amp;A Manager", html_out)
        self.assertNotIn("CFO", html_out)

    def test_no_hits_no_section(self):
        self.assertEqual(generate_email.build_salary_alarm_html([job()]), "")


class FetcherTests(unittest.TestCase):

    def test_ashby_adapter_requests_and_keeps_compensation(self):
        response = MagicMock(status_code=200)
        response.json.return_value = {"jobs": [{
            "title": "Head of Finance", "location": "Barcelona", "secondaryLocations": [],
            "jobUrl": "https://jobs.ashbyhq.com/joko/1", "descriptionPlain": "x" * 300,
            "publishedAt": "2026-11-01", "compensation": JOKO_COMP}]}
        with patch.object(fetch_ats.requests, "get", return_value=response) as get:
            out = fetch_ats.fetch_ashby({"board": "joko"})
        self.assertIn("includeCompensation=true", get.call_args[0][0])
        self.assertEqual((out[0]["salary_min"], out[0]["salary_max"], out[0]["salary_currency"]),
                         (91000, 145000, "EUR"))

    def test_company_entry_carries_salary(self):
        raw = [{"title": "Head of Finance", "location": "Barcelona, Spain", "url": "https://a",
                "description": "x" * 300, "posted": "", "salary_min": 91000,
                "salary_max": 145000, "salary_currency": "EUR"}]
        company = {"name": "Joko", "tier": "B", "tc_min": 1, "tc_max": 2,
                   "ats": {"type": "ashby", "board": "joko"}}
        with patch.dict(fetch_ats.ADAPTERS, {"ashby": lambda cfg: raw}):
            jobs, _ = fetch_ats.fetch_company(company)
        self.assertEqual((jobs[0]["salary_min"], jobs[0]["salary_max"]), (91000, 145000))

    def test_linkedin_card_reads_salary_chip(self):
        page = ('<li><div data-entity-urn="urn:li:jobPosting:123">'
                '<h3 class="base-search-card__title">Head of Finance</h3>'
                '<h4 class="base-search-card__subtitle">Joko</h4>'
                '<span class="job-search-card__location">Barcelona</span>'
                '<span class="job-search-card__salary-info">€91,000.00/yr - €145,000.00/yr</span>'
                '</div></li>')
        cards = fetch_linkedin.parse_cards(page)
        self.assertEqual(cards[0]["salary"], "€91,000.00/yr - €145,000.00/yr")

    def test_dedupe_keeps_currency_from_the_paid_copy(self):
        targets = [{"name": "Joko", "tier": "B", "tc_min": 1, "tc_max": 2}]
        li = {"id": "li", "title": "Head of Finance", "company": "Joko", "matched_query": "linkedin",
              "description": "x" * 900, "url": "https://li", "salary_min": None, "salary_max": None,
              "target_match": None}
        ats = {"id": "ats", "title": "Head of Finance", "company": "Joko", "matched_query": "ats:ashby",
               "description": "x", "url": "https://ashby", "salary_min": 91000, "salary_max": 145000,
               "salary_currency": "EUR", "target_match": None}
        unique, _ = dedupe.dedupe_jobs([li, ats], targets)
        self.assertEqual(len(unique), 1)
        self.assertEqual(unique[0]["salary_max"], 145000)
        self.assertEqual(unique[0]["salary_currency"], "EUR")


if __name__ == "__main__":
    unittest.main()

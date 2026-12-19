"""
Tests for the 19 Dec 2026 source work: Workday 429 handling (Cloudflare now
answers GitHub runners with 429 for most tenants) and the LinkedIn alert
emails read from Gmail.

No test here makes a network call.

Run: python3 -m unittest discover -s tests -t .
"""

import os
import sys
import json
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import fetch_ats  # noqa: E402
import fetch_gmail_alerts  # noqa: E402
import generate_email  # noqa: E402

_join = os.path.join

ALERT = """Your job alert for relocation in Spain
Head of Finance
Joko
Barcelona

1 company alum
View job: https://www.linkedin.com/comm/jobs/view/4484073103/?trackingId=abc&otpToken=SECRET123

---------------------------------------------------------

Finance Controller
DHL Supply Chain
Mataró

This company is actively hiring
Apply with resume & profile
View job: https://www.linkedin.com/comm/jobs/view/4482719971/?otpToken=SECRET456

---------------------------------------------------------

See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search?x=1
"""


class WorkdayRateLimitTests(unittest.TestCase):

    def _resp(self, code):
        r = MagicMock(status_code=code)
        r.json.return_value = {"jobPostings": []}
        return r

    def test_429_is_reported_as_rate_limited_not_retried(self):
        company = {"name": "Novartis Iberia", "tier": "A", "tc_min": 1, "tc_max": 2,
                   "ats": {"type": "workday", "tenant": "novartis",
                           "wd_candidates": ["wd3"], "site_candidates": ["Novartis_Careers"]}}
        with patch.object(fetch_ats.requests, "post", return_value=self._resp(429)) as post, \
             patch.object(fetch_ats.time, "sleep") as sleep:
            jobs, status = fetch_ats.fetch_company(company)
        self.assertEqual((jobs, status), ([], "RATE LIMITED (429)"))
        self.assertEqual(post.call_count, 1)      # no probing of other site names
        sleep.assert_not_called()                 # no retry pause either
        self.assertNotIn("_rate_limited", company["ats"])

    def test_run_skips_remaining_workday_after_limit(self):
        companies = [{"name": f"WD{i}", "tier": "A", "tc_min": 1, "tc_max": 2,
                      "ats": {"type": "workday", "tenant": f"t{i}", "wd_candidates": ["wd3"],
                              "site_candidates": ["X"]}} for i in range(6)]
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(fetch_ats, "load_companies", return_value=companies), \
             patch.object(fetch_ats.os.path, "join", side_effect=lambda *p: _join(tmp, p[-1])), \
             patch.object(fetch_ats.requests, "post", return_value=self._resp(429)) as post, \
             patch.object(fetch_ats.time, "sleep"):
            fetch_ats.run_fetch()
            data = json.load(open(_join(tmp, "fetched_jobs.json")))
        self.assertEqual(post.call_count, fetch_ats.WORKDAY_429_LIMIT)
        self.assertEqual(len(data["source_health"]["ats_rate_limited"]), 6)
        self.assertEqual(data["source_health"]["ats_failed"], [])

    def test_coverage_note_names_the_429s(self):
        note = generate_email.build_coverage_html({"ats_rate_limited": ["A", "B"]})
        self.assertIn("HTTP 429", note)
        self.assertIn("2 companies", note)


class GmailAlertTests(unittest.TestCase):

    def test_parse_alert_cards(self):
        cards = fetch_gmail_alerts.parse_alert(ALERT)
        self.assertEqual(cards, [
            {"id": "4484073103", "title": "Head of Finance", "company": "Joko", "location": "Barcelona"},
            {"id": "4482719971", "title": "Finance Controller", "company": "DHL Supply Chain",
             "location": "Mataró"},
        ])

    def test_sign_in_tokens_never_leave_the_parser(self):
        dumped = json.dumps(fetch_gmail_alerts.parse_alert(ALERT))
        self.assertNotIn("SECRET", dumped)
        self.assertNotIn("otpToken", dumped)

    def test_run_merges_with_clean_url(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"GMAIL_USERNAME": "u", "GMAIL_APP_PASSWORD": "p"}), \
             patch.object(fetch_gmail_alerts.os.path, "join", side_effect=lambda *p: _join(tmp, p[-1])), \
             patch.object(fetch_gmail_alerts, "read_alert_cards",
                          return_value=fetch_gmail_alerts.parse_alert(ALERT)), \
             patch.object(fetch_gmail_alerts, "fetch_detail", return_value="x" * 500), \
             patch.object(fetch_gmail_alerts, "load_target_companies", return_value=[]), \
             patch.object(fetch_gmail_alerts, "classify_language_fit", return_value=("EN", True)):
            fetch_gmail_alerts.run()
            data = json.load(open(_join(tmp, "fetched_jobs.json")))
        urls = [j["url"] for j in data["unmatched_jobs"]]
        self.assertIn("https://www.linkedin.com/jobs/view/4484073103", urls)
        self.assertTrue(all("token" not in u.lower() for u in urls))

    def test_imap_opened_read_only(self):
        box = MagicMock()
        box.search.return_value = ("OK", [b""])
        with patch.object(fetch_gmail_alerts.imaplib, "IMAP4_SSL", return_value=box):
            fetch_gmail_alerts.read_alert_cards("u", "p")
        box.select.assert_called_with("INBOX", readonly=True)


if __name__ == "__main__":
    unittest.main()

"""
fetch_gmail_alerts.py — job cards from the LinkedIn alert emails in the
candidate's own Gmail.

Why: LinkedIn already runs saved searches for the candidate and mails the
results ("Joko is hiring: Head of Finance", 29 Oct 2026). Those alerts see
login-only postings and relocation/remote searches the guest search below
never reaches, but nobody reads a dozen alert mails a week. This reads them.

How: IMAP over SSL with the same Gmail app password the digest is sent with
(GMAIL_USERNAME / GMAIL_APP_PASSWORD). The mailbox is opened READ-ONLY, so
nothing is marked read, moved or deleted. Only the plain-text job cards are
parsed: title, company, location and the numeric job id.

The links in these mails carry one-click sign-in tokens (otpToken, midToken).
They are never stored or printed — every posting is rebuilt as the clean
public URL https://www.linkedin.com/jobs/view/<id>.

A failure here never fails the digest.
"""

import os
import re
import sys
import json
import email
import imaplib
from email.header import decode_header
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from fetch_ats import passes_location_filter  # noqa: E402
from fetch_jobs import classify_language_fit, load_target_companies, match_company  # noqa: E402
from fetch_linkedin import fetch_detail, in_barcelona_area  # noqa: E402
from titles import DESCRIPTION_CAP, is_finance_title, title_gate  # noqa: E402

IMAP_HOST = "imap.gmail.com"
SENDERS = ("jobalerts-noreply@linkedin.com", "jobs-noreply@linkedin.com")
LOOKBACK_DAYS = 8          # weekly run + a day of slack
MAX_MESSAGES = 60          # per sender — alerts come a few a day at most
MAX_DETAILS = 25           # posting bodies fetched per run (one request each)

_JOB_ID = re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(\d{6,})")
_SEPARATOR = re.compile(r"^-{10,}\s*$", re.M)
_NOISE = re.compile(
    r"(company alum|actively hiring|apply with|easy apply|promoted|connection|"
    r"school alum|be an early applicant|^\d+ applicants?)", re.I)


def _plain_body(msg):
    """First text/plain part, decoded."""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain":
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    return ""


def parse_alert(text):
    """LinkedIn alert plain text → [{id, title, company, location}].

    Each card is a block: title, company, location, a few badge lines, then
    'View job: <url with the job id>'. Blocks are split on the dashed rule."""
    cards = []
    for block in _SEPARATOR.split(text or ""):
        match = _JOB_ID.search(block)
        if not match:
            continue
        lines = [ln.strip() for ln in block[: match.start()].splitlines()]
        lines = [ln for ln in lines
                 if ln and not ln.lower().startswith(("view job", "your job alert", "see all jobs"))
                 and not _NOISE.search(ln)]
        if len(lines) < 2:
            continue
        # Anything above the card (the alert header) is dropped by reading the
        # card from the bottom: title, company, then location when present.
        if len(lines) >= 3:
            title, company, location = lines[-3], lines[-2], lines[-1]
        else:
            title, company, location = lines[0], lines[1], ""
        cards.append({"id": match.group(1), "title": title, "company": company, "location": location})
    return cards


def read_alert_cards(user, password, since=None):
    """All job cards from recent LinkedIn alert mails, unique by job id."""
    since = since or (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS))
    box = imaplib.IMAP4_SSL(IMAP_HOST)
    try:
        box.login(user, password)
        box.select("INBOX", readonly=True)
        cards = {}
        for sender in SENDERS:
            status, data = box.search(None, "FROM", f'"{sender}"', "SINCE", since.strftime("%d-%b-%Y"))
            if status != "OK":
                continue
            for num in (data[0].split() or [])[-MAX_MESSAGES:]:
                # BODY.PEEK keeps the \\Seen flag untouched even on a writable box.
                status, parts = box.fetch(num, "(BODY.PEEK[])")
                if status != "OK" or not parts or not isinstance(parts[0], tuple):
                    continue
                msg = email.message_from_bytes(parts[0][1])
                for card in parse_alert(_plain_body(msg)):
                    cards.setdefault(card["id"], card)
        return list(cards.values())
    finally:
        try:
            box.logout()
        except Exception:
            pass


def _wanted_location(location):
    return in_barcelona_area(location) or passes_location_filter(location)


def run():
    user = os.environ.get("GMAIL_USERNAME")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if not (user and password):
        print("⚠️ Gmail alerts skipped — GMAIL_USERNAME / GMAIL_APP_PASSWORD not set")
        return

    data_path = os.path.join(os.path.dirname(__file__), "..", "data", "fetched_jobs.json")
    if os.path.exists(data_path):
        with open(data_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {"matched_jobs": [], "unmatched_jobs": []}
    data.setdefault("matched_jobs", [])
    data.setdefault("unmatched_jobs", [])
    dropped = data.setdefault("dropped", [])

    print("📨 Reading LinkedIn alert emails from Gmail (read-only)...")
    cards = read_alert_cards(user, password)
    print(f"   {len(cards)} unique job cards in the last {LOOKBACK_DAYS} days")

    pool = data["matched_jobs"] + data["unmatched_jobs"]
    known_ids = {str(j.get("id")) for j in pool}
    known_pairs = {((j.get("title") or "").lower().strip(), (j.get("company") or "").lower().strip())
                   for j in pool}
    targets = load_target_companies()

    survivors = []
    for card in cards:
        reason = title_gate(card["title"])
        if reason:
            if is_finance_title(card["title"]):
                dropped.append({"title": card["title"], "company": card["company"],
                                "reason": reason, "source": "linkedin alert"})
            continue
        if not _wanted_location(card["location"]):
            continue
        if f"li-{card['id']}" in known_ids:
            continue
        if (card["title"].lower().strip(), card["company"].lower().strip()) in known_pairs:
            continue
        survivors.append(card)

    added = 0
    for card in survivors[:MAX_DETAILS]:
        description = fetch_detail(card["id"])
        if not description:
            continue  # closed, gone, or LinkedIn refused the read
        target = match_company(card["company"], targets)
        entry = {
            "id": f"li-{card['id']}",
            "title": card["title"],
            "company": card["company"] or "Confidential",
            "location": card["location"],
            "description": description[:DESCRIPTION_CAP],
            "salary_min": None,
            "salary_max": None,
            "url": f"https://www.linkedin.com/jobs/view/{card['id']}",
            "created": "",
            "contract_type": "",
            "category": "Finance (LinkedIn alert email)",
            "matched_query": "linkedin",
            "target_match": {
                "name": target["name"], "tier": target["tier"],
                "tc_min": target["tc_min"], "tc_max": target["tc_max"],
                "notes": target.get("notes", ""),
            } if target else None,
        }
        tag, keep = classify_language_fit(entry, target is not None)
        entry["language_fit"] = tag
        if not keep:
            continue
        data["matched_jobs" if target else "unmatched_jobs"].append(entry)
        added += 1
        print(f"       → {entry['title']} | {entry['company']}")

    data["total_matched"] = len(data["matched_jobs"])
    data["gmail_alert_jobs_added"] = added
    with open(data_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"✅ Gmail alerts complete — {added} new jobs merged")


def mark_unavailable(reason):
    data_path = os.path.join(os.path.dirname(__file__), "..", "data", "fetched_jobs.json")
    if not os.path.exists(data_path):
        return
    with open(data_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("source_health", {})["gmail_alerts_unavailable"] = reason
    with open(data_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    try:
        run()
    except Exception as error:  # never fail the digest over this source
        reason = type(error).__name__
        print(f"⚠️ Gmail alerts unavailable this run ({reason}) — continuing without them")
        mark_unavailable(reason)

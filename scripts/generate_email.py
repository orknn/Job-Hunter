"""
generate_email.py — Puanlanan ilanlardan premium HTML email oluşturur.
Dark theme, tier bazlı gruplandırma, detaylı kartlar.
"""

import os
import sys
import html
import json
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from salary import ALARM_HIGH_TOP, ALARM_MIN_TOP, alarm_level, posted_top  # noqa: E402

_SYMBOL = {"EUR": "€", "USD": "$", "GBP": "£"}


def load_scored_jobs():
    """Load scored jobs from JSON file."""
    data_path = os.path.join(os.path.dirname(__file__), "..", "data", "scored_jobs.json")
    with open(data_path, "r", encoding="utf-8") as f:
        return json.load(f)


def count_target_companies():
    path = os.path.join(os.path.dirname(__file__), "..", "data", "target_companies.json")
    with open(path, "r", encoding="utf-8") as f:
        return len(json.load(f))


def load_gap_report():
    """Load positioning gap report, if analyze_gaps.py produced one this run."""
    data_path = os.path.join(os.path.dirname(__file__), "..", "data", "gap_report.json")
    if not os.path.exists(data_path):
        return None
    with open(data_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_fit_notes():
    """Per-job strengths and gaps from score_jobs.py — a private file, absent
    when the run had no skill profile."""
    data_path = os.path.join(os.path.dirname(__file__), "..", "data", "fit_notes.json")
    if not os.path.exists(data_path):
        return {}
    with open(data_path, "r", encoding="utf-8") as f:
        notes = json.load(f)
    return notes if isinstance(notes, dict) else {}


def build_gap_report_html(report):
    """The development-focus block at the top: one paragraph, then the counts
    it was written from so the prose can be checked against them."""
    if not report or not report.get("top_gaps"):
        return ""

    compared = report.get("jobs_compared", 0)
    rows = ""
    for gap in report["top_gaps"]:
        must = gap.get("must_count", 0)
        must_note = f" · must-have in {must}" if must else ""
        examples = ", ".join(html.escape(e) for e in gap.get("examples", [])[:3])
        rows += f"""
        <div style="padding:8px 0;border-top:1px solid #2d2d44;">
          <span style="color:#e2e8f0;font-weight:700;font-size:13px;">{html.escape(gap.get('name', ''))}</span>
          <span style="color:#f87171;font-size:12px;font-weight:600;"> {gap.get('count', 0)} of {compared} ads{must_note}</span>
          <div style="color:#64748b;font-size:11px;margin-top:2px;">{examples}</div>
        </div>
        """

    paragraph = html.escape(report.get("paragraph", ""))
    paragraph_html = (f'<div style="color:#cbd5e1;font-size:13px;line-height:1.6;margin-bottom:12px;">{paragraph}</div>'
                      if paragraph else "")
    return f"""
    <div style="background:#1a1a2e;border:1px solid #2d2d44;border-left:4px solid #a78bfa;border-radius:12px;padding:20px;margin-bottom:24px;">
      <div style="font-size:15px;font-weight:700;color:#e2e8f0;margin-bottom:8px;">🧭 What to develop — from this week's ads</div>
      {paragraph_html}
      {rows}
      <div style="color:#475569;font-size:11px;margin-top:8px;">Counted over the {compared} of {report.get('jobs_total', compared)} ads whose text listed concrete requirements.</div>
    </div>
    """


def build_fit_html(fit):
    """The + / − lines on a card: what the ad asks for that the candidate has,
    and what it asks for that he does not."""
    if not fit:
        return ""
    if not fit.get("requirements_visible"):
        return ('<div style="color:#64748b;font-size:12px;margin-bottom:12px;">'
                '± Requirements not listed in the ad text we could fetch</div>')

    def line(sign, color, items):
        if not items:
            return ""
        return (f'<div style="color:{color};font-size:12px;line-height:1.5;">'
                f'<b>{sign}</b> {" · ".join(items)}</div>')

    plus = [html.escape(s) for s in fit.get("strengths", [])]
    minus = [html.escape(g.get("label", "")) + (" <b>(must)</b>" if g.get("need") == "must" else "")
             for g in fit.get("gaps", [])]
    body = line("+", "#10b981", plus) + line("−", "#f87171", minus)
    if not minus:
        body += '<div style="color:#64748b;font-size:12px;">− no gap against the listed requirements</div>'
    return f'<div style="margin-bottom:12px;">{body}</div>'


def get_score_color(score):
    """Return color for score badge."""
    colors = {
        "A": "#10b981",  # Emerald green
        "B": "#3b82f6",  # Blue
        "C": "#f59e0b",  # Amber
        "D": "#ef4444",  # Red
    }
    return colors.get(score, "#6b7280")


def get_priority_badge(priority):
    """Return HTML badge for apply priority."""
    styles = {
        "APPLY NOW": ("🎯", "#10b981", "#052e16"),
        "WATCH": ("👀", "#f59e0b", "#451a03"),
        "SKIP": ("⏭", "#6b7280", "#1f2937"),
    }
    icon, bg, text = styles.get(priority, ("", "#6b7280", "#1f2937"))
    return f'<span style="background:{bg}20;color:{bg};padding:3px 10px;border-radius:12px;font-size:12px;font-weight:600;">{icon} {priority}</span>'


def get_hqp_badge(risk):
    """Return HTML badge for HQP risk."""
    styles = {
        "LOW": ("✅", "#10b981"),
        "MEDIUM": ("⚠️", "#f59e0b"),
        "HIGH": ("🚨", "#ef4444"),
    }
    icon, color = styles.get(risk, ("❓", "#6b7280"))
    return f'<span style="color:{color};font-size:12px;">{icon} HQP Risk: {risk}</span>'


def _fmt_eur(n, symbol="€"):
    """Format an amount compactly: 90000 → €90k, 1500 → €1.5k, 800 → €800."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return None
    if n >= 1000:
        k = n / 1000
        return f"{symbol}{k:.0f}k" if k == int(k) else f"{symbol}{k:.1f}k"
    return f"{symbol}{int(n)}"


def _salary_range(smin, smax, currency=None):
    """Build an '€X-Y' string from whatever bounds are present."""
    symbol = _SYMBOL.get((currency or "EUR").upper(), f"{currency} ")
    lo, hi = _fmt_eur(smin, symbol), _fmt_eur(smax, symbol)
    if lo and hi:
        return f"{lo}-{hi}" if lo != hi else lo
    return lo or hi


def format_salary(job):
    """Render the headline salary honestly, per its source:
      posting          → 💰 €X-Y                    (real numbers from the ad)
      adzuna_predicted → 💰 €X-Y (Adzuna tahmini)   (Adzuna's ML guess)
      model_estimate   → 💰 ~€X-Y (tahmini)          (the model's rubric estimate)"""
    source = job.get("salary_source", "model_estimate")
    rng = _salary_range(job.get("salary_min"), job.get("salary_max"), job.get("salary_currency"))

    if source == "posting" and rng:
        return f"💰 {rng}"
    if source == "adzuna_predicted" and rng:
        return f"💰 {rng} (Adzuna tahmini)"
    tc = job.get("scoring", {}).get("tc_estimate", "N/A")
    return f"💰 ~{tc} (tahmini)"


def get_seen_badge(job):
    """NEW for a posting no earlier digest showed, else when it first appeared."""
    if job.get("is_new", True):
        return '<span style="background:#a78bfa20;color:#a78bfa;padding:3px 10px;border-radius:12px;font-size:12px;font-weight:700;">🆕 NEW</span>'
    try:
        first = datetime.fromisoformat(job["first_seen"]).strftime("%d %b")
    except (KeyError, ValueError):
        return ""
    return f'<span style="color:#64748b;font-size:12px;">first seen {first}</span>'


def build_salary_alarm_html(jobs):
    """Top-of-mail list: postings whose OWN stated pay band reaches the bar.
    Model estimates never count — only the number the employer published."""
    hits = [(alarm_level(j), j) for j in jobs]
    hits = [(lvl, j) for lvl, j in hits if lvl]
    if not hits:
        return ""
    hits.sort(key=lambda h: (h[0] != "HIGH", -(posted_top(h[1]) or 0)))

    rows = ""
    for lvl, j in hits:
        color = "#10b981" if lvl == "HIGH" else "#3b82f6"
        badge = "🔥 ≥€120k" if lvl == "HIGH" else "💶 €100–120k"
        rng = _salary_range(j.get("salary_min"), j.get("salary_max"), j.get("salary_currency"))
        title = html.escape(j.get("title", ""))
        if j.get("url"):
            title = f'<a href="{html.escape(j["url"])}" style="color:#e2e8f0;text-decoration:none;">{title}</a>'
        new = " · 🆕" if j.get("is_new", True) else ""
        rows += (
            f'<div style="padding:10px 0;border-bottom:1px solid #2d2d44;">'
            f'<span style="background:{color}20;color:{color};padding:2px 8px;border-radius:10px;'
            f'font-size:11px;font-weight:700;">{badge}</span> '
            f'<span style="color:#e2e8f0;font-size:14px;font-weight:600;">{title}</span>'
            f'<div style="color:#94a3b8;font-size:12px;margin-top:4px;">'
            f'{html.escape(j.get("company", ""))} · {html.escape(j.get("location", ""))}'
            f' · <b style="color:{color};">{rng}</b>{new}</div></div>')
    return f"""
    <div style="background:#10b98110;border:1px solid #10b98155;border-radius:12px;padding:20px;margin-bottom:24px;">
      <h2 style="color:#10b981;font-size:18px;font-weight:800;margin:0 0 4px 0;">💶 Salary alarm</h2>
      <div style="color:#94a3b8;font-size:12px;margin-bottom:8px;">
        Posted pay band tops €{ALARM_MIN_TOP // 1000}k+ (🔥 = €{ALARM_HIGH_TOP // 1000}k+). Employer's own figures, not estimates.
      </div>
      {rows}
    </div>
    """


# The title gate cuts far more than the scorer does; past this many its rows
# stop earning their space in a mail and stay in the run artifact instead.
MAX_TITLE_GATE_ROWS = 30


def build_rejected_html(rejected):
    """Compact audit list of what was cut and why — a wrong cut should be visible."""
    if not rejected:
        return ""
    judged = [r for r in rejected if r.get("stage") != "title gate"]
    by_title = [r for r in rejected if r.get("stage") == "title gate"]
    shown = judged + by_title[:MAX_TITLE_GATE_ROWS]

    rows = ""
    for r in shown:
        title = html.escape(r.get("title", ""))
        if r.get("url"):
            title = f'<a href="{html.escape(r["url"])}" style="color:#94a3b8;text-decoration:none;">{title}</a>'
        rows += (f'<div style="padding:4px 0;font-size:11px;color:#64748b;line-height:1.5;">'
                 f'<span style="color:#94a3b8;">{title}</span> · {html.escape(r.get("company", ""))} '
                 f'— <span style="color:#f59e0b;">{html.escape(r.get("reason", ""))}</span></div>')
    hidden = len(rejected) - len(shown)
    if hidden:
        rows += (f'<div style="padding:4px 0;font-size:11px;color:#475569;">'
                 f'…and {hidden} more cut on title alone (full list in the run artifact)</div>')
    return f"""
    <div style="margin-top:32px;background:#1a1a2e;border:1px solid #2d2d44;border-radius:12px;padding:16px 20px;">
      <div style="font-size:13px;font-weight:700;color:#94a3b8;margin-bottom:8px;">✂️ Filtered out — {len(rejected)} finance postings</div>
      {rows}
    </div>
    """


def get_recruiter_badge(job):
    """Agency-placed ad: the hiring company is unnamed, so brand, sponsorship
    and stability in the scores are the model's guesses."""
    if not job.get("via_recruiter"):
        return ""
    return ('<span style="background:#f59e0b20;color:#f59e0b;padding:3px 10px;border-radius:12px;'
            'font-size:12px;font-weight:700;" title="Placed by an agency — employer not named">'
            '🧭 via recruiter</span>')


def get_also_on(job):
    """Other sources that carried the same role, merged into this card."""
    also = job.get("also_on") or []
    if not also:
        return ""
    return f'<div style="font-size:11px;color:#64748b;margin-top:4px;">also on {html.escape(", ".join(also))}</div>'


def build_coverage_html(health):
    """What could not be searched this run. Silent gaps used to live in the CI
    log only: Microsoft, Puig and Affinity failed every Saturday unnoticed."""
    health = health or {}
    lines = []
    failed = health.get("ats_failed") or []
    if failed:
        lines.append(f'<span style="color:#f59e0b;">⚠️ Career site unreachable:</span> '
                     f'{html.escape(", ".join(failed))}')
    adzuna_failed = health.get("adzuna_failed_queries") or []
    if adzuna_failed:
        total = health.get("adzuna_total_queries") or len(adzuna_failed)
        lines.append(f'<span style="color:#f59e0b;">⚠️ Adzuna search failed for {len(adzuna_failed)} of {total} queries</span>')
    limited = health.get("ats_rate_limited") or []
    if limited:
        lines.append(f'<span style="color:#f59e0b;">⚠️ Workday career sites refused automated requests (HTTP 429):</span> '
                     f'{len(limited)} companies seen only through LinkedIn/Adzuna this week')
    if health.get("gmail_alerts_unavailable"):
        lines.append('<span style="color:#f59e0b;">⚠️ LinkedIn alert emails could not be read this run</span>')
    if health.get("linkedin_unavailable"):
        lines.append('<span style="color:#f59e0b;">⚠️ LinkedIn search unavailable this run</span>')
    unconfigured = health.get("ats_unconfigured") or []
    if unconfigured:
        lines.append(f'{len(unconfigured)} target companies have no career-site feed and are only '
                     f'seen through Adzuna/LinkedIn')
    if not lines:
        return ""
    rows = "".join(f'<div style="padding:3px 0;">{line}</div>' for line in lines)
    return f"""
    <div style="margin-top:24px;background:#1a1a2e;border:1px solid #2d2d44;border-radius:12px;padding:14px 20px;font-size:12px;color:#94a3b8;line-height:1.5;">
      <div style="font-size:13px;font-weight:700;color:#94a3b8;margin-bottom:6px;">📡 Coverage this week</div>
      {rows}
    </div>
    """


def build_job_card(job):
    """Build HTML card for a single job."""
    scoring = job.get("scoring", {})
    score = scoring.get("overall_score", "?")
    score_color = get_score_color(score)
    salary_html = format_salary(job)
    fit_summary = scoring.get("fit_summary", "")
    priority = scoring.get("apply_priority", "WATCH")
    hqp_risk = scoring.get("hqp_risk", "MEDIUM")
    target = job.get("target_match", {})
    tier = target.get("tier", "?") if target else "New"
    url = job.get("url", "#")

    # Dimension scores as mini badges
    dim_scores = scoring.get("dimension_scores", {})
    dim_html = ""
    dim_labels = {
        "total_comp": "💰 Comp",
        "hqp_visa_ease": "🛂 Visa",
        "english_first": "🇬🇧 Eng",
        "career_trajectory": "📈 Career",
        "industry_pull": "🏭 Industry",
        "scope": "📊 Scope",
        "working_model": "🏠 WFH",
        "stability": "🏛 Stable",
        "brand_value": "⭐ Brand",
        "side_hustle": "🌙 Side",
    }
    for key, label in dim_labels.items():
        dim_val = dim_scores.get(key, "?")
        dim_color = get_score_color(dim_val)
        dim_html += f'<span style="display:inline-block;margin:2px 3px;padding:2px 6px;background:{dim_color}15;color:{dim_color};border-radius:4px;font-size:10px;font-weight:600;">{label}: {dim_val}</span>'

    return f"""
    <div style="background:#1a1a2e;border:1px solid #2d2d44;border-left:4px solid {score_color};border-radius:12px;padding:20px;margin-bottom:16px;">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px;">
        <div>
          <div style="font-size:18px;font-weight:700;color:#e2e8f0;margin-bottom:4px;">{job.get('company', 'Unknown')}</div>
          <div style="font-size:14px;color:#94a3b8;">{job.get('title', '')}</div>
          <div style="font-size:12px;color:#64748b;margin-top:4px;">📍 {job.get('location', 'Barcelona')}</div>
          {get_also_on(job)}
        </div>
        <div style="text-align:right;">
          <div style="background:{score_color};color:#000;font-size:24px;font-weight:800;width:44px;height:44px;border-radius:10px;display:inline-flex;align-items:center;justify-content:center;">{score}</div>
          <div style="font-size:11px;color:#64748b;margin-top:4px;">Tier {tier}</div>
        </div>
      </div>

      <div style="display:flex;gap:12px;align-items:center;margin-bottom:12px;flex-wrap:wrap;">
        <span style="color:#e2e8f0;font-weight:600;font-size:14px;">{salary_html}</span>
        {get_priority_badge(priority)}
        {get_hqp_badge(hqp_risk)}
        {get_seen_badge(job)}
        {get_recruiter_badge(job)}
      </div>

      <div style="color:#cbd5e1;font-size:13px;line-height:1.6;margin-bottom:12px;padding:12px;background:#16162a;border-radius:8px;">
        {fit_summary}
      </div>

      {build_fit_html(job.get("fit"))}

      <div style="margin-bottom:12px;">{dim_html}</div>

      <a href="{url}" style="display:inline-block;background:{score_color};color:#000;text-decoration:none;padding:8px 20px;border-radius:8px;font-weight:700;font-size:13px;">
        View Job ↗
      </a>
    </div>
    """


def generate_email():
    """Generate the full HTML email."""
    data = load_scored_jobs()
    jobs = data.get("scored_jobs", [])
    fit_notes = load_fit_notes()
    for job in jobs:
        job["fit"] = fit_notes.get(str(job.get("id")))
    score_date = data.get("score_date", datetime.utcnow().isoformat())
    gap_report_html = build_gap_report_html(load_gap_report())

    # Parse date for display
    try:
        dt = datetime.fromisoformat(score_date.replace("Z", "+00:00"))
        date_display = dt.strftime("%A, %d %B %Y")
    except Exception:
        date_display = score_date[:10]

    # Two lanes: Director/Head-level targets, and the rung below them.
    order = {"A": 0, "B": 1, "C": 2, "D": 3}

    def lane_of(job):
        return job.get("scoring", {}).get("level", "TARGET")

    def sort_key(job):
        # Within a grade, postings no earlier digest showed come first.
        return (order.get(job.get("scoring", {}).get("overall_score"), 4),
                not job.get("is_new", True))

    target_jobs = sorted((j for j in jobs if lane_of(j) != "STEP_DOWN"), key=sort_key)
    step_down_jobs = sorted((j for j in jobs if lane_of(j) == "STEP_DOWN"), key=sort_key)

    groups = {"A": [], "B": [], "C": [], "D": []}
    for job in target_jobs:
        grade = job.get("scoring", {}).get("overall_score", "D")
        if grade in groups:
            groups[grade].append(job)

    # Count stats
    total = len(jobs)
    new_count = len([j for j in jobs if j.get("is_new", True)])
    apply_now = len([j for j in jobs if j.get("scoring", {}).get("apply_priority") == "APPLY NOW"])
    company_count = count_target_companies()

    def section(label, color, section_jobs):
        cards = "".join(build_job_card(j) for j in section_jobs)
        return f"""
        <div style="margin-top:32px;">
          <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;">
            <h2 style="color:{color};font-size:18px;font-weight:700;margin:0;">{label}</h2>
            <span style="background:{color}20;color:{color};padding:4px 12px;border-radius:20px;font-size:12px;font-weight:600;">{len(section_jobs)} position{'s' if len(section_jobs) != 1 else ''}</span>
          </div>
          {cards}
        </div>
        """

    # Build sections
    sections_html = ""
    tier_labels = {
        "A": ("🏆 TIER A — Top Matches", "#10b981"),
        "B": ("⭐ TIER B — Strong Matches", "#3b82f6"),
        "C": ("📋 TIER C — Worth Watching", "#f59e0b"),
        "D": ("📌 TIER D — Lower Priority", "#6b7280"),
    }

    for grade in ["A", "B", "C", "D"]:
        if groups[grade]:
            sections_html += section(*tier_labels[grade], groups[grade])

    if step_down_jobs:
        sections_html += section("🪜 ONE RUNG BELOW — Senior Manager / Senior FBP",
                                 "#a78bfa", step_down_jobs)

    # No jobs fallback
    if total == 0:
        sections_html = f"""
        <div style="text-align:center;padding:60px 20px;">
          <div style="font-size:48px;margin-bottom:16px;">🔍</div>
          <div style="color:#94a3b8;font-size:16px;">No matching positions found this week.</div>
          <div style="color:#64748b;font-size:13px;margin-top:8px;">The search covered all {company_count} target companies. Keep watching — new roles get posted regularly.</div>
        </div>
        """

    page = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Weekly Job Digest</title>
</head>
<body style="margin:0;padding:0;background:#0f0f23;font-family:'Segoe UI',Roboto,Arial,sans-serif;">
  <div style="max-width:680px;margin:0 auto;padding:24px 16px;">

    <!-- Header -->
    <div style="text-align:center;padding:32px 20px;background:linear-gradient(135deg,#1a1a2e 0%,#16213e 100%);border-radius:16px;margin-bottom:24px;border:1px solid #2d2d44;">
      <div style="font-size:32px;margin-bottom:8px;">🎯</div>
      <h1 style="color:#e2e8f0;font-size:24px;font-weight:800;margin:0 0 8px 0;">Weekly Job Digest</h1>
      <div style="color:#94a3b8;font-size:14px;">{date_display}</div>

      <!-- Stats bar -->
      <div style="display:flex;justify-content:center;gap:24px;margin-top:20px;">
        <div style="text-align:center;">
          <div style="color:#10b981;font-size:28px;font-weight:800;">{total}</div>
          <div style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:1px;">Matches</div>
        </div>
        <div style="text-align:center;">
          <div style="color:#f59e0b;font-size:28px;font-weight:800;">{apply_now}</div>
          <div style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:1px;">Apply Now</div>
        </div>
        <div style="text-align:center;">
          <div style="color:#a78bfa;font-size:28px;font-weight:800;">{new_count}</div>
          <div style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:1px;">New</div>
        </div>
        <div style="text-align:center;">
          <div style="color:#3b82f6;font-size:28px;font-weight:800;">{company_count}</div>
          <div style="color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:1px;">Companies</div>
        </div>
      </div>
    </div>

    <!-- Salary alarm: posted bands that reach the bar -->
    {build_salary_alarm_html(jobs)}

    <!-- Positioning Gap Report -->
    {gap_report_html}

    <!-- Job Sections -->
    {sections_html}

    <!-- Audit: what was cut and why -->
    {build_rejected_html(data.get("rejected", []))}

    <!-- Coverage: sources that could not be searched -->
    {build_coverage_html(data.get("source_health"))}

    <!-- Footer -->
    <div style="text-align:center;padding:32px 20px;margin-top:32px;border-top:1px solid #2d2d44;">
      <div style="color:#64748b;font-size:12px;">
        Job Hunter · Automated weekly digest<br>
        Powered by Adzuna + company career sites + LinkedIn + OpenAI<br>
        <span style="color:#475569;">{company_count} target companies · Barcelona & Remote</span>
      </div>
    </div>

  </div>
</body>
</html>"""

    # Save HTML
    output_path = os.path.join(os.path.dirname(__file__), "..", "data", "email_digest.html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(page)

    print(f"✅ Email HTML generated: {output_path}")
    print(f"   Total jobs: {total} | New: {new_count} | Apply Now: {apply_now}")

    return page, total


if __name__ == "__main__":
    generate_email()

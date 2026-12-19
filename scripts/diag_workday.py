"""Temporary diagnostic: why do Workday CXS calls fail? Prints status per header variant."""
import requests, json
T = [("novartis","wd3","Novartis_Careers"),("roche","wd3","roche-ext"),("nvidia","wd5","NVIDIAExternalCareerSite"),
     ("amgen","wd1","Careers"),("salesforce","wd12","External_Career_Site"),("cisco","wd5","Cisco_Careers")]
BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
VARIANTS = {
 "current": {"User-Agent": "Mozilla/5.0 (Job-Hunter weekly digest; personal use)", "Content-Type": "application/json"},
 "json_accept": {"User-Agent": "Mozilla/5.0 (Job-Hunter weekly digest; personal use)", "Content-Type": "application/json", "Accept": "application/json"},
 "browser": {"User-Agent": BROWSER, "Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"},
}
for t, wd, site in T:
    url = f"https://{t}.{wd}.myworkdayjobs.com/wday/cxs/{t}/{site}/jobs"
    for name, h in VARIANTS.items():
        for body in ({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "finance"},):
            try:
                r = requests.post(url, json=body, headers=h, timeout=20)
                print(f"{t:12s} {name:12s} {r.status_code} server={r.headers.get('server')} ct={r.headers.get('content-type')} :: {r.text[:160]!r}")
            except Exception as e:
                print(f"{t:12s} {name:12s} EXC {e!r}"[:200])
    # session: GET the page first for cookies, then POST
    s = requests.Session()
    try:
        g = s.get(f"https://{t}.{wd}.myworkdayjobs.com/en-US/{site}", headers={"User-Agent": BROWSER}, timeout=20)
        r = s.post(url, json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "finance"},
                   headers={"User-Agent": BROWSER, "Content-Type": "application/json", "Accept": "application/json"}, timeout=20)
        print(f"{t:12s} session      GET {g.status_code} POST {r.status_code} :: {r.text[:160]!r}")
    except Exception as e:
        print(f"{t:12s} session EXC {e!r}"[:200])

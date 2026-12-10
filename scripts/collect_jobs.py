#!/usr/bin/env python3
"""Collect hospitality jobs from local employers' own career sites.

Runs once a day (see .github/workflows/collect-jobs.yml). For each employer
listed in content/job-sources.json (editable in /admin under "Job sources"),
it reads the public job listings on that employer's careers site, keeps the
ones located in the area, and writes data/collected-jobs.json. build.py adds
those jobs to the Careers job board, each linking to the employer's own
posting.

Good manners, by design:
  * every site's robots.txt is checked first, and disallowed pages are skipped
  * the script says who it is in its User-Agent and pauses between requests
  * only the title, employer, location, date, job type and link are kept;
    descriptions stay on the employer's site
If an employer's site can't be read today, yesterday's jobs for that
employer are kept (until they age out) so the board doesn't flicker.

Standard library only:  python3 scripts/collect_jobs.py [--only "Employer"]
"""

import datetime as dt
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "content" / "job-sources.json"
OUT = ROOT / "data" / "collected-jobs.json"

USER_AGENT = "TourismWorksHere-JobCollector/1.0 (+https://wilmington-tourism-hub.vercel.app/careers/)"
PAUSE_SECONDS = 1.5
TIMEOUT = 30
NOW = dt.datetime.now(dt.timezone.utc)


class Skip(Exception):
    """An employer that can't be read today (blocked, missing or broken)."""


# ===================================================================== http

_robots = {}
_last_hit = {}


def _robots_rules(text):
    """Rules from robots.txt for our user agent (or *), per RFC 9309."""
    groups, agents, rules, in_rules = {}, [], [], False
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = [x.strip() for x in line.split(":", 1)]
        key = key.lower()
        if key == "user-agent":
            if in_rules:
                agents, rules, in_rules = [], [], False
            agents.append(value.lower())
            for a in agents:
                groups.setdefault(a, rules)
        elif key in ("allow", "disallow") and agents:
            in_rules = True
            rules.append((key == "allow", value))
    me = USER_AGENT.split("/")[0].lower()
    for agent, r in groups.items():
        if agent != "*" and agent in me:
            return r
    return groups.get("*", [])


def _rule_matches(pattern, path):
    if not pattern:
        return False
    regex = re.escape(pattern).replace(r"\*", ".*")
    if regex.endswith(r"\$"):
        regex = regex[:-2] + "$"
    return re.match(regex, path) is not None


def allowed(url):
    parts = urllib.parse.urlsplit(url)
    base = "%s://%s" % (parts.scheme, parts.netloc)
    if base not in _robots:
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                _robots[base] = _robots_rules(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            # No robots.txt (4xx) means no rules; a server error means stay out for today.
            _robots[base] = [] if 400 <= e.code < 500 else [(False, "/")]
        except Exception:
            _robots[base] = []
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    best = None  # longest matching rule wins; on a tie, allow wins
    for allow, pattern in _robots[base]:
        if _rule_matches(pattern, path):
            if best is None or len(pattern) > len(best[1]) or (len(pattern) == len(best[1]) and allow):
                best = (allow, pattern)
    return best is None or best[0]


def fetch(url, data=None, headers=None, as_json=True):
    if not allowed(url):
        raise Skip("the site's robots.txt asks automated visitors not to read %s" % urllib.parse.urlsplit(url).path)
    host = urllib.parse.urlsplit(url).netloc
    wait = PAUSE_SECONDS - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    h = {"User-Agent": USER_AGENT, "Accept": "application/json" if as_json else "text/html,*/*"}
    h.update(headers or {})
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 429 and not h.get("X-Retry"):
            time.sleep(int(e.headers.get("Retry-After") or 20) if str(e.headers.get("Retry-After") or "").isdigit() else 20)
            h["X-Retry"] = "1"
            return fetch(url, data, h, as_json)
        raise Skip("the site answered %d for %s" % (e.code, url))
    except Exception as e:
        raise Skip("couldn't reach %s (%s)" % (host, e.__class__.__name__))
    finally:
        _last_hit[host] = time.time()
    if not as_json:
        if re.search(r"cf-chl|captcha|Attention Required|Just a moment\.\.\.", raw[:5000], re.I):
            raise Skip("the site shows a bot check, so it was left alone")
        return raw
    try:
        return json.loads(raw)
    except ValueError:
        raise Skip("the site didn't return job data")


# ===================================================================== helpers

def iso_date(value):
    """Best-effort YYYY-MM-DD from the many date styles platforms use."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):  # milliseconds since 1970
        return dt.datetime.fromtimestamp(value / 1000, dt.timezone.utc).date().isoformat()
    s = str(value).strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m.group(1)
    m = re.search(r"(\d+)\+?\s+days?\s+ago", s, re.I)
    if m:
        return (NOW - dt.timedelta(days=int(m.group(1)))).date().isoformat()
    if re.search(r"today|just posted", s, re.I):
        return NOW.date().isoformat()
    if re.search(r"yesterday", s, re.I):
        return (NOW - dt.timedelta(days=1)).date().isoformat()
    for fmt in ("%m/%d/%Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(text or ""))).split())


def job(title, url, location="", posted="", job_type=""):
    return {"title": clean(title), "url": url, "location": clean(location),
            "posted": iso_date(posted), "job_type": clean(job_type)}


# ===================================================================== readers
# Each reader takes the employer's settings and returns a list of jobs.

def read_greenhouse(e):
    data = fetch("https://boards-api.greenhouse.io/v1/boards/%s/jobs" % urllib.parse.quote(e["id"]))
    return [job(j.get("title"), j.get("absolute_url"), (j.get("location") or {}).get("name"),
                j.get("first_published") or j.get("updated_at")) for j in data.get("jobs", [])]


def read_lever(e):
    data = fetch("https://api.lever.co/v0/postings/%s?mode=json" % urllib.parse.quote(e["id"]))
    return [job(j.get("text"), j.get("hostedUrl"), (j.get("categories") or {}).get("location"),
                j.get("createdAt"), (j.get("categories") or {}).get("commitment")) for j in data]


def read_smartrecruiters(e):
    out, offset = [], 0
    while True:
        data = fetch("https://api.smartrecruiters.com/v1/companies/%s/postings?limit=100&offset=%d" % (
            urllib.parse.quote(e["id"]), offset))
        for j in data.get("content", []):
            loc = j.get("location") or {}
            out.append(job(j.get("name"), "https://jobs.smartrecruiters.com/%s/%s" % (e["id"], j.get("id")),
                           ", ".join(x for x in (loc.get("city"), loc.get("region")) if x),
                           j.get("releasedDate"), (j.get("typeOfEmployment") or {}).get("label")))
        offset += 100
        if offset >= data.get("totalFound", 0) or offset >= 500:
            return out


def read_workday(e):
    """URL like https://TENANT.wd5.myworkdayjobs.com/en-US/SITE"""
    u = urllib.parse.urlsplit(e["url"])
    tenant = u.netloc.split(".")[0]
    path = [p for p in u.path.split("/") if p]
    site = path[-1] if path else ""
    lang = path[0] if len(path) > 1 else ""
    if not site:
        raise Skip("the Workday address needs the site name at the end, like …myworkdayjobs.com/en-US/Careers")
    api = "https://%s/wday/cxs/%s/%s/jobs" % (u.netloc, tenant, site)
    out, offset = [], 0
    while offset < 400:
        data = fetch(api, {"appliedFacets": {}, "limit": 20, "offset": offset,
                           "searchText": e.get("search") or "Wilmington"})
        posts = data.get("jobPostings", [])
        for j in posts:
            out.append(job(j.get("title"), "https://%s%s/%s%s" % (u.netloc, "/" + lang if lang else "", site, j.get("externalPath", "")),
                           j.get("locationsText"), j.get("postedOn")))
        offset += 20
        if len(posts) < 20 or offset >= data.get("total", 0):
            break
    return out


def read_bamboohr(e):
    sub = e["id"]
    data = fetch("https://%s.bamboohr.com/careers/list" % urllib.parse.quote(sub))
    out = []
    for j in data.get("result", []):
        loc = j.get("location") or {}
        out.append(job(j.get("jobOpeningName"), "https://%s.bamboohr.com/careers/%s" % (sub, j.get("id")),
                       ", ".join(x for x in (loc.get("city"), loc.get("state")) if x),
                       "", j.get("employmentStatusLabel")))
    return out


def read_paylocity(e):
    """URL like https://recruiting.paylocity.com/Recruiting/Jobs/All/<company-guid>"""
    page = fetch(e["url"], as_json=False)
    m = re.search(r"window\.pageData\s*=\s*(\{.*?\});\s*</script>", page, re.S)
    if not m:
        raise Skip("couldn't find the job list on the Paylocity page")
    data = json.loads(m.group(1))
    out = []
    for j in data.get("Jobs", []):
        loc = j.get("JobLocation") or {}
        where = ", ".join(x for x in (loc.get("City"), loc.get("State")) if x) or j.get("LocationName")
        out.append(job(j.get("JobTitle"), "https://recruiting.paylocity.com/Recruiting/Jobs/Details/%s" % j.get("JobId"),
                       where, j.get("PublishedDate")))
    return out


def _jsonld_postings(page):
    found = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                kind = node.get("@type")
                if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                    found.append(node)
                stack.extend(v for k, v in node.items() if isinstance(v, (dict, list)) and k != "hiringOrganization")
            elif isinstance(node, list):
                stack.extend(node)
    return found


def _place(p):
    loc = p.get("jobLocation")
    loc = loc[0] if isinstance(loc, list) and loc else loc
    addr = (loc or {}).get("address") if isinstance(loc, dict) else None
    if isinstance(addr, dict):
        return ", ".join(x for x in (addr.get("addressLocality"), addr.get("addressRegion")) if x)
    return ""


def read_jsonld(e):
    """Any careers site whose job pages carry schema.org JobPosting data
    (the same data Google's job search reads). Reads the listing page, then
    up to 40 job pages linked from it on the same site."""
    start = e["url"]
    page = fetch(start, as_json=False)
    postings = [(p, p.get("url") or start) for p in _jsonld_postings(page)]
    if not postings:
        host = urllib.parse.urlsplit(start).netloc
        pattern = re.compile(e.get("link_pattern") or r"/(job|jobs|career|careers|position|opening)s?/", re.I)
        links = []
        for href in re.findall(r'href="([^"#]+)"', page):
            url = urllib.parse.urljoin(start, html.unescape(href))
            same_site = urllib.parse.urlsplit(url).netloc == host or e.get("link_pattern")
            if same_site and pattern.search(url) and url != start and url not in links:
                links.append(url)
        for url in links[:40]:
            try:
                for p in _jsonld_postings(fetch(url, as_json=False)):
                    postings.append((p, url))
            except Skip:
                continue
    out = []
    for p, url in postings:
        kind = p.get("employmentType")
        kind = ", ".join(kind) if isinstance(kind, list) else kind
        out.append(job(p.get("title"), p.get("url") or url, _place(p), p.get("datePosted"), (kind or "").replace("_", " ").title()))
    return out


def read_adp(e):
    """ADP Workforce Now public career center; id is the company's cid."""
    cid = e["id"]
    out, skip = [], 0
    while skip < 500:
        data = fetch("https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/"
                     "job-requisitions?cid=%s&$top=20&$skip=%d" % (urllib.parse.quote(cid), skip))
        reqs = data.get("jobRequisitions", [])
        for j in reqs:
            locs = j.get("requisitionLocations") or [{}]
            where = ""
            addr = (locs[0] or {}).get("address") or {}
            if addr.get("cityName"):
                where = "%s, %s" % (addr["cityName"], (addr.get("countrySubdivisionLevel1") or {}).get("codeValue", ""))
            out.append(job(j.get("requisitionTitle"),
                           "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid=%s&jobId=%s&lang=en_US" % (cid, j.get("itemID")),
                           where, j.get("postDate"), (j.get("workLevelCode") or {}).get("shortName")))
        skip += 20
        if not reqs or skip >= (data.get("meta") or {}).get("totalNumber", 0):
            return out
    return out


READERS = {
    "greenhouse": read_greenhouse, "lever": read_lever, "smartrecruiters": read_smartrecruiters,
    "workday": read_workday, "bamboohr": read_bamboohr, "paylocity": read_paylocity, "adp": read_adp, "jsonld": read_jsonld,
}


# ===================================================================== filtering

def in_area(location, places):
    loc = (location or "").lower()
    if not loc:
        return False
    if not any(p.lower() in loc for p in places):
        return False
    # "Wilmington" alone could be Delaware or elsewhere: when a state is named, it must be NC.
    states = re.findall(r"\b([A-Z]{2})\b", location or "")
    if states and "NC" not in states:
        return False
    if re.search(r"delaware|ohio|massachusetts|california|illinois|vermont", loc):
        return False
    return True


def matches(title, include, exclude):
    t = (title or "").lower()
    if include and not any(k.lower() in t for k in include):
        return False
    return not any(k.lower() in t for k in exclude)


def job_id(employer, j):
    return re.sub(r"[^a-z0-9]+", "-", (employer + " " + j["url"]).lower())[-120:]


# ===================================================================== main

def collect(only=None):
    cfg = json.loads(SOURCES.read_text(encoding="utf-8"))
    previous = {}
    if OUT.exists():
        for j in json.loads(OUT.read_text(encoding="utf-8")).get("jobs", []):
            previous.setdefault(j["employer"], []).append(j)

    places = cfg.get("places") or ["Wilmington"]
    max_age = int(cfg.get("max_age_days") or 45)
    oldest = (NOW - dt.timedelta(days=max_age)).date().isoformat()
    jobs, report = [], []

    for e in cfg.get("employers", []):
        name = e.get("name", "?")
        if only and name != only:
            jobs.extend(previous.get(name, []))
            continue
        if not e.get("enabled", True):
            report.append({"employer": name, "status": "off", "count": 0, "note": "Turned off in Job sources."})
            continue
        reader = READERS.get(e.get("platform"))
        if not reader:
            report.append({"employer": name, "status": "error", "count": 0, "note": "Unknown platform %r." % e.get("platform")})
            continue
        try:
            found = reader(e)
        except Skip as why:
            kept = [j for j in previous.get(name, []) if not j.get("posted") or j["posted"] >= oldest]
            jobs.extend(kept)
            report.append({"employer": name, "status": "skipped", "count": len(kept),
                           "note": "Not read today: %s. Kept %d jobs from the last good read." % (why, len(kept))})
            print("  skip  %-40s %s" % (name, why))
            continue
        except Exception as why:  # a site changed shape: report it, don't stop the others
            kept = previous.get(name, [])
            jobs.extend(kept)
            report.append({"employer": name, "status": "error", "count": len(kept), "note": "Reader failed: %s" % why})
            print("  error %-40s %s" % (name, why))
            continue

        include = e.get("keywords") or cfg.get("keywords") or []
        exclude = (cfg.get("exclude_keywords") or []) + (e.get("exclude_keywords") or [])
        local_only = e.get("all_local", False)
        kept = []
        seen = set()
        for j in found:
            if not j["title"] or not j["url"] or j["url"] in seen:
                continue
            if not local_only and not in_area(j["location"], places):
                continue
            if not matches(j["title"], include, exclude):
                continue
            if j["posted"] and j["posted"] < oldest:
                continue
            seen.add(j["url"])
            j.update(employer=e.get("display_name") or name, source=e.get("platform"))
            j["id"] = job_id(name, j)
            kept.append(j)
        jobs.extend(kept)
        report.append({"employer": name, "status": "ok", "count": len(kept),
                       "note": "Read %d listings, %d in the area and matching." % (len(found), len(kept))})
        print("  ok    %-40s %3d of %d" % (name, len(kept), len(found)))

    jobs.sort(key=lambda j: (j.get("posted") or "0000", j["title"]), reverse=True)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"updated": NOW.isoformat(timespec="minutes"), "jobs": jobs, "report": report},
                              indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Wrote %d jobs from %d employers to %s" % (len(jobs), len({j['employer'] for j in jobs}), OUT.relative_to(ROOT)))


if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    collect(only)

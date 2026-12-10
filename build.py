#!/usr/bin/env python3
"""Build the tourism hub.

Everything staff edit in /admin is saved as a JSON file under content/.
This script reads those files and writes a finished static site to public/:
plain HTML that search engines and AI crawlers can read without running
JavaScript. Vercel runs it on every save. Standard library only:

    python3 build.py

content/settings.json   site name, navigation, footer, contact details
content/pages/*.json    one file per page; each page is a list of blocks
content/news|jobs|research|team|events/*.json   one file per item
"""

import datetime as dt
import json
import math
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qs

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
OUT = ROOT / "public"
TODAY = dt.date.today().isoformat()
VERSION = dt.datetime.now().strftime("%Y%m%d%H%M%S")  # busts browser caches after each build


class BuildError(Exception):
    pass


# =================================================================== text

def esc(value):
    s = "" if value is None else str(value)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def attr(value):
    return esc(value).replace('"', "&quot;")


SAFE_URL = re.compile(r"^(https?://|mailto:|tel:|#|/)", re.I)


def safe_url(url):
    url = (url or "").strip()
    return url if SAFE_URL.match(url) else ""


def link_attrs(url):
    """External links open in a new tab."""
    if url.lower().startswith("http"):
        return ' target="_blank" rel="noopener"'
    return ""


IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def inline(text):
    s = esc(text)

    def img(m):
        src = safe_url(m.group(2))
        return '<img src="%s" alt="%s" loading="lazy">' % (attr(src), m.group(1)) if src else ""

    def link(m):
        href = safe_url(m.group(2))
        if not href:
            return m.group(1)
        return '<a href="%s"%s>%s</a>' % (attr(href), link_attrs(href), m.group(1))

    s = IMG.sub(img, s)
    s = LINK.sub(link, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])[*_](?!\s)(.+?)(?<!\s)[*_](?![*\w])", r"<em>\1</em>", s)
    return s


def markdown(text):
    """Enough Markdown for what the editor produces: paragraphs, headings,
    bulleted and numbered lists, quotes, links, images, bold and italic."""
    out, para, items, list_tag, quote_lines = [], [], [], None, []

    def flush():
        nonlocal para, items, list_tag, quote_lines
        if para:
            out.append("<p>%s</p>" % inline(" ".join(para)))
        if items:
            out.append("<%s>%s</%s>" % (list_tag, "".join("<li>%s</li>" % inline(i) for i in items), list_tag))
        if quote_lines:
            out.append("<blockquote><p>%s</p></blockquote>" % inline(" ".join(quote_lines)))
        para, items, list_tag, quote_lines = [], [], None, []

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        bullet = re.match(r"^[-*+]\s+(.*)$", line)
        number = re.match(r"^\d+[.)]\s+(.*)$", line)
        if not line:
            flush()
        elif heading:
            flush()
            level = min(len(heading.group(1)) + 2, 5)
            out.append("<h%d>%s</h%d>" % (level, inline(heading.group(2)), level))
        elif bullet or number:
            tag = "ul" if bullet else "ol"
            if para or quote_lines or (list_tag and list_tag != tag):
                flush()
            list_tag = tag
            items.append((bullet or number).group(1))
        elif line.startswith(">"):
            if para or items:
                flush()
            quote_lines.append(line.lstrip("> ").strip())
        elif items:
            items[-1] += " " + line
        else:
            if quote_lines:
                flush()
            para.append(line)
    flush()
    return "\n".join(out)


def plain(text, limit=None):
    s = IMG.sub("", text or "")
    s = LINK.sub(r"\1", s)
    s = re.sub(r"[*_#>`]", "", s)
    s = " ".join(s.split())
    if limit and len(s) > limit:
        s = s[: limit - 1].rsplit(" ", 1)[0] + "…"
    return s


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s or "section"


def nice_date(iso):
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return esc(iso)
    return "%s %d, %d" % (d.strftime("%B"), d.day, d.year)


def short_date(iso):
    try:
        d = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return ("", "")
    return (d.strftime("%b"), str(d.day))


def sample_badge(item):
    return ' <span class="sample-badge" title="Placeholder content. Replace it in the site editor.">Sample</span>' if item.get("sample") else ""


# =================================================================== content

def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise BuildError("%s is not valid JSON: %s" % (path.relative_to(ROOT), e))


def load_folder(name):
    items = []
    for path in sorted((CONTENT / name).glob("*.json")):
        item = read_json(path)
        item["_slug"] = path.stem
        items.append(item)
    return items


def load():
    data = {
        "settings": read_json(CONTENT / "settings.json"),
        "pages": {p["_slug"]: p for p in load_folder("pages")},
        "news": sorted(load_folder("news"), key=lambda i: str(i.get("date", "")), reverse=True),
        "jobs": sorted(load_folder("jobs"), key=lambda i: str(i.get("posted", "")), reverse=True),
        "research": sorted(load_folder("research"), key=lambda i: str(i.get("date", "")), reverse=True),
        "team": sorted(load_folder("team"), key=lambda i: (int(i.get("order") or 99), i.get("name", ""))),
        "events": sorted(load_folder("events"), key=lambda i: str(i.get("date", ""))),
        "collected": load_collected(),
    }
    if "home" not in data["pages"]:
        raise BuildError("content/pages/home.json is missing; the site needs a home page")
    return data


def load_collected():
    """Jobs gathered daily from employers' own career sites by scripts/collect_jobs.py."""
    path = ROOT / "data" / "collected-jobs.json"
    if not path.exists():
        return {"updated": "", "jobs": []}
    data = read_json(path)
    for j in data.get("jobs", []):
        j["collected"] = True
        j["job_type"] = normalize_job_type(j.get("job_type"))
    return data


def normalize_job_type(value):
    v = (value or "").lower()
    for word, label in (("intern", "Internship"), ("season", "Seasonal"), ("temp", "Seasonal"),
                        ("part", "Part-time"), ("full", "Full-time")):
        if word in v:
            return label
    return ""


def page_url(slug):
    return "/" if slug == "home" else "/%s/" % slug


# =================================================================== blocks

def section(block, inner, extra_class=""):
    """Wrap a block; a heading gives it an anchor for the 'On this page' menu."""
    heading = block.get("heading")
    anchor = ' id="%s"' % slugify(heading) if heading else ""
    head = ""
    if heading:
        head += "<h2>%s</h2>" % esc(heading)
    if block.get("intro"):
        head += '<div class="block-intro">%s</div>' % markdown(block["intro"])
    tone = " tone-%s" % block["background"] if block.get("background") in ("sand", "navy") else ""
    return '<section class="block %s%s%s"%s><div class="wrap">%s%s</div></section>' % (
        "block-" + block.get("type", "text"), extra_class, tone, anchor, head, inner)


def button(label, url, style="primary"):
    url = safe_url(url)
    if not label or not url:
        return ""
    return '<a class="btn btn-%s" href="%s"%s>%s</a>' % (style, attr(url), link_attrs(url), esc(label))


def b_text(b, d):
    return section(b, '<div class="prose">%s</div>' % markdown(b.get("body")))


def b_hero_stat(b, d):
    html = '<div class="hero-stat">'
    if b.get("eyebrow"):
        html += '<p class="eyebrow">%s</p>' % esc(b["eyebrow"])
    html += '<p class="hero-figure">%s%s</p>' % (esc(b.get("value")), sample_badge(b))
    html += '<p class="hero-label">%s</p>' % esc(b.get("label"))
    if b.get("source"):
        html += '<p class="source">Source: %s</p>' % inline(b["source"])
    if b.get("body"):
        html += '<div class="hero-body">%s</div>' % markdown(b["body"])
    btns = button(b.get("button_label"), b.get("button_url")) + button(
        b.get("second_button_label"), b.get("second_button_url"), "ghost")
    if btns:
        html += '<div class="btn-row">%s</div>' % btns
    html += "</div>"
    return '<section class="block block-hero_stat"><div class="wrap">%s</div></section>' % html


def b_audiences(b, d):
    cards = ""
    for a in b.get("items") or []:
        url = safe_url(a.get("url")) or "#"
        cards += '<a class="audience" href="%s"><span class="audience-label">%s</span><span class="audience-desc">%s</span><span class="arrow" aria-hidden="true">→</span></a>' % (
            attr(url), esc(a.get("label")), esc(a.get("description")))
    return section(b, '<div class="audience-grid">%s</div>' % cards)


def b_cards(b, d):
    cards = ""
    for c in b.get("cards") or []:
        link = ""
        if safe_url(c.get("link_url")) and c.get("link_label"):
            link = '<a class="card-link" href="%s"%s>%s →</a>' % (
                attr(safe_url(c["link_url"])), link_attrs(c["link_url"]), esc(c["link_label"]))
        cards += '<div class="card"><h3>%s</h3><div class="prose">%s</div>%s</div>' % (
            esc(c.get("title")), markdown(c.get("body")), link)
    return section(b, '<div class="card-grid">%s</div>' % cards)


TONE = {"positive": ("good", "▲"), "negative": ("bad", "▼"), "neutral": ("flat", "●")}


def stat_tiles(stats):
    tiles = ""
    for s in stats or []:
        delta = ""
        if s.get("delta"):
            cls, icon = TONE.get(s.get("delta_tone") or "neutral", TONE["neutral"])
            delta = '<p class="stat-delta %s"><span aria-hidden="true">%s</span> %s</p>' % (cls, icon, esc(s["delta"]))
        note = '<p class="stat-note">%s</p>' % inline(s["note"]) if s.get("note") else ""
        tiles += '<div class="stat"><p class="stat-label">%s</p><p class="stat-value">%s</p>%s%s%s</div>' % (
            esc(s.get("label")), esc(s.get("value")), sample_badge(s).strip(), delta, note)
    return '<div class="stat-grid">%s</div>' % tiles


def b_stats(b, d):
    inner = stat_tiles(b.get("stats"))
    if b.get("source"):
        inner += '<p class="source">Source: %s</p>' % inline(b["source"])
    return section(b, inner)


def nice_max(v):
    if v <= 0:
        return 1
    mag = 10 ** math.floor(math.log10(v))
    for step in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if step * mag >= v:
            return step * mag
    return 10 * mag


def fmt_num(v, prefix="", suffix=""):
    if abs(v) >= 1e9:
        s = "%.1fB" % (v / 1e9)
    elif abs(v) >= 1e6:
        s = "%.1fM" % (v / 1e6)
    elif abs(v) >= 1e4:
        s = "%.0fK" % (v / 1e3)
    elif v == int(v):
        s = "{:,}".format(int(v))
    else:
        s = "{:,.1f}".format(v)
    return "%s%s%s" % (prefix, s.replace(".0B", "B").replace(".0M", "M"), suffix)


def bar_path(x, y, w, h, r=4):
    """A bar with rounded top corners and a square base."""
    r = min(r, w / 2, h)
    return "M%.1f,%.1f V%.1f Q%.1f,%.1f %.1f,%.1f H%.1f Q%.1f,%.1f %.1f,%.1f V%.1f Z" % (
        x, y + h, y + r, x, y, x + r, y, x + w - r, x + w, y, x + w, y + r, y + h)


def b_chart(b, d):
    points = []
    for p in b.get("points") or []:
        try:
            points.append((str(p.get("label", "")), float(p.get("value"))))
        except (TypeError, ValueError):
            continue
    if not points:
        return section(b, '<p class="empty">No data yet.</p>')
    pre, suf = b.get("prefix") or "", b.get("suffix") or ""
    W, H, left, right, top, bottom = 720, 300, 56, 12, 16, 32
    pw, ph = W - left - right, H - top - bottom
    vmax = nice_max(max(v for _, v in points))
    col = pw / len(points)
    gap = max(2, col * 0.28)
    bw = col - gap

    grid = ""
    for i in range(5):
        val = vmax * i / 4
        y = top + ph - ph * i / 4
        grid += '<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" class="%s"/>' % (
            left, W - right, y, y, "axis" if i == 0 else "grid")
        grid += '<text x="%d" y="%.1f" class="tick" text-anchor="end">%s</text>' % (left - 8, y + 4, esc(fmt_num(val, pre, suf)))

    hi = max(range(len(points)), key=lambda i: points[i][1])
    bars, every = "", max(1, math.ceil(len(points) / 12))
    for i, (label, v) in enumerate(points):
        x = left + i * col + gap / 2
        h = ph * v / vmax
        y = top + ph - h
        tip = "%s: %s" % (label, fmt_num(v, pre, suf))
        bars += '<g class="bar" tabindex="0" data-tip="%s" aria-label="%s">' % (attr(tip), attr(tip))
        bars += '<rect class="hit" x="%.1f" y="%d" width="%.1f" height="%d"/>' % (left + i * col, top, col, ph)
        if h > 0:
            bars += '<path class="fill" d="%s"/>' % bar_path(x, y, bw, h)
        if i in (hi, len(points) - 1):  # label only the peak and the latest
            bars += '<text class="val" x="%.1f" y="%.1f" text-anchor="middle">%s</text>' % (
                x + bw / 2, y - 6, esc(fmt_num(v, pre, suf)))
        if i % every == 0:
            bars += '<text class="tick" x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x + bw / 2, H - 10, esc(label))
        bars += "</g>"

    summary = "%s. %s" % (b.get("heading") or "Chart", "; ".join("%s %s" % (l, fmt_num(v, pre, suf)) for l, v in points))
    rows = "".join("<tr><th scope=\"row\">%s</th><td>%s</td></tr>" % (esc(l), esc(fmt_num(v, pre, suf))) for l, v in points)
    caption = ""
    if b.get("caption") or b.get("sample"):
        caption = '<p class="chart-caption">%s%s</p>' % (inline(b.get("caption") or ""), sample_badge(b))
    if b.get("source"):
        caption += '<p class="source">Source: %s</p>' % inline(b["source"])
    inner = (
        '<figure class="chart"><div class="chart-box">'
        '<svg viewBox="0 0 %d %d" role="img" aria-label="%s">%s%s</svg>'
        '<div class="chart-tip" hidden></div></div>%s'
        '<details class="chart-table"><summary>Show as table</summary>'
        '<table><thead><tr><th scope="col">Period</th><th scope="col">Value</th></tr></thead><tbody>%s</tbody></table>'
        "</details></figure>" % (W, H, attr(summary), grid, bars, caption, rows)
    )
    return section(b, inner)


def b_faq(b, d):
    items = "".join(
        '<details class="faq"><summary>%s</summary><div class="prose">%s</div></details>' % (
            esc(i.get("question")), markdown(i.get("answer")))
        for i in b.get("items") or [])
    return section(b, items)


def b_cta(b, d):
    inner = '<div class="cta-box"><div><h2>%s</h2><div class="prose">%s</div></div><div class="btn-row">%s%s</div></div>' % (
        esc(b.get("heading")), markdown(b.get("body")),
        button(b.get("button_label"), b.get("button_url")),
        button(b.get("second_button_label"), b.get("second_button_url"), "ghost"))
    return '<section class="block block-cta"><div class="wrap">%s</div></section>' % inner


def form_embed_url(url):
    """Microsoft and Google forms can be shown in the page instead of linked."""
    host = urlparse(url).netloc.lower()
    if "forms.office.com" in host or "forms.microsoft.com" in host:
        return url + ("&" if "?" in url else "?") + "embed=true"
    if "docs.google.com" in host and "/forms/" in url:
        return url.split("?")[0].rsplit("/", 1)[0] + "/viewform?embedded=true"
    return ""


def b_form(b, d):
    url = safe_url(b.get("form_url"))
    body = '<div class="prose">%s</div>' % markdown(b.get("body"))
    if not url:
        inner = body + '<p class="placeholder-note">This form isn\'t connected yet. Paste a Microsoft Forms or Google Forms link into this block in the site editor.</p>'
    elif b.get("embed") and form_embed_url(url):
        inner = body + '<iframe class="form-frame" src="%s" title="%s" loading="lazy"></iframe>' % (
            attr(form_embed_url(url)), attr(b.get("heading") or "Form"))
    else:
        inner = body + '<div class="btn-row">%s</div>' % button(b.get("button_label") or "Open the form", url)
    return section(b, '<div class="form-block">%s</div>' % inner)


def b_downloads(b, d):
    rows = ""
    for f in b.get("files") or []:
        url = safe_url(f.get("file") or f.get("url"))
        ext = (f.get("format") or (url.rsplit(".", 1)[-1].upper() if "." in url[-6:] else "Link"))
        title = esc(f.get("title"))
        if url:
            title = '<a href="%s"%s>%s</a>' % (attr(url), link_attrs(url), title)
        rows += '<li class="download"><span class="fmt">%s</span><div><p class="dl-title">%s%s</p><p class="dl-desc">%s</p></div></li>' % (
            esc(ext), title, sample_badge(f), inline(f.get("description") or ""))
    return section(b, '<ul class="download-list">%s</ul>' % rows)


def video_embed(url):
    u = urlparse(url or "")
    host = u.netloc.lower().replace("www.", "")
    vid = ""
    if host == "youtu.be":
        vid = u.path.strip("/")
    elif host.endswith("youtube.com"):
        vid = parse_qs(u.query).get("v", [""])[0] or (u.path.split("/")[-1] if "/embed/" in u.path or "/shorts/" in u.path else "")
    if vid:
        return "https://www.youtube-nocookie.com/embed/%s" % quote(vid)
    if host.endswith("vimeo.com") and u.path.strip("/").split("/")[-1].isdigit():
        return "https://player.vimeo.com/video/%s" % u.path.strip("/").split("/")[-1]
    return ""


def b_video(b, d):
    embed = video_embed(b.get("url"))
    if embed:
        inner = '<div class="video"><iframe src="%s" title="%s" loading="lazy" allow="encrypted-media; picture-in-picture" allowfullscreen></iframe></div>' % (
            attr(embed), attr(b.get("heading") or "Video"))
    else:
        inner = '<div class="video video-empty"><p>Video coming soon. Paste a YouTube or Vimeo link into this block in the site editor.</p></div>'
    if b.get("caption"):
        inner += '<p class="chart-caption">%s</p>' % inline(b["caption"])
    return section(b, inner)


def b_featured(b, d):
    pool = [n for n in d["news"] if n.get("featured")] or d["news"]
    if not pool:
        return ""
    n = pool[0]
    inner = '<a class="featured" href="/news/%s/"><p class="meta">%s · %s</p><h3>%s%s</h3><p>%s</p><span class="card-link">Read the story →</span></a>' % (
        attr(n["_slug"]), esc(n.get("category") or "Story"), nice_date(n.get("date")),
        esc(n.get("title")), sample_badge(n), esc(n.get("summary") or plain(n.get("body"), 220)))
    return section(b, inner)


def b_newsletter(b, d):
    url = safe_url(b.get("form_url") or d["settings"].get("newsletter_url"))
    btn = button(b.get("button_label") or "Sign up", url) if url else \
        '<p class="placeholder-note">Add your newsletter signup link in Site settings.</p>'
    inner = '<div class="newsletter"><div><h2>%s</h2><div class="prose">%s</div></div><div class="btn-row">%s</div></div>' % (
        esc(b.get("heading") or "Get the industry newsletter"), markdown(b.get("body")), btn)
    return '<section class="block block-newsletter"><div class="wrap">%s</div></section>' % inner


# ---- collection lists --------------------------------------------------

def filter_bar(categories):
    if len(categories) < 2:
        return ""
    chips = '<button type="button" class="chip" aria-pressed="true" data-filter="">All</button>'
    chips += "".join('<button type="button" class="chip" aria-pressed="false" data-filter="%s">%s</button>' % (
        attr(c), esc(c)) for c in categories)
    return '<div class="filter-bar" role="group" aria-label="Filter by category">%s</div>' % chips


def list_news(items, b):
    cards = "".join(
        '<a class="news-card" href="/news/%s/" data-category="%s"><p class="meta">%s · %s</p><h3>%s%s</h3><p>%s</p></a>' % (
            attr(n["_slug"]), attr(n.get("category")), esc(n.get("category") or "News"), nice_date(n.get("date")),
            esc(n.get("title")), sample_badge(n), esc(n.get("summary") or plain(n.get("body"), 180)))
        for n in items)
    return '<div class="news-grid filterable">%s</div>' % cards


def list_jobs(items, b):
    rows = ""
    for j in items:
        if j.get("collected"):
            facts = " · ".join(esc(x) for x in (j.get("employer"), j.get("location"), j.get("job_type")) if x)
            posted = "Posted %s" % nice_date(j["posted"]) if j.get("posted") else "On the employer's site"
            rows += '<div class="job job-ext" data-category="%s"><a class="job-link" href="%s" target="_blank" rel="noopener"><span class="job-title">%s <span class="ext" aria-label="(opens the employer\'s website)">↗</span></span><span class="job-facts">%s</span><span class="job-posted">%s</span></a></div>' % (
                attr(j.get("job_type")), attr(safe_url(j.get("url"))), esc(j.get("title")), facts, posted)
            continue
        facts = " · ".join(esc(x) for x in (j.get("employer"), j.get("location"), j.get("job_type"), j.get("pay")) if x)
        apply = button("Apply", j.get("apply_url"))
        rows += '<details class="job" data-category="%s" data-expires="%s"><summary><span class="job-title">%s%s</span><span class="job-facts">%s</span><span class="job-posted">Posted %s</span></summary><div class="prose">%s</div><div class="btn-row">%s</div></details>' % (
            attr(j.get("job_type")), attr(j.get("expires") or ""), esc(j.get("title")), sample_badge(j), facts,
            nice_date(j.get("posted")), markdown(j.get("description")), apply)
    return '<div class="job-list filterable">%s<p class="empty" hidden>No open positions right now. Check back soon.</p></div>' % rows


def list_research(items, b):
    cards = ""
    for r in items:
        url = safe_url(r.get("file") or r.get("url"))
        link = '<a class="card-link" href="%s"%s>%s →</a>' % (attr(url), link_attrs(url), "Download" if r.get("file") else "View") if url else ""
        cards += '<div class="card research" data-category="%s"><p class="meta">%s · %s</p><h3>%s%s</h3><p>%s</p>%s</div>' % (
            attr(r.get("category")), esc(r.get("category")), esc(str(r.get("date", ""))[:4]),
            esc(r.get("title")), sample_badge(r), esc(r.get("summary")), link)
    return '<div class="card-grid filterable">%s</div>' % cards


def list_team(items, b):
    cards = ""
    for t in items:
        photo = safe_url(t.get("photo"))
        initials = "".join(w[0] for w in (t.get("name") or "?").split()[:2]).upper()
        pic = '<img src="%s" alt="" loading="lazy">' % attr(photo) if photo else '<span aria-hidden="true">%s</span>' % esc(initials)
        email = '<a href="mailto:%s">%s</a>' % (attr(t["email"]), esc(t["email"])) if t.get("email") else ""
        cards += '<div class="person" data-category="%s"><div class="avatar">%s</div><div><p class="person-name">%s%s</p><p class="person-role">%s</p>%s</div></div>' % (
            attr(t.get("group")), pic, esc(t.get("name")), sample_badge(t), esc(t.get("role")), email)
    return '<div class="people-grid filterable">%s</div>' % cards


def list_events(items, b):
    rows = ""
    for e in items:
        mon, day = short_date(e.get("date"))
        url = safe_url(e.get("url"))
        title = esc(e.get("title"))
        if url:
            title = '<a href="%s"%s>%s</a>' % (attr(url), link_attrs(url), title)
        when = nice_date(e.get("date")) + (" – " + nice_date(e["end_date"]) if e.get("end_date") else "")
        rows += '<li class="event" data-category="%s" data-date="%s"><div class="date-badge"><span>%s</span><strong>%s</strong></div><div><p class="event-title">%s%s</p><p class="meta">%s%s</p><p>%s</p></div></li>' % (
            attr(e.get("category")), attr(e.get("end_date") or e.get("date") or ""), esc(mon), esc(day), title, sample_badge(e),
            when, (" · " + esc(e["location"])) if e.get("location") else "", inline(e.get("description") or ""))
    return '<ul class="event-list filterable">%s<li class="empty" hidden>No upcoming events listed yet.</li></ul>' % rows


LISTS = {"news": list_news, "jobs": list_jobs, "research": list_research, "team": list_team, "events": list_events}
CATEGORY_KEY = {"news": "category", "jobs": "job_type", "research": "category", "team": "group", "events": "category"}


def b_list(b, d):
    source = b.get("source")
    if source not in LISTS:
        return ""
    items = d[source]
    if b.get("category"):
        items = [i for i in items if (i.get(CATEGORY_KEY[source]) or "") == b["category"]]
    if source == "jobs":
        items = [j for j in items if not j.get("expires") or str(j["expires"]) >= TODAY]
        if b.get("include_collected", True):
            collected = [j for j in d["collected"].get("jobs", []) if safe_url(j.get("url"))]
            if b.get("category"):
                collected = [j for j in collected if j.get("job_type") == b["category"]]
            items = sorted(items + collected, key=lambda j: str(j.get("posted") or ""), reverse=True)
    if source == "events":
        items = [e for e in items if str(e.get("end_date") or e.get("date") or "") >= TODAY]
    if b.get("limit"):
        items = items[: int(b["limit"])]
    inner = ""
    if b.get("show_filters"):
        cats = []
        for i in items:
            c = i.get(CATEGORY_KEY[source])
            if c and c not in cats:
                cats.append(c)
        inner += filter_bar(cats)
    if not items and source not in ("jobs", "events"):
        inner += '<p class="empty">Nothing here yet.</p>'
    else:
        inner += LISTS[source](items, b)
    if source == "jobs" and any(i.get("collected") for i in items):
        updated = d["collected"].get("updated", "")[:10]
        inner += '<p class="source">Jobs marked ↗ come straight from local employers\' own websites and open there. Updated daily%s.</p>' % (
            ", last on " + nice_date(updated) if updated else "")
    if b.get("link_label") and safe_url(b.get("link_url")):
        inner += '<p class="more"><a class="card-link" href="%s">%s →</a></p>' % (attr(safe_url(b["link_url"])), esc(b["link_label"]))
    return section(b, inner)


BLOCKS = {
    "text": b_text, "hero_stat": b_hero_stat, "audiences": b_audiences, "cards": b_cards,
    "stats": b_stats, "chart": b_chart, "faq": b_faq, "cta": b_cta, "form": b_form,
    "downloads": b_downloads, "video": b_video, "featured": b_featured,
    "newsletter": b_newsletter, "list": b_list,
}


# =================================================================== layout

def shell(d, title, description, path, body, current=""):
    s = d["settings"]
    site = s.get("site_name") or "Tourism hub"
    full_title = site if path == "/" else "%s | %s" % (title, site)
    base = (s.get("site_url") or "").rstrip("/")
    nav = ""
    for item in s.get("nav") or []:
        url = safe_url(item.get("url"))
        here = ' aria-current="page"' if url and url == current else ""
        nav += '<li><a href="%s"%s>%s</a></li>' % (attr(url), here, esc(item.get("label")))
    visitor = ""
    if safe_url(s.get("visitor_site_url")):
        visitor = '<a class="visitor-link" href="%s" target="_blank" rel="noopener">%s ↗</a>' % (
            attr(s["visitor_site_url"]), esc(s.get("visitor_site_label") or "Plan a visit"))

    footer_links = "".join('<li><a href="%s"%s>%s</a></li>' % (
        attr(safe_url(i.get("url"))), link_attrs(i.get("url") or ""), esc(i.get("label"))) for i in s.get("footer_links") or [])
    social = "".join('<li><a href="%s" target="_blank" rel="noopener">%s</a></li>' % (
        attr(safe_url(i.get("url"))), esc(i.get("label"))) for i in s.get("social") or [] if safe_url(i.get("url")))
    contact = ""
    if s.get("email"):
        contact += '<p><a href="mailto:%s">%s</a></p>' % (attr(s["email"]), esc(s["email"]))
    if s.get("phone"):
        contact += '<p><a href="tel:%s">%s</a></p>' % (attr(re.sub(r"[^\d+]", "", s["phone"])), esc(s["phone"]))
    if s.get("address"):
        contact += "<p>%s</p>" % esc(s["address"]).replace("\n", "<br>")

    canonical = '<link rel="canonical" href="%s%s">' % (attr(base), attr(path)) if base else ""
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<meta name="description" content="{desc}">
{canonical}
<meta property="og:type" content="website">
<meta property="og:site_name" content="{site}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<link rel="stylesheet" href="/assets/site.css?v={ver}">
<script src="/assets/site.js?v={ver}" defer></script>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
  <div class="wrap header-row">
    <a class="brand" href="/"><img class="brand-logo" src="/assets/cvb-logo.svg" alt="{org}: {site} home" width="155" height="48"></a>
    <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="site-nav">Menu</button>
    <nav id="site-nav" class="site-nav" aria-label="Main">
      <ul>{nav}</ul>
      <div class="nav-tools">
        <a class="search-link" href="/search/">Search</a>
        {visitor}
      </div>
    </nav>
  </div>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
  <div class="wrap footer-grid">
    <div>
      <p class="brand-name">{site}</p>
      <p>{about}</p>
      {contact}
    </div>
    <div>
      <p class="footer-head">Explore</p>
      <ul>{footer_links}</ul>
    </div>
    <div>
      <p class="footer-head">Follow</p>
      <ul>{social}</ul>
      <p class="footer-head">Language</p>
      <p><a class="translate-link" href="https://translate.google.com/translate?sl=en&amp;tl=es&amp;u={self_url}" target="_blank" rel="noopener">Ver en español</a> · <a class="translate-link" data-any-language href="https://translate.google.com/translate?sl=en&amp;u={self_url}" target="_blank" rel="noopener">Other languages</a></p>
    </div>
  </div>
  <div class="wrap footer-base">
    <p>© {year} {org}</p>
    <p>{visitor}</p>
  </div>
</footer>
</body>
</html>
""".format(
        title=attr(full_title), desc=attr(description), canonical=canonical, site=esc(site),
        org=esc(s.get("org_name")), nav=nav, visitor=visitor, body=body, about=esc(s.get("footer_about")),
        contact=contact, footer_links=footer_links, social=social, year=dt.date.today().year,
        self_url=quote((base or "") + path, safe=""), ver=VERSION)


def render_page(slug, page, d):
    body = ""
    if slug != "home" or page.get("show_title"):
        body += '<section class="page-head"><div class="wrap"><p class="eyebrow">%s</p><h1>%s</h1><div class="lede">%s</div>' % (
            esc(page.get("eyebrow") or ""), esc(page.get("title")), markdown(page.get("intro")))
        anchors = [b["heading"] for b in page.get("blocks") or [] if b.get("heading") and b.get("type") not in ("cta", "newsletter")]
        if len(anchors) >= 3:
            body += '<nav class="on-this-page" aria-label="On this page"><p>On this page</p><ul>%s</ul></nav>' % "".join(
                '<li><a href="#%s">%s</a></li>' % (slugify(a), esc(a)) for a in anchors)
        body += "</div></section>"
    for b in page.get("blocks") or []:
        fn = BLOCKS.get(b.get("type"))
        if fn:
            body += fn(b, d)
    return body


def render_news(n, d):
    body = '<article class="article"><div class="wrap narrow"><p class="eyebrow"><a href="/news/">News &amp; Insights</a></p><h1>%s%s</h1><p class="meta">%s · %s</p>' % (
        esc(n.get("title")), sample_badge(n), esc(n.get("category") or "News"), nice_date(n.get("date")))
    img = safe_url(n.get("image"))
    if img:
        body += '<img class="article-image" src="%s" alt="%s">' % (attr(img), attr(n.get("image_alt") or ""))
    body += '<div class="prose">%s</div></div></article>' % markdown(n.get("body"))
    return body


def search_index(d):
    docs = []
    for slug, p in d["pages"].items():
        text = " ".join(plain(b.get(k) or "") for b in p.get("blocks") or [] for k in ("heading", "intro", "body"))
        text += " " + " ".join(plain((c.get("title") or "") + " " + (c.get("body") or "")) for b in p.get("blocks") or [] for c in b.get("cards") or [])
        docs.append({"t": p.get("title"), "u": page_url(slug), "k": "Page", "x": (plain(p.get("intro")) + " " + text)[:4000]})
    for n in d["news"]:
        docs.append({"t": n.get("title"), "u": "/news/%s/" % n["_slug"], "k": n.get("category") or "News", "x": plain(n.get("summary")) + " " + plain(n.get("body"))[:3000]})
    for r in d["research"]:
        docs.append({"t": r.get("title"), "u": safe_url(r.get("file") or r.get("url")) or "/research/", "k": "Research", "x": plain(r.get("summary"))})
    for j in d["jobs"]:
        if not j.get("expires") or str(j["expires"]) >= TODAY:
            docs.append({"t": "%s, %s" % (j.get("title"), j.get("employer")), "u": "/careers/#job-board", "k": "Job", "x": plain(j.get("description"))[:1000]})
    for j in d["collected"].get("jobs", []):
        if safe_url(j.get("url")):
            docs.append({"t": "%s, %s" % (j.get("title"), j.get("employer")), "u": j["url"], "k": "Job", "x": "%s %s" % (j.get("location", ""), j.get("job_type", ""))})
    return json.dumps(docs, ensure_ascii=False)


def write(path, html):
    target = OUT / path.strip("/") / "index.html" if path != "/" else OUT / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")


def configure_editor(settings):
    """Point the /admin editor at this site's GitHub repo and sign-in address.

    On Vercel both come from the build environment, so nothing needs editing
    by hand: the repo is the one Vercel deploys from, and sign-in runs through
    this site's own /api/auth.
    """
    import os
    path = OUT / "admin" / "config.yml"
    text = path.read_text(encoding="utf-8")
    owner, slug = os.environ.get("VERCEL_GIT_REPO_OWNER"), os.environ.get("VERCEL_GIT_REPO_SLUG")
    if owner and slug:
        text = re.sub(r"(?m)^(  repo:).*$", r"\1 %s/%s" % (owner, slug), text)
    host = (settings.get("site_url") or "").rstrip("/") or (
        "https://" + os.environ["VERCEL_PROJECT_PRODUCTION_URL"] if os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") else "")
    if host:
        text = text.replace("  name: github\n", "  name: github\n  base_url: %s\n" % host, 1)
    path.write_text(text, encoding="utf-8")


def build():
    d = load()
    s = d["settings"]
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()

    urls = []
    for slug, page in d["pages"].items():
        url = page_url(slug)
        desc = page.get("description") or plain(page.get("intro"), 155) or s.get("footer_about", "")
        write(url, shell(d, page.get("title"), desc, url, render_page(slug, page, d), url))
        urls.append(url)

    for n in d["news"]:
        url = "/news/%s/" % n["_slug"]
        write(url, shell(d, n.get("title"), n.get("summary") or plain(n.get("body"), 155), url, render_news(n, d), "/news/"))
        urls.append(url)

    search_body = ('<section class="page-head"><div class="wrap"><h1>Search</h1>'
                   '<form class="search-form" role="search" action="/search/"><label class="sr-only" for="q">Search the site</label>'
                   '<input id="q" name="q" type="search" placeholder="Search pages, news, research and jobs" autocomplete="off">'
                   '<button class="btn btn-primary" type="submit">Search</button></form></div></section>'
                   '<section class="block"><div class="wrap"><p id="search-status" role="status"></p><ul id="search-results" class="search-results"></ul></div></section>')
    write("/search/", shell(d, "Search", "Search the site.", "/search/", search_body))
    (OUT / "search-index.json").write_text(search_index(d), encoding="utf-8")

    write("/404/", shell(d, "Page not found", "Page not found.", "/404/",
                         '<section class="page-head"><div class="wrap"><h1>We couldn\'t find that page</h1><div class="lede"><p>Try the <a href="/search/">search</a> or head back to the <a href="/">home page</a>.</p></div></div></section>'))
    shutil.move(str(OUT / "404" / "index.html"), str(OUT / "404.html"))
    (OUT / "404").rmdir()

    base = (s.get("site_url") or "").rstrip("/")
    if base:
        (OUT / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s</urlset>\n' % "".join(
                "  <url><loc>%s%s</loc></url>\n" % (esc(base), esc(u)) for u in urls), encoding="utf-8")
    (OUT / "robots.txt").write_text("User-agent: *\nDisallow: /admin/\n%s" % (
        "Sitemap: %s/sitemap.xml\n" % base if base else ""), encoding="utf-8")

    shutil.copytree(ROOT / "assets", OUT / "assets")
    shutil.copytree(ROOT / "admin", OUT / "admin")
    configure_editor(s)
    print("Built %d pages and %d news stories into public/" % (len(d["pages"]), len(d["news"])))


if __name__ == "__main__":
    try:
        build()
    except BuildError as e:
        print("BUILD FAILED: %s" % e, file=sys.stderr)
        sys.exit(1)

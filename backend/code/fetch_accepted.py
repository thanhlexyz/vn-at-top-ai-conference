import argparse
import collections
import gzip
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from common import (ACCEPTED, LAST_YEAR, RAW, WORK, YEARS, held, norm_title, presentation, token_key, virtual_track,
                    write_json, write_jsonl_gz)

USER_AGENT = "vn-conference-stats/1.0 (personal research script)"
VIRTUAL_SITE = {"iclr": "https://iclr.cc", "neurips": "https://neurips.cc", "icml": "https://icml.cc",
                "cvpr": "https://cvpr.thecvf.com", "iccv": "https://iccv.thecvf.com", "eccv": "https://eccv.ecva.net"}
CVPR2020_DAYS = ["2020-06-16", "2020-06-17", "2020-06-18"]
PRES_ORDER = {"": 0, "highlight": 1, "spotlight": 1, "oral": 2}


def fetch(url, name, refresh=False, headers=None):
    path = RAW / (name + ".gz")
    missing = RAW / (name + ".missing")
    if not refresh:
        if path.exists():
            return gzip.decompress(path.read_bytes())
        if missing.exists() and time.time() - missing.stat().st_mtime < 86400:
            return None
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"  downloading {url[:160]}", file=sys.stderr)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = r.read()
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            break
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                missing.write_text(f"{e.code} {url}\n")
                return None
            err = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = e
        time.sleep(3 * (attempt + 1))
    else:
        print(f"  warning: could not download {url}: {err}", file=sys.stderr)
        return None
    path.write_bytes(gzip.compress(data))
    missing.unlink(missing_ok=True)
    time.sleep(1)
    return data


def parse_virtual(venue, year, data):
    try:
        rows = json.loads(data).get("results", [])
    except (ValueError, AttributeError):
        return []
    has_source = sum(1 for r in rows if r.get("sourceurl")) > len(rows) / 2
    site = VIRTUAL_SITE[venue]
    papers = {}
    for r in rows:
        title = html.unescape(r.get("name") or "").strip()
        authors = [{"name": html.unescape(a.get("fullname") or "").strip(),
                    "aff": html.unescape(a.get("institution") or "").strip()}
                   for a in r.get("authors") or [] if (a.get("fullname") or "").strip()]
        if not title or not authors:
            continue
        track = virtual_track(title, r.get("sourceurl"), r.get("event_type"), has_source)
        paper_url = r.get("paper_url") or ""
        forum = re.search(r"openreview\.net/forum\?id=([\w-]+)", paper_url)
        url = paper_url if paper_url.startswith("http") else (
            site + r["virtualsite_url"] if r.get("virtualsite_url") else "")
        pres = presentation(f"{r.get('decision') or ''} {r.get('event_type') or ''} {r.get('eventtype') or ''}")
        topic = html.unescape(r.get("topic") or "").strip()
        key = (track, norm_title(title))
        p = papers.get(key)
        if p is None:
            papers[key] = {"venue": venue, "year": year, "track": track, "title": title, "authors": authors,
                           "url": url, "forum": forum.group(1) if forum else "", "pres": pres,
                           "topic": topic, "source": site.split("//")[1]}
            continue
        if PRES_ORDER[pres] > PRES_ORDER[p["pres"]]:
            p["pres"] = pres
        if forum and not p["forum"]:
            p["forum"], p["url"] = forum.group(1), url
        p["topic"] = p["topic"] or topic
        if sum(bool(a["aff"]) for a in authors) > sum(bool(a["aff"]) for a in p["authors"]):
            p["authors"] = authors
    for track, title in [k for k in papers if k[0] == "other"]:
        main = papers.get(("main", title))
        if main:
            dup = papers.pop((track, title))
            if PRES_ORDER[dup["pres"]] > PRES_ORDER[main["pres"]]:
                main["pres"] = dup["pres"]
    return list(papers.values())


def is_provisional(data):
    try:
        rows = json.loads(data).get("results", [])
    except (ValueError, AttributeError):
        return False
    return bool(rows) and 2 * sum(1 for r in rows if r.get("starttime")) < len(rows)


def parse_cvf(year, page, venue="cvpr"):
    out = []
    for block in page.split('<dt class="ptitle">')[1:]:
        m = re.search(r'<a href="([^"]+)">(.*?)</a>', block, re.S)
        if not m:
            continue
        names = re.findall(r'name="query_author" value="([^"]*)"', block.split("<dt", 1)[0])
        out.append({"venue": venue, "year": year, "track": "main",
                    "title": html.unescape(re.sub(r"\s+", " ", m.group(2))).strip(),
                    "authors": [{"name": html.unescape(n).strip(), "aff": ""} for n in names if n.strip()],
                    "url": "https://openaccess.thecvf.com" + m.group(1), "forum": "", "pres": "",
                    "topic": "", "source": "openaccess.thecvf.com"})
    return out


CVPR_LISTS = {"accepted": "/Conferences/{y}/AcceptedPapers", "highlights": "/virtual/{y}/events/Highlights{y}",
              "orals": "/virtual/{y}/events/Oral"}


def cvpr_pres(year, refresh=False):
    if year < 2023:
        return {}
    text = lambda s: html.unescape(re.sub(r"<[^>]+>|\s+", " ", s)).strip()
    page = lambda k: (fetch(VIRTUAL_SITE["cvpr"] + CVPR_LISTS[k].format(y=year), f"cvpr/{k}-{year}.html", refresh) or b"").decode("utf-8", "replace")
    out = {}
    for r in page("accepted").split("<tr>"):
        m = re.search(r"<strong>(.*?)</strong>", r, re.S)
        if m and 'title="Highlight"' in r:
            out[norm_title(text(m.group(1)))] = "highlight"
    for k, x in (("highlights", "highlight"), ("orals", "oral")):
        for m in re.finditer(rf'href="/virtual/{year}/(?:poster|oral)/\d+">([^<]+)<', page(k)):
            t = norm_title(text(m.group(1)))
            if PRES_ORDER[x] > PRES_ORDER[out.get(t, "")]:
                out[t] = x
    return out


def merge_cvpr(virtual, cvf):
    vmain = [p for p in virtual if p["track"] == "main"]
    other = [p for p in virtual if p["track"] != "main"]
    if not cvf:
        return virtual
    if len(vmain) >= 0.95 * len(cvf):
        return vmain + other
    by_title = {norm_title(p["title"]): p for p in vmain}
    for p in cvf:
        v = by_title.get(norm_title(p["title"]))
        if v and len(v["authors"]) == len(p["authors"]):
            p["authors"], p["pres"] = v["authors"], v["pres"]
    return cvf + other


def parse_ecva(year, page):
    start = page.find(f"ECCV {year} Papers")
    if start < 0:
        return []
    nxt = re.search(r"ECCV \d{4} Papers", page[start + 20:])
    section = page[start: start + 20 + nxt.start()] if nxt else page[start:]
    out = []
    for block in section.split('<dt class="ptitle">')[1:]:
        m = re.search(r"<a href=([^>]+)>\s*(.*?)</a>", block, re.S)
        names = re.search(r"</dt>\s*<dd>\s*(.*?)</dd>", block, re.S)
        if not m or not names:
            continue
        authors = [n.strip().rstrip("*").strip() for n in html.unescape(re.sub(r"<[^>]+>", "", names.group(1))).split(",")]
        out.append({"venue": "eccv", "year": year, "track": "main",
                    "title": html.unescape(re.sub(r"\s+", " ", m.group(2))).strip(),
                    "authors": [{"name": a, "aff": ""} for a in authors if a],
                    "url": "https://www.ecva.net/" + m.group(1).strip("'\""), "forum": "", "pres": "",
                    "topic": "", "source": "ecva.net"})
    return out


_ACCENT = {"`": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303", "=": "\u0304", "u": "\u0306",
           ".": "\u0307", '"': "\u0308", "h": "\u0309", "r": "\u030a", "H": "\u030b", "v": "\u030c",
           "d": "\u0323", "c": "\u0327", "k": "\u0328", "b": "\u0331"}
_LETTER = {"DJ": "Đ", "dj": "đ", "o": "ø", "O": "Ø", "l": "ł", "L": "Ł", "ss": "ß", "ae": "æ", "AE": "Æ",
           "aa": "å", "AA": "Å", "oe": "œ", "OE": "Œ", "i": "i", "j": "j"}
_BASE = r"([A-Za-z\u00c0-\u024f\u1e00-\u1eff][\u0300-\u036f]*)"
_ACCENT_RX = [re.compile(r"\\([`'^~=.\"])\s*\{?" + _BASE + r"\}?"),
              re.compile(r"\\([uhrHvdckb])\s*\{" + _BASE + r"\}"),
              re.compile(r"\\([uhrHvdckb])\s+" + _BASE)]


def debib(s):
    s = re.sub(r"\\(DJ|dj|ss|ae|AE|aa|AA|oe|OE|[oOlLij])(?![A-Za-z]) ?", lambda m: _LETTER[m.group(1)], s)
    for _ in range(4):
        before = s
        for rx in _ACCENT_RX:
            s = rx.sub(lambda m: m.group(2) + _ACCENT[m.group(1)], s)
        if s == before:
            break
    s = s.replace("\\&", "&").replace("\\%", "%").replace("\\$", "$").replace("\\_", "_").replace("\\#", "#")
    s = re.sub(r"\\[a-zA-Z]+\s*", "", s).replace("{", "").replace("}", "").replace("\\", "")
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", s)).strip()


def bib_fields(entry):
    fields, i = {}, entry.find("\n")
    while True:
        m = re.compile(r"\s*(\w+)\s*=\s*").match(entry, i)
        if not m:
            return fields
        name, i = m.group(1).lower(), m.end()
        if entry[i] == "{":
            depth, j = 1, i + 1
            while j < len(entry) and depth:
                depth += {"{": 1, "}": -1}.get(entry[j], 0)
                j += 1
            value, i = entry[i + 1:j - 1], j
        elif entry[i] == '"':
            depth, j = 0, i + 1
            while j < len(entry) and not (entry[j] == '"' and depth == 0):
                depth += {"{": 1, "}": -1}.get(entry[j], 0)
                j += 1
            value, i = entry[i + 1:j], j + 1
        else:
            j = i
            while j < len(entry) and entry[j] not in ",\n":
                j += 1
            value, i = entry[i:j], j
        fields[name] = value
        i = entry.find(",", i) + 1 if entry[i:i + 3].lstrip().startswith(",") else i


def parse_acl_bib(year, text, venue="acl", track="main", min_pages=0):
    out = []
    for entry in re.split(r"\n(?=@)", text):
        if not entry.startswith("@inproceedings"):
            continue
        fields = bib_fields(entry)
        if "title" not in fields or "author" not in fields:
            continue
        pages = re.match(r"(\d+)\D+(\d+)", fields.get("pages", ""))
        if min_pages and pages and int(pages.group(2)) - int(pages.group(1)) + 1 < min_pages:
            continue
        authors = []
        for a in re.split(r"\s+and\s+", fields["author"]):
            last, _, first = debib(a).partition(",")
            authors.append({"name": f"{first.strip()} {last.strip()}".strip(), "aff": ""})
        out.append({"venue": venue, "year": year, "track": track, "title": debib(fields["title"]),
                    "authors": authors, "url": fields.get("url", ""), "forum": "", "pres": "",
                    "topic": "", "source": "aclanthology.org"})
    return out


def acl_volumes(year):
    return [f"{year}.acl-main"] if year == 2020 else [f"{year}.acl-long"]


AAAI = "https://ojs.aaai.org/index.php/AAAI"


def text_of(fragment):
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment)))).strip()


def aaai_issues(refresh=False):
    out, page = collections.defaultdict(list), 1
    while True:
        data = fetch(f"{AAAI}/issue/archive/{page}", f"aaai/archive-{page}.html", refresh)
        found = re.findall(r'<a class="title" href="[^"]*issue/view/(\d+)">(.*?)</a>', data.decode("utf-8", "replace"), re.S) if data else []
        years = []
        for issue, title in found:
            title = text_of(title)
            m = re.search(r"\bAAAI-(\d\d)\b", title)
            if m:
                years.append(2000 + int(m.group(1)))
                if years[-1] >= YEARS[0]:
                    out[years[-1]].append((issue, title))
        if not found or (years and min(years) < YEARS[0]):
            return out
        page += 1


def aaai_track(section):
    if re.search(r"Safe, Robust and Responsible|AI for Social Impact|AI Alignment", section):
        return section
    return "main" if re.match(r"AAAI Technical Track\b", section) else section


def parse_aaai(year, page):
    out = []
    for part in re.split(r'<div class="section">', page)[1:]:
        h = re.search(r"<h2>(.*?)</h2>", part, re.S)
        track = aaai_track(text_of(h.group(1))) if h else "other"
        for art in re.findall(r'<div class="obj_article_summary">(.*?)</ul>\s*</div>', part, re.S):
            t = re.search(r'<h3 class="title">\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', art, re.S)
            a = re.search(r'<div class="authors">(.*?)</div>', art, re.S)
            if not t:
                continue
            pdf = re.search(r'class="obj_galley_link pdf" href="([^"]+)"', art)
            names = [n.strip() for n in text_of(a.group(1)).split(",") if n.strip()] if a else []
            out.append({"venue": "aaai", "year": year, "track": track, "title": text_of(t.group(2)),
                        "authors": [{"name": n, "aff": ""} for n in names], "url": t.group(1),
                        "pdf": pdf.group(1).replace("/article/view/", "/article/download/") if pdf else "",
                        "forum": "", "pres": "", "topic": "", "source": "ojs.aaai.org"})
    return out


def parse_ijcai(year, page):
    out = []
    for part in re.split(r'<div class="section_title">', page)[1:]:
        h = re.match(r"\s*<h3>(.*?)</h3>", part, re.S)
        section = text_of(h.group(1)) if h else ""
        track = "main" if section.lower().startswith("main track") else section or "other"
        for m in re.finditer(r'<div class="subsection_title">(.*?)</div>|<div id="paper\d+" class="paper_wrapper">'
                             r'<div class="title">(.*?)</div><div class="authors">(.*?)</div>'
                             r'<div class="details">.*?href="([^"]+\.pdf)".*?href="(/proceedings/[^"]+)"', part, re.S):
            if m.group(1) is not None:
                continue
            out.append({"venue": "ijcai", "year": year, "track": track, "title": text_of(m.group(2)),
                        "authors": [{"name": n.strip(), "aff": ""} for n in text_of(m.group(3)).split(",") if n.strip()],
                        "url": "https://www.ijcai.org" + m.group(5),
                        "pdf": f"https://www.ijcai.org/proceedings/{year}/{m.group(4)}",
                        "forum": "", "pres": "", "topic": "", "source": "ijcai.org"})
    return out


DBLP_SPARQL = "https://sparql.dblp.org/sparql"
RSS_SITE = "https://www.roboticsproceedings.org"


def roman(n):
    out = ""
    for value, letters in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                           (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out += letters
            n -= value
    return out


def dblp_toc(venue, year, refresh=False):
    query = ("PREFIX dblp: <https://dblp.org/rdf/schema#> SELECT ?p ?title ?doi ?pages ?ord ?name WHERE { "
             f"?p dblp:listedOnTocPage <https://dblp.org/db/conf/{venue}/{venue}{year}> ; dblp:title ?title ; "
             "dblp:hasSignature ?s . ?s dblp:signatureOrdinal ?ord ; dblp:signatureDblpName ?name . "
             "OPTIONAL { ?p dblp:doi ?doi } OPTIONAL { ?p dblp:pagination ?pages } }")
    name = f"dblp/{venue}-{year}.json"
    data = fetch(f"{DBLP_SPARQL}?{urllib.parse.urlencode({'query': query})}", name, refresh,
                 headers={"Accept": "application/sparql-results+json"})
    rows = json.loads(data)["results"]["bindings"] if data else []
    if data and not rows:
        (RAW / (name + ".gz")).unlink(missing_ok=True)
        (RAW / (name + ".missing")).write_text("no papers listed yet\n")
    return rows


def parse_dblp(venue, year, rows):
    papers = {}
    for r in rows:
        p = papers.setdefault(r["p"]["value"], {"title": r["title"]["value"], "doi": r.get("doi", {}).get("value", ""),
                                                "authors": {}})
        p["authors"][int(r["ord"]["value"])] = re.sub(r"\s+\d{4}$", "", r["name"]["value"])
    return [{"venue": venue, "year": year, "track": "main", "title": re.sub(r"(?<!\.)\.$", "", p["title"]),
             "authors": [{"name": n, "aff": ""} for _, n in sorted(p["authors"].items())],
             "url": p["doi"] or key, "pdf": "", "forum": "", "pres": "", "topic": "", "source": "dblp.org",
             "doi": p["doi"].split("doi.org/")[-1].lower()}
            for key, p in sorted(papers.items())]


def parse_rss(year, page):
    n = year - 2004
    return [{"venue": "rss", "year": year, "track": "main", "title": text_of(m.group(3)),
             "authors": [{"name": a.strip(), "aff": ""} for a in text_of(m.group(4)).split(",") if a.strip()],
             "url": f"{RSS_SITE}/rss{n}/{m.group(1)}.html", "pdf": f"{RSS_SITE}/rss{n}/{m.group(1)}.pdf",
             "forum": "", "pres": "", "topic": "", "source": "roboticsproceedings.org",
             "doi": f"10.15607/rss.{year}.{roman(n).lower()}.{m.group(2)}"}
            for m in re.finditer(r'<a href="(p(\d+))\.html">(.*?)</a>\s*<br>\s*<i>(.*?)</i>', page, re.S)]


def openalex_affiliations(prefixes, name, refresh=False):
    path = RAW / (name + ".gz")
    if path.exists() and not refresh:
        return json.loads(gzip.decompress(path.read_bytes()))
    key = os.environ.get("OPENALEX_API_KEY")
    out = {}
    for prefix in prefixes:
        page = 1
        while True:
            params = {"filter": f"doi_starts_with:{prefix}", "per-page": 200, "page": page, "select": "doi,authorships"}
            if key:
                params["api_key"] = key
            req = urllib.request.Request("https://api.openalex.org/works?" + urllib.parse.urlencode(params),
                                         headers={"User-Agent": USER_AGENT})
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(req, timeout=120) as r:
                        data = json.load(r)
                    break
                except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                    err = str(e).replace(key or "\0", "***")
                    time.sleep(5 * (attempt + 1))
            else:
                print(f"  warning: OpenAlex did not answer for {prefix}: {err}", file=sys.stderr)
                return out
            for w in data["results"]:
                out[w["doi"].split("doi.org/")[-1].lower()] = [
                    [a["author"]["display_name"], "; ".join(a.get("raw_affiliation_strings") or [])]
                    for a in w["authorships"]]
            if len(data["results"]) < 200:
                break
            page += 1
            time.sleep(0.2)
    if out:
        print(f"  OpenAlex affiliations for {', '.join(prefixes)}: {len(out)} papers", file=sys.stderr)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False).encode("utf-8")))
    return out


def with_affiliations(rows, affiliations):
    for p in rows:
        listed = affiliations.get(p.pop("doi", ""), [])
        by_name = {token_key(n): a for n, a in listed}
        for k, author in enumerate(p["authors"]):
            aff = by_name.get(token_key(author["name"]))
            if aff is None and len(listed) == len(p["authors"]):
                aff = listed[k][1]
            author["aff"] = aff or ""
    return rows


def doi_prefixes(rows):
    counts = collections.Counter(p["doi"].rsplit(".", 1)[0] for p in rows if p["doi"])
    return [prefix for prefix, n in counts.most_common() if n >= 5]


def collect(years, refresh=False):
    papers, coverage = [], []

    def add(venue, year, rows, sources, provisional=False):
        main = [p for p in rows if p["track"] == "main"]
        affs = [bool(a["aff"]) for p in main for a in p["authors"]]
        other = collections.Counter(p["track"] for p in rows if p["track"] != "main")
        coverage.append({"venue": venue, "year": year, "papers": len(main), "sources": sources,
                         "with_affiliation": round(100 * sum(affs) / len(affs)) if affs else 0,
                         "other_tracks": dict(other), "provisional": provisional})
        papers.extend(rows)

    issues = aaai_issues(refresh)
    for year in years:
        for venue in ("iclr", "neurips", "icml"):
            data = fetch(f"{VIRTUAL_SITE[venue]}/static/virtual/data/{venue}-{year}-orals-posters.json",
                         f"virtual/{venue}-{year}.json", refresh)
            add(venue, year, parse_virtual(venue, year, data) if data else [],
                [VIRTUAL_SITE[venue].split("//")[1]] if data else [],
                bool(data) and year >= LAST_YEAR and is_provisional(data))

        data = fetch(f"{VIRTUAL_SITE['cvpr']}/static/virtual/data/cvpr-{year}-orals-posters.json",
                     f"virtual/cvpr-{year}.json", refresh)
        virtual = parse_virtual("cvpr", year, data) if data else []
        cvf = []
        for day in (CVPR2020_DAYS if year == 2020 else ["all"]):
            page = fetch(f"https://openaccess.thecvf.com/CVPR{year}?day={day}", f"cvf/cvpr-{year}-{day}.html", refresh)
            cvf += parse_cvf(year, page.decode("utf-8", "replace")) if page else []
        rows = merge_cvpr(virtual, cvf)
        pres = cvpr_pres(year, refresh and year >= LAST_YEAR)
        for p in rows:
            x = pres.get(norm_title(p["title"]), "")
            if p["track"] == "main" and PRES_ORDER[x] > PRES_ORDER[p["pres"]]:
                p["pres"] = x
        add("cvpr", year, rows, sorted({p["source"] for p in rows}))

        rows = []
        for vol in acl_volumes(year):
            bib = fetch(f"https://aclanthology.org/volumes/{vol}.bib", f"acl/{vol}.bib", refresh)
            rows += parse_acl_bib(year, bib.decode("utf-8", "replace")) if bib else []
        if year >= 2021:
            bib = fetch(f"https://aclanthology.org/volumes/{year}.findings-acl.bib", f"acl/{year}.findings-acl.bib", refresh)
            rows += parse_acl_bib(year, bib.decode("utf-8", "replace"), "acl", "findings", 12) if bib else []
        add("acl", year, rows, ["aclanthology.org"] if rows else [])

        if year % 2 == 1:
            data = fetch(f"{VIRTUAL_SITE['iccv']}/static/virtual/data/iccv-{year}-orals-posters.json",
                         f"virtual/iccv-{year}.json", refresh)
            virtual = parse_virtual("iccv", year, data) if data else []
            page = fetch(f"https://openaccess.thecvf.com/ICCV{year}?day=all", f"cvf/iccv-{year}-all.html", refresh)
            cvf = parse_cvf(year, page.decode("utf-8", "replace"), "iccv") if page else []
            rows = merge_cvpr(virtual, cvf)
        else:
            rows = []
        add("iccv", year, rows, sorted({p["source"] for p in rows}))

        if year % 2 == 0:
            data = fetch(f"{VIRTUAL_SITE['eccv']}/static/virtual/data/eccv-{year}-orals-posters.json",
                         f"virtual/eccv-{year}.json", refresh)
            virtual = parse_virtual("eccv", year, data) if data else []
            page = fetch("https://www.ecva.net/papers.php", "ecva/papers.html", refresh and year == YEARS[0])
            listed = parse_ecva(year, page.decode("utf-8", "replace")) if page else []
            rows = merge_cvpr(virtual, listed)
        else:
            rows = []
        add("eccv", year, rows, sorted({p["source"] for p in rows}))

        bib = fetch(f"https://aclanthology.org/volumes/{year}.emnlp-main.bib", f"acl/{year}.emnlp-main.bib", refresh)
        rows = parse_acl_bib(year, bib.decode("utf-8", "replace"), "emnlp") if bib else []
        bib = fetch(f"https://aclanthology.org/volumes/{year}.findings-emnlp.bib", f"acl/{year}.findings-emnlp.bib", refresh)
        rows += parse_acl_bib(year, bib.decode("utf-8", "replace"), "emnlp", "findings", 12) if bib else []
        add("emnlp", year, rows, ["aclanthology.org"] if rows else [])

        rows = []
        for issue, _ in issues.get(year, []):
            page = fetch(f"{AAAI}/issue/view/{issue}", f"aaai/issue-{issue}.html", refresh and year >= LAST_YEAR)
            rows += parse_aaai(year, page.decode("utf-8", "replace")) if page else []
        add("aaai", year, rows, ["ojs.aaai.org"] if rows else [])

        page = fetch(f"https://www.ijcai.org/proceedings/{year}/", f"ijcai/{year}.html", refresh)
        rows = parse_ijcai(year, page.decode("utf-8", "replace")) if page else []
        add("ijcai", year, rows, ["ijcai.org"] if rows else [])

        recent = refresh and year >= LAST_YEAR - 1
        for venue in ("icra", "iros"):
            rows = parse_dblp(venue, year, dblp_toc(venue, year, recent))
            affiliations = openalex_affiliations(doi_prefixes(rows), f"openalex/{venue}-{year}.json", recent) if rows else {}
            add(venue, year, with_affiliations(rows, affiliations), ["dblp.org", "openalex.org"] if rows else [])

        page = fetch(f"{RSS_SITE}/rss{year - 2004}/index.html", f"rss/{year}.html", recent)
        rows = parse_rss(year, page.decode("utf-8", "replace")) if page else []
        affiliations = openalex_affiliations([f"10.15607/rss.{year}."], f"openalex/rss-{year}.json", recent) if rows else {}
        add("rss", year, with_affiliations(rows, affiliations), ["roboticsproceedings.org", "openalex.org"] if rows else [])
    return papers, coverage


def main():
    ap = argparse.ArgumentParser(description='Download the public accepted-paper lists of the thirteen venues and normalize them.')
    ap.add_argument("--refresh", action="store_true", help="download everything again instead of using raw/")
    args = ap.parse_args()

    papers, coverage = collect(YEARS, args.refresh)
    write_jsonl_gz(ACCEPTED, papers)
    write_json(WORK / "coverage.json", coverage)

    print(f"{'venue':8s}{'year':>5s}{'main':>7s}{'affil%':>8s}  other tracks / note")
    for c in coverage:
        note = ", ".join(f"{k} {v}" for k, v in sorted(c["other_tracks"].items())) if c["papers"] else ("not held" if not held(c["venue"], c["year"]) else "not published yet")
        note += "  (no schedule yet: the list may be incomplete)" if c["provisional"] else ""
        print(f"{c['venue']:8s}{c['year']:5d}{c['papers']:7d}{c['with_affiliation']:7d}%  {note}")
    print(f"\n{sum(c['papers'] for c in coverage)} main-track papers -> {ACCEPTED}")


if __name__ == "__main__":
    main()

import collections
import itertools
import csv
import datetime
import charts
import graph
import difflib
import html
import hashlib
import json
import math
import sys
import re
import urllib.parse

from common import (award_counts, award_order, nice_title, with_pdf_affiliations, ACCEPTED, DECISION_DATES, RECENT_FROM, is_recent, BACKEND, CSV_DIR, JSON_DIR, CANDIDATES, FRONTEND, LAST_YEAR, NOT_ACCEPTED, OPENREVIEW_RAW, REVIEW,
                    STATUS_LABEL, VENUE_GROUPS, VENUE_KEYS, VENUE_NAME, VENUES, WORK, YEARS, classify_status, held, in_vietnam,
                    load_roster, name_key, norm_name, norm_title, openreview_venue, PARENT, post_class, presentation, read_csv,
                    read_jsonl_gz, same_institution, slugify, token_key, vn_institutions, write_json)

DATA = FRONTEND / "data"
CONTENT = FRONTEND / "content"
REVIEW_FIELDS = ["decision", "professor", "venue", "year", "title", "matched_name", "affiliation", "reason", "url",
                 "note"]
SELF_REPORTED = CSV_DIR / "self_reported.csv"
FINDINGS_NOTE = "placed in Findings, which counts as rejected from the main track and as a workshop paper"
TRACK_REASON = {"datasets_benchmarks": "Datasets & Benchmarks track", "position": "position-paper track",
                "findings": "Findings track", "journal": "journal track", "blog": "blog-post track",
                "tiny_papers": "Tiny Papers track"}
MAX_CANDIDATES_ON_SITE = 250
RANK_BASELINE = ["potential"]
FOREIGN_MIN_PAPERS = 4
AREA_ALIAS = {"Miscellaneous Aspects of Machine Learning": "General Machine Learning"}


class Accepted:

    def __init__(self, papers, coverage):
        papers = list(papers)
        self.by_name = collections.defaultdict(list)
        self.by_forum, self.by_title = {}, {}
        self.in_year = collections.defaultdict(list)
        for p in papers:
            self.in_year[(p["venue"], p["year"])].append(p)
            for i, a in enumerate(p["authors"]):
                self.by_name[norm_name(a["name"])].append((p, i))
            if p["forum"]:
                self.by_forum[p["forum"]] = p
            key = (p["venue"], p["year"], norm_title(p["title"]))
            if key not in self.by_title or p["track"] == "main":
                self.by_title[key] = p
        self.coverage = coverage
        self.available = {(c["venue"], c["year"]) for c in coverage if c["papers"]}
        self.provisional = {(c["venue"], c["year"]) for c in coverage if c.get("provisional")}
        self.papers = papers

    def official(self, venue, year, title, forum=""):
        p = self.by_forum.get(forum) if forum else None
        if p and (p["venue"], p["year"]) == (venue, year):
            return p
        return self.by_title.get((venue, year, norm_title(title)))

    def find(self, venue, year, title):
        p = self.by_title.get((venue, year, norm_title(title)))
        if p is None:
            key = norm_title(title)
            for other in self.in_year[(venue, year)]:
                k = norm_title(other["title"])
                if (k[:14] == key[:14] or k[-14:] == key[-14:]) and same_title(other["title"], title):
                    return other
        return p


def load_openreview(person):
    path = OPENREVIEW_RAW / f"{person['slug']}.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        stale = set(data.get("queried_ids", [])) != set(person["openreview_ids"])
        own_ids = set(data.get("profile_ids", [])) | set(person["openreview_ids"])
        return data.get("notes", []), "openreview", data.get("fetched_at", "")[:10], stale, own_ids
    return [], "none", "", False, set()


def shared_notes(approved):
    loaded = {p["slug"]: load_openreview(p) for p in approved}
    out = collections.defaultdict(list)
    for owner in approved:
        for n in loaded[owner["slug"]][0]:
            ids = set(n.get("authorids") or [])
            names = {norm_name(a): a for a in n.get("authors") or []}
            for p in approved:
                if p is owner:
                    continue
                known = set(p["openreview_ids"]) | loaded[p["slug"]][4]
                named = next((names[v] for v in p["variants"] if v in names), None)
                if ids & known:
                    out[p["slug"]].append({"note": n, "owner": owner["name"], "exact": True, "name": named or ""})
                elif named and not (ids and known):
                    out[p["slug"]].append({"note": n, "owner": owner["name"], "exact": False, "name": named})
    return out


def note_venue(note):
    return openreview_venue(note.get("invitations"), note.get("venueid"))


def load_self_reported(roster):
    approved = [p for p in roster if p["approved"] == "yes"]
    by_variant = {v: p for p in approved for v in p["variants"]}
    names = {p["slug"]: p["name"] for p in roster}
    papers, announced = collections.defaultdict(list), collections.defaultdict(dict)
    for r in read_csv(SELF_REPORTED):
        slug = r["professor"]
        if slug not in names or not r["year"].isdigit():
            continue
        if not r["title"].strip():
            if r["announced"].strip().isdigit():
                announced[slug][(r["venue"], int(r["year"]))] = r
            continue
        coauthors = [c.strip() for c in r["coauthors"].split(";") if c.strip()]
        own = {v for p in roster if p["slug"] == slug for v in p["variants"]} | {norm_name(names[slug])}
        if any(norm_name(c) in own for c in coauthors):
            authors = [names[slug] if norm_name(c) in own else c for c in coauthors]
            coauthors = [c for c in coauthors if norm_name(c) not in own]
        else:
            authors = [*coauthors, names[slug]]
        row = {**r, "year": int(r["year"]), "track": r["track"].strip() or "main", "owner": names[slug],
               "authors": authors, "label": (r.get("source_label") or "").strip() or "their own page"}
        papers[slug].append({**row, "role": "own"})
        for name in coauthors:
            other = by_variant.get(norm_name(name))
            if other and other["slug"] != slug:
                papers[other["slug"]].append({**row, "role": "coauthor"})
    return papers, announced


def load_review():
    rows = read_csv(REVIEW)
    return rows, {(r["professor"], r["venue"], r["year"], norm_title(r["title"])): r["decision"].strip().lower()
                  for r in rows}


def same_title(a, b):
    a, b = norm_title(a), norm_title(b)
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


def workshop_name(n):
    for s in [n.get("venueid") or "", *(n.get("invitations") or [])]:
        m = re.search(r"/Workshop/([^/]+)", s)
        if m:
            return m.group(1).replace("_", " ")
    return (n.get("venue") or "").strip()


def same_paper(a, b):
    short_a, short_b = norm_title(a.partition(":")[0]), norm_title(b.partition(":")[0])
    return same_title(a, b) or (":" in a and ":" in b and len(short_a) >= 4 and short_a == short_b)


def person_records(person, acc, decisions, queue, warnings, skipped, own=(), borrowed=()):
    notes, source, fetched, stale, own_ids = load_openreview(person)
    recs = []

    def existing(venue, year, title, workshop=False):
        return next((r for r in recs if (r["venue"], r["year"]) == (venue, year) and same_title(r["title"], title)
                     and (r["track"] == "workshop") == workshop), None)

    def add_note(n, match, own_ids, borrowed=False):
        v = note_venue(n)
        if v is None or v[1] not in YEARS or v[2] == "other":
            return
        venue, year, track = v
        status = classify_status(n.get("venue"), n.get("venueid"), n.get("invitations"), n.get("decision"))
        if re.search(r"\bFindings\b", n.get("venue") or ""):
            track, status = "findings", "accepted"
        if track in ("workshop", "findings"):
            if existing(venue, year, n["title"], workshop=True) or (track == "findings" and existing(venue, year, n["title"])):
                return
            recs.append({"venue": venue, "year": year, "track": track, "title": n["title"].strip(), "status": status,
                         "note": "", "pres": "", "workshop": "Findings" if track == "findings" else workshop_name(n),
                         "url": f"https://openreview.net/forum?id={n['forum']}" if n.get("forum") else "",
                         "authors": n.get("authors") or [], "match": match, "borrowed": borrowed,
                         "people": [{"name": a, "aff": ""} for a in n.get("authors") or []], "self": None, "topic": ""})
            return
        official = acc.official(venue, year, n["title"], n.get("forum", "")) if track == "main" else None
        note = ""
        if official:
            if status in NOT_ACCEPTED:
                warnings.append(f"{person['name']}: '{n['title'][:60]}' ({VENUE_NAME[venue]} {year}) is labelled "
                                f"{status} on OpenReview but is in the accepted list; counted as accepted")
            status = "accepted"
        elif status == "accepted" and track == "main" and (venue, year) in acc.available:
            warnings.append(f"{person['name']}: '{n['title'][:60]}' ({VENUE_NAME[venue]} {year}) reads as accepted "
                            f"on OpenReview but was not found in the accepted list; check it by hand")
        elif status == "unknown" and (venue, year) in acc.available:
            status, note = "rejected", "outcome inferred: no decision on record and not in the accepted list"
        if existing(venue, year, n["title"]):
            return
        names = n.get("authors") or []
        people = official["authors"] if official else [{"name": a, "aff": ""} for a in names]
        ids = n.get("authorids") or []
        mine = [i for i, a in enumerate(ids) if a in own_ids] if len(ids) == len(people) else []
        recs.append({"venue": venue, "year": year, "track": track, "title": n["title"].strip(), "status": status,
                     "note": note, "pres": (official or {}).get("pres") or
                     (presentation(n.get("venue")) if status == "accepted" else ""),
                     "url": f"https://openreview.net/forum?id={n['forum']}" if n.get("forum") else
                     (official or {}).get("url", ""),
                     "authors": names or [a["name"] for a in people], "match": match, "borrowed": borrowed,
                     "people": people, "self": mine[0] if mine else None, "topic": (official or {}).get("topic", "")})

    for n in notes:
        add_note(n, "OpenReview profile", own_ids)

    seen = {n.get("forum") for n in notes}
    for b in borrowed:
        n, v = b["note"], note_venue(b["note"])
        if n.get("forum") in seen or v is None or v[1] not in YEARS or v[2] != "main":
            continue
        seen.add(n.get("forum"))
        if b["exact"]:
            add_note(n, f"OpenReview profile, found in the record of {b['owner']}", set(person["openreview_ids"]), True)
            continue
        venue, year, _ = v
        decision = decisions.get((person["slug"], venue, str(year), norm_title(n["title"])))
        if decision == "yes":
            add_note(n, f"named in the OpenReview record of {b['owner']}, confirmed by hand", set(), True)
        elif decision != "no" and in_vietnam(person, year) and not existing(venue, year, n["title"]) \
                and not acc.official(venue, year, n["title"], n.get("forum", "")):
            queue.append({"decision": "", "professor": person["slug"], "venue": venue, "year": str(year),
                          "title": n["title"].strip(), "matched_name": b["name"], "affiliation": "",
                          "url": f"https://openreview.net/forum?id={n['forum']}" if n.get("forum") else "",
                          "reason": f"named as co-author in the OpenReview record of {b['owner']}; the professor's "
                                    f"own record has not been fetched, so the match is by name only"})

    seen = set()
    for variant in person["variants"]:
        for paper, i in acc.by_name.get(variant, ()):
            if id(paper) in seen:
                continue
            seen.add(id(paper))
            venue, year = paper["venue"], paper["year"]
            rec = existing(venue, year, paper["title"])
            if rec:
                rec.update(status="accepted", track=paper["track"], pres=paper["pres"] or rec["pres"],
                           people=paper["authors"], self=i, topic=paper.get("topic", ""))
                continue
            aff = paper["authors"][i]["aff"]
            decision = decisions.get((person["slug"], venue, str(year), norm_title(paper["title"])))
            listed = any(o["role"] == "own" and (o["venue"], o["year"]) == (venue, year)
                         and same_title(o["title"], paper["title"]) for o in own)
            abroad = person["vn_since"] is None and aff and not vn_institutions(aff)
            if listed and decision != "no" and not abroad:
                match = "name, and listed on their own page"
            elif same_institution(aff, person) or at_past_post(aff, person, year):
                match = "name and affiliation"
                if not in_vietnam(person, year) and paper["track"] == "main":
                    warnings.append(f"{person['name']}: '{paper['title'][:60]}' ({VENUE_NAME[venue]} {year}) already "
                                    f"lists {person['institution_short']}, but vn_since is {person['vn_since']}; "
                                    f"check vn_since in roster.csv")
            elif decision == "yes":
                match = "name, confirmed by hand"
            else:
                relevant = decision != "no" and paper["track"] in ("main", "findings") and in_vietnam(person, year)
                if relevant and aff and not vn_institutions(aff):
                    skipped.append(f"{person['name']}: skipped '{paper['title'][:60]}' ({VENUE_NAME[venue]} {year}), "
                                   f"author '{paper['authors'][i]['name']}' is listed at {aff}")
                elif relevant:
                    queue.append({"decision": "", "professor": person["slug"], "venue": venue, "year": str(year),
                                  "title": paper["title"], "matched_name": paper["authors"][i]["name"],
                                  "affiliation": aff, "url": paper["url"],
                                  "reason": f"affiliation on the paper is not {person['institution_short']}" if aff
                                  else "the source lists no affiliations"})
                continue
            recs.append({"venue": venue, "year": year, "track": paper["track"], "title": paper["title"],
                         "status": "accepted", "note": "", "pres": paper["pres"], "url": paper["url"],
                         "authors": [a["name"] for a in paper["authors"]], "match": match,
                         "people": paper["authors"], "self": i, "topic": paper.get("topic", "")})
    for row in own:
        venue, year, title = row["venue"], row["year"], row["title"].strip()
        if venue not in VENUE_KEYS or year not in YEARS or existing(venue, year, title) or any(
                (r["venue"], r["year"]) == (venue, year) and same_paper(r["title"], title) for r in recs):
            continue
        decision = decisions.get((person["slug"], venue, str(year), norm_title(title)))
        if decision == "no":
            continue
        where = row["label"] if row["role"] == "own" else f"the page of {row['owner']}, as co-author"
        official = acc.find(venue, year, title)
        if official:
            decision = decision or decisions.get((person["slug"], venue, str(year), norm_title(official["title"])))
            if decision == "no":
                continue
            affs = [a["aff"] for a in official["authors"] if a["aff"]]
            if person["vn_since"] is None and decision != "yes" and affs and not any(
                    same_institution(a, person) for a in affs):
                if official["track"] == "main":
                    warnings.append(f"{person['name']}: '{title[:60]}' ({VENUE_NAME[venue]} {year}) is on {where}, but "
                                    f"no author is listed at {person['institution_short']} and vn_since is not "
                                    f"set; not counted")
                continue
            if row["role"] == "own" or decision == "yes":
                recs.append({"venue": venue, "year": year, "track": official["track"], "title": official["title"],
                             "status": "accepted", "note": "", "pres": official["pres"], "url": official["url"],
                             "authors": [a["name"] for a in official["authors"]], "match": f"listed on {where}",
                             "people": official["authors"], "self": None, "topic": official.get("topic", "")})
            elif official["track"] == "main" and in_vietnam(person, year):
                queue.append({"decision": "", "professor": person["slug"], "venue": venue, "year": str(year),
                              "title": official["title"], "matched_name": "", "affiliation": "",
                              "url": official["url"],
                              "reason": f"named as co-author on the page of {row['owner']}, but no author in the "
                                        f"official list has a name form of the roster"})
            continue
        if row["track"] == "main" and (venue, year) in acc.available and (venue, year) not in acc.provisional:
            warnings.append(f"{person['name']}: {where} lists '{title[:60]}' at {VENUE_NAME[venue]} {year}, but the "
                            f"official list of that year does not have it; not counted")
            continue
        people = [{"name": n, "aff": ""} for n in row["authors"]]
        mine = [i for i, a in enumerate(people) if norm_name(a["name"]) in person["variants"]]
        recs.append({"venue": venue, "year": year, "track": row["track"], "title": title, "status": "accepted",
                     "note": "", "pres": "", "url": row["source_url"], "authors": row["authors"],
                     "match": f"listed on {where}; not in the official list yet", "people": people,
                     "self": mine[0] if mine else None, "topic": "", "unofficial": True})
    return recs, source, fetched, stale


UNVERIFIED = set()


def apply_rules(person, recs):
    counted, excluded, workshop = [], [], []
    for r in recs:
        if ((r["venue"], r["year"]) in UNVERIFIED and r["status"] == "accepted" and not r.get("unofficial")
                and not r["match"].startswith("OpenReview profile")):
            r = {**r, "unofficial": True,
                 "match": f"{r['match']}; in the {VENUE_NAME[r['venue']]} {r['year']} list, not yet confirmable on OpenReview"}
        if r["track"] == "findings":
            workshop.append({**r, "track": "workshop", "status": "accepted", "workshop": "Findings"})
            r = {**r, "track": "main", "status": "rejected", "note": FINDINGS_NOTE}
        if r["track"] == "workshop":
            workshop.append(r)
        elif r["track"] != "main":
            if r["track"] in TRACK_REASON:
                excluded.append({**r, "reason": TRACK_REASON[r["track"]]})
        elif not in_vietnam(person, r["year"]):
            excluded.append({**r, "reason": f"before {person['vn_since']}, when they joined a Vietnamese institution"})
        elif r["status"] == "unknown":
            excluded.append({**r, "reason": "outcome not known yet"})
        elif r["status"] == "accepted" and not at_institution(person, r):
            excluded.append({**r, "reason": f"the paper lists this author at {own_affiliation(person, r)}, "
                                            f"not at {person['institution_short']}"})
        else:
            counted.append(r)
    return counted, excluded, workshop


def own_affiliation(person, r):
    people = r.get("people") or []
    i = r.get("self")
    if i is None or i >= len(people):
        i = next((k for k, a in enumerate(people) if norm_name(a["name"]) in person["variants"]), None)
    return people[i]["aff"].strip() if i is not None else ""


_PAST_POSTS = {}


def past_posts(person):
    if person["slug"] in _PAST_POSTS:
        return _PAST_POSTS[person["slug"]]
    path = OPENREVIEW_RAW / f"{person['slug']}.json"
    posts = []
    if path.exists():
        for prof in json.loads(path.read_text(encoding="utf-8")).get("profiles", []):
            for h in prof.get("history") or []:
                found = [(full, short) for full, short, uni in vn_institutions(h["institution"]) if uni]
                if not found or post_class(h["position"]) != "staff":
                    continue
                full, short = found[0]
                if short == person["institution_short"] or PARENT.get(short) == person["institution_short"]:
                    continue
                posts.append(({"institution": full, "institution_short": short}, h.get("start"), h.get("end")))
    _PAST_POSTS[person["slug"]] = posts
    return posts


def at_past_post(aff, person, year):
    return bool(aff) and any((start is None or start <= year) and (end is None or year <= end)
                             and same_institution(aff, inst) for inst, start, end in past_posts(person))


def at_institution(person, r):
    aff = own_affiliation(person, r)
    if not aff or same_institution(aff, person) or at_past_post(aff, person, r["year"]):
        return True
    short = person["institution_short"]
    if len(short) >= 3 and re.search(rf"(?<![\w-]){re.escape(short)}(?![\w-])", aff):
        return True
    return short in ("HCMUS", "VNU-HUS") and bool(re.search(r"\buniversity of science\b", aff, re.I))


def mark_later_acceptance(recs, acc):
    accepted = [r for r in recs if r["status"] == "accepted" and r.get("track", "main") == "main"]
    for r in recs:
        r["later"] = ""
        if r["status"] not in NOT_ACCEPTED:
            continue
        found = [a for a in accepted if (a["year"], VENUE_KEYS.index(a["venue"])) > (r["year"], -1)
                 and a is not r and same_title(a["title"], r["title"])]
        if not found:
            found = [p for v in VENUE_KEYS for y in YEARS if y >= r["year"]
                     for p in [acc.by_title.get((v, y, norm_title(r["title"])))] if p and p["track"] == "main"]
        if found:
            first = min(found, key=lambda a: (a["year"], VENUE_KEYS.index(a["venue"])))
            r["later"] = f"{VENUE_NAME[first['venue']]} {first['year']}"


def tally(records):
    out = {v: dict.fromkeys(["accepted", *NOT_ACCEPTED, "not_accepted", "submitted", "own_page", "official"], 0)
           for v in VENUE_KEYS}
    for r in records:
        t = out[r["venue"]]
        t[r["status"]] += 1
        t["submitted"] += 1
        if r["status"] in NOT_ACCEPTED:
            t["not_accepted"] += 1
        if r["status"] == "accepted":
            t["own_page" if r.get("unofficial") else "official"] += 1
    return out


def summary(records, acc, counts_from=None):
    years = []
    for y in YEARS:
        in_year = [r for r in records if r["year"] == y]
        t = tally(in_year)
        for v in VENUE_KEYS:
            t[v]["available"] = (v, y) in acc.available
            t[v]["held"] = held(v, y)
            t[v]["provisional"] = (v, y) in acc.provisional
        own = sum(v["own_page"] for v in t.values())
        accepted = sum(r["status"] == "accepted" for r in in_year)
        years.append({"year": y, "counts": counts_from is None or y >= counts_from, "venues": t,
                      "accepted": accepted, "own_page": own, "official": accepted - own})
    accepted = sum(r["status"] == "accepted" for r in records)
    own = sum(bool(r.get("unofficial")) for r in records if r["status"] == "accepted")
    return {"accepted": accepted, "own_page": own, "official": accepted - own, "venues": tally(records),
            "years": years}


def split_topic(label):
    area, _, sub = label.partition("->") if "->" in label else label.partition("/")
    area = area.strip()
    return AREA_ALIAS.get(area, area), sub.strip()


def same_person(a, b):
    a, b = norm_name(a).split(), norm_name(b).split()
    return len(a) == len(b) and all(x == y or (len(x) == 1 and y.startswith(x)) or (len(y) == 1 and x.startswith(y))
                                    for x, y in zip(a, b))


def distinct_people(names):
    groups, keys = [], {}
    for name in names:
        group = next((g for g in groups if any(name_key(n) == name_key(name) or same_person(n, name) for n in g)),
                     None)
        if group is None:
            group = []
            groups.append(group)
        group.append(name)
    for group in groups:
        for name in group:
            keys[name] = name_key(group[0])
    return keys


def collaboration(person, counted, workshop=()):
    papers = list(counted)
    accepted_sizes = []
    sizes, foreign, own, other_vn, everyone, elsewhere, abroad = [], [], [], [], set(), set(), set()
    other_inst = []
    domestic = []
    areas, topics = collections.Counter(), collections.Counter()
    who = distinct_people([a["name"] for r in papers for a in r["people"]])
    for r in papers:
        me = r["self"]
        if me is None:
            me = next((i for i, a in enumerate(r["people"]) if norm_name(a["name"]) in person["variants"]), None)
        others = [a for i, a in enumerate(r["people"]) if i != me]
        sizes.append(len(others) if me is not None else max(len(others) - 1, 0))
        if r["status"] == "accepted":
            accepted_sizes.append(sizes[-1])
        if me is not None:
            everyone.update(who[a["name"]] for a in others)
        if me is not None and any(a["aff"] for a in r["people"]):
            outside = [a for a in others if a["aff"] and not vn_institutions(a["aff"])]
            foreign.append(len(outside))
            own.append(sum(1 for a in others if same_institution(a["aff"], person)))
            other_inst.append(sum(1 for a in others if a["aff"] and not same_institution(a["aff"], person)))
            domestic.append(sum(1 for a in others if vn_institutions(a["aff"])))
            other_vn.append(sum(1 for a in others if vn_institutions(a["aff"]) and not same_institution(a["aff"], person)))
            abroad.update(who[a["name"]] for a in outside)
            elsewhere.update(who[a["name"]] for a in others if a["aff"] and not same_institution(a["aff"], person))
        if r["topic"]:
            area, sub = split_topic(r["topic"])
            areas[area] += 1
            topics[(area, sub)] += 1

    def mean(xs):
        return f"{sum(xs) / len(xs):.1f}" if xs else ""

    widest = list(sizes)
    for r in workshop:
        names = [a["name"] for a in r["people"]]
        mine = sum(1 for a in names if norm_name(a) in person["variants"])
        widest.append(len(names) - max(mine, 1) if names else 0)

    return {
        "papers": len(papers), "avg_coauthors": mean(sizes), "distinct_coauthors": len(everyone),
        "min_coauthors": min(accepted_sizes) if accepted_sizes else "", "max_coauthors": max(widest) if widest else "",
        "papers_with_affiliations": len(foreign), "avg_foreign": mean(foreign),
        "avg_same_institution": mean(own), "avg_other_vietnam": mean(other_vn), "avg_other_institution": mean(other_inst), "avg_domestic": mean(domestic),
        "elsewhere": len(elsewhere) if foreign else "", "elsewhere_abroad": len(elsewhere & abroad),
        "elsewhere_vietnam": len(elsewhere - abroad),
        "papers_with_topic": sum(areas.values()), "topic_areas": len(areas) if areas else "",
        "topic_count": len(topics) if topics else "",
        "areas": [{"area": a, "papers": n} for a, n in areas.most_common()],
        "topics": [{"area": a, "topic": t, "papers": n} for (a, t), n in sorted(topics.items(), key=lambda x: (-x[1], x[0]))],
    }


def authorship(records, institution):
    accepted = [r for r in records if r["status"] == "accepted"]
    judged = [r for r in accepted if any(a["aff"] for a in r["people"])]

    def table(rows):
        years = [{"year": y, "venues": {v: sum(1 for r in rows if (r["venue"], r["year"]) == (v, y)) for v in VENUE_KEYS},
                  "total": sum(1 for r in rows if r["year"] == y)} for y in YEARS]
        return {"years": years, "venues": {v: sum(1 for r in rows if r["venue"] == v) for v in VENUE_KEYS},
                "total": len(rows)}

    def at_home(a):
        return same_institution(a["aff"], institution)

    majority = [r for r in judged if 2 * sum(at_home(a) for a in r["people"]) > len(r["people"])]
    first = [r for r in judged if at_home(r["people"][0])]
    by_year = [{"year": y, "accepted": sum(r["year"] == y for r in accepted), "judged": sum(r["year"] == y for r in judged),
                "majority": sum(r["year"] == y for r in majority), "first": sum(r["year"] == y for r in first)}
               for y in YEARS]
    return {"majority": table(majority), "first_author": table(first), "judged": len(judged),
            "unknown": len(accepted) - len(judged), "by_year": by_year}


AUTHOR_CHART_TEXT = {
    "en": {"first": "First author from {inst}", "majority": "Most authors from {inst}",
           "first_other": "First author elsewhere", "majority_other": "Most authors elsewhere",
           "unknown": "Affiliations not known yet", "aria": "Accepted papers per year: {what}",
           "tip": "{year}: {n} {what}"},
    "vi": {"first": "Tác giả đầu cùng {inst}", "majority": "Đa số tác giả cùng {inst}",
           "first_other": "Tác giả đầu ở đơn vị khác", "majority_other": "Đa số tác giả ở đơn vị khác",
           "unknown": "Chưa rõ đơn vị", "aria": "Bài được nhận theo năm: {what}",
           "tip": "{year}: {n} bài {what}"},
}


def authorship_svg(by_year, kind, inst, counts_from=None, lang="en"):
    w = AUTHOR_CHART_TEXT[lang]
    width, height, left, right, top, bottom = 640, 260, 40, 12, 46, 30
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max((r["accepted"] for r in by_year), default=0)
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100) if peak / s <= 5)
    top_value = max(step, step * -(-peak // step))
    base = top + plot_h
    labels = [("own-inst", w[kind].format(inst=inst)), ("other-inst", w[kind + "_other"]), ("unjudged", w["unknown"])]
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
           f'aria-label="{html.escape(w["aria"].format(what=labels[0][1]))}">']
    x = left
    for cls, text in labels:
        out.append(f'<rect class="{cls}" x="{x}" y="8" width="12" height="12"/>'
                   f'<text class="label" x="{x + 18}" y="18">{html.escape(text)}</text>')
        x += 30 + 6.4 * len(text)
    value = 0
    while value <= top_value:
        y = base - value / top_value * plot_h
        out.append(f'<line class="{"axis" if value == 0 else "grid"}" x1="{left}" y1="{y:.1f}" x2="{width - right}" '
                   f'y2="{y:.1f}"/><text class="tick" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{value}</text>')
        value += step
    band = plot_w / len(by_year)
    bar = min(24, band * 0.5)
    for k, r in enumerate(by_year):
        cx = left + band * (k + 0.5)
        counts = counts_from is None or r["year"] >= counts_from
        out.append(f'<text class="{"tick" if counts else "tick off"}" x="{cx:.1f}" y="{base + 18}" '
                   f'text-anchor="middle">{r["year"]}</text>')
        if not counts or not r["accepted"]:
            continue
        home = r[kind]
        parts = [(cls, v, text) for (cls, text), v in zip(labels, (home, r["judged"] - home, r["accepted"] - r["judged"])) if v > 0]
        low = base
        for n, (cls, v, text) in enumerate(parts):
            high = low - v / top_value * plot_h
            h = max(low - high - (2 if n else 0), 0.5)
            y, xx = low - (2 if n else 0) - h, cx - bar / 2
            rnd = min(4, h) if n == len(parts) - 1 else 0
            shape = (f'M{xx:.1f},{y + h:.1f} V{y + rnd:.1f} Q{xx:.1f},{y:.1f} {xx + rnd:.1f},{y:.1f} H{xx + bar - rnd:.1f} '
                     f'Q{xx + bar:.1f},{y:.1f} {xx + bar:.1f},{y + rnd:.1f} V{y + h:.1f} Z')
            out.append(f'<path class="{cls}" d="{shape}"><title>{html.escape(w["tip"].format(year=r["year"], n=v, what=text[:1].lower() + text[1:]))}</title></path>')
            low = high
        out.append(f'<text class="value" x="{cx:.1f}" y="{low - 6:.1f}" text-anchor="middle">{r["accepted"]}</text>')
    out.append("</svg>")
    return "".join(out)


def authorship_charts(entry, inst, counts_from=None):
    a = entry["authorship"] if "authorship" in entry else entry
    return {kind: {"svg": authorship_svg(a["by_year"], kind, inst, counts_from, "en"),
                   "svg_vi": authorship_svg(a["by_year"], kind, inst, counts_from, "vi")} for kind in ("first", "majority")}


INSTITUTION_CHART_TEXT = {"en": {"inst": "the institution", "aria": "Accepted papers per institution: {what}",
                                  "tip": "{name}: {n} {what}"},
                          "vi": {"inst": "trường", "aria": "Bài được nhận theo trường: {what}", "tip": "{name}: {n} bài {what}"}}


CUP_PATH = ("M7 3h10v2h3v3a4 4 0 0 1-4 4h-.3A5 5 0 0 1 13 14.9V18h3v2H8v-2h3v-3.1A5 5 0 0 1 8.3 12H8a4 4 0 0 1-4-4V5h3V3z"
            "m0 4H6v1a2 2 0 0 0 1 1.7V7zm10 0v2.7A2 2 0 0 0 18 8V7h-1z")


def podium(values):
    top = sorted({v for v in values if v}, reverse=True)[:3]
    return [("gold", "silver", "bronze")[top.index(v)] if v in top else None for v in values]


def institution_svg(institutions, kind, peak, lang="en"):
    w, t = AUTHOR_CHART_TEXT[lang], INSTITUTION_CHART_TEXT[lang]
    width, name_w, right, top, row_h, bar_h = 640, 96, 64, 34, 26, 14
    labels = [("own-inst", w[kind].format(inst=t["inst"])), ("other-inst", w[kind + "_other"]), ("unjudged", w["unknown"])]
    def home_of(i):
        return i.get("authorship", i)["majority" if kind == "majority" else "first_author"]["total"]

    institutions = sorted(institutions, key=lambda i: (-home_of(i), -i["accepted"], i["short"]))
    height = top + row_h * len(institutions) + 4
    scale = (width - name_w - right) / (peak or 1)
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
           f'aria-label="{html.escape(t["aria"].format(what=labels[0][1]))}">']
    x = 0
    for cls, text in labels:
        out.append(f'<rect class="{cls}" x="{x}" y="8" width="12" height="12"/>'
                   f'<text class="label" x="{x + 18}" y="18">{html.escape(text)}</text>')
        x += 30 + 6.4 * len(text)
    cups = podium([home_of(i) for i in institutions])
    for k, i in enumerate(institutions):
        y = top + k * row_h
        name = i["name_vi"] if lang == "vi" else i["name"]
        a, home = i.get("authorship", i), home_of(i)
        if cups[k]:
            out.append(f'<path class="cup-{cups[k]}" transform="translate(2 {y - 1}) scale(0.68)" d="{CUP_PATH}"/>')
        out.append(f'<text class="value" x="{name_w - 8}" y="{y + bar_h - 2}" text-anchor="end">'
                   f'<title>{html.escape(name)}</title>{html.escape(i["short"])}</text>')
        parts = [(cls, v, text) for (cls, text), v in zip(labels, (home, a["judged"] - home, i["accepted"] - a["judged"])) if v > 0]
        xx = name_w
        for n, (cls, v, text) in enumerate(parts):
            seg = max(v * scale - (2 if n < len(parts) - 1 else 0), 1)
            tip = t["tip"].format(name=name, n=v, what=text[:1].lower() + text[1:])
            out.append(charts._bar(cls, xx, y, seg, bar_h, tip, round_end=n == len(parts) - 1))
            xx += seg + 2
        out.append(f'<text class="value" x="{xx + 4:.1f}" y="{y + bar_h - 2}">{home} / {i["accepted"]}</text>')
    out.append(f'<line class="axis" x1="{name_w}" y1="{top - 4}" x2="{name_w}" y2="{height - 4}"/></svg>')
    return "".join(out)


def institution_charts(institutions):
    shown = [i for i in institutions if i["accepted"]]
    peak = max((i["accepted"] for i in shown), default=0)
    out = {kind: {"svg": institution_svg(shown, kind, peak, "en"), "svg_vi": institution_svg(shown, kind, peak, "vi")}
           for kind in ("first", "majority")}
    out["none"] = [i["slug"] for i in institutions if not i["accepted"]]
    return out


def unique(records):
    seen = {}
    for r in records:
        seen.setdefault((r["venue"], r["year"], norm_title(r["title"])), r)
    return list(seen.values())


def ai_key(venue, year, title):
    return f"{venue}-{year}-{norm_title(title)[:40]}"


def review_scores(url):
    path = JSON_DIR / "reviews.json"
    if not hasattr(review_scores, "table"):
        review_scores.table = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    m = re.search(r"openreview\.net/forum\?id=([\w-]+)", url or "")
    pairs = review_scores.table.get(m.group(1), []) if m else []
    return ", ".join(f"{s}({c})" if c is not None else str(s) for s, c in pairs)


OTD_SCORES = WORK / "opentextdetector.json"


def write_otd_scores(entries):
    scores = json.loads(OTD_SCORES.read_text(encoding="utf-8")) if OTD_SCORES.exists() else {}
    out = {}
    for e in entries:
        m = re.search(r"openreview\.net/forum\?id=([\w-]+)", e["url"] or "")
        if m and m.group(1) in scores:
            s = scores[m.group(1)]
            out[e["ai_key"]] = {"pct": round(100 * s["flagged"] / s["sentences"], 1), "flagged": s["flagged"],
                                "sentences": s["sentences"], "source": s["source"]}
    if out:
        write_json(DATA / "otd_scores.json", out)


def submission_id(url):
    path = JSON_DIR / "submission_numbers.json"
    if not hasattr(submission_id, "table"):
        submission_id.table = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    m = re.search(r"openreview\.net/forum\?id=([\w-]+)", url or "")
    return submission_id.table.get(m.group(1), "") if m else ""


def rank_keys_without(counted, baseline):
    rest = [r for r in counted if not any(r.get("potential") if b == "potential" else (r["venue"], r["year"]) == b
                                          for b in baseline)]
    acc = [r for r in rest if r["status"] == "accepted"]
    main = [r for r in rest if r.get("track", "main") == "main"]
    return {"score": round(sum(1 / max(len(r["authors"]), 1) for r in acc), 2), "accepted": len(acc),
            "score_recent": round(sum(1 / max(len(r["authors"]), 1) for r in acc if is_recent(r["venue"], r["year"])), 2),
            "official": sum(1 for r in acc if not r.get("unofficial")),
            "shown": bool(acc),
            "iclr_submitted": sum(1 for r in main if r["venue"] == "iclr"), "submitted": len(main)}


def page_entry(r, people=None):
    e = {"year": r["year"], "venue": r["venue"], "venue_name": VENUE_NAME[r["venue"]], "title": nice_title(r["title"]),
         "ai_key": ai_key(r["venue"], r["year"], r["title"]),
         "url": r["url"], "status": r["status"], "status_label": STATUS_LABEL[r["status"]], "pres": r["pres"],
         "authors": ", ".join(r["authors"]), "match": r["match"], "note": r.get("note", ""),
         "reason": r.get("reason", ""), "later": r.get("later", ""), "unofficial": bool(r.get("unofficial")),
         "workshop": r.get("workshop", ""), "_authors": list(r["authors"]), "potential": bool(r.get("potential")), "decided": bool(r.get("decided"))}
    u = under_review_entry(r["url"])
    m = review_means(r["url"]) if r["venue"] == "iclr" and r["year"] == LAST_YEAR and r["status"] == "accepted" else None
    e["spotlight_mean"] = round(m[0], 2) if m and round(m[0], 2) >= SPOTLIGHT_SCORE and not r.get("pres") else None
    e["reviews"] = review_scores(r["url"]) or ", ".join(f"{a}({b})" for a, b in (u or {}).get("reviews") or [])
    if people is not None:
        e["professors"] = people
        e["sub_id"] = submission_id(r["url"])
        if u:
            e["sub_id"] = e["sub_id"] or u.get("number") or ""
            e["chance"], e["chance_text"], e["ai"] = u.get("chance"), u.get("chance_text"), u.get("ai")
            e["forum"] = u["forum"]
    return e


_UR_BY_FORUM = None


def under_review_entry(url):
    global _UR_BY_FORUM
    if _UR_BY_FORUM is None:
        path = WORK / "under_review.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        _UR_BY_FORUM = {p["forum"]: p for p in data.get("papers", []) + data.get("outside", [])}
    m = re.search(r"openreview\.net/forum\?id=([\w-]+)", url or "")
    return _UR_BY_FORUM.get(m.group(1)) if m else None


def paper_order(r):
    return -r["year"], VENUE_KEYS.index(r["venue"]), r["title"].lower()


def review_means(url):
    review_scores(url)
    m = re.search(r"openreview\.net/forum\?id=([\w-]+)", url or "")
    pairs = review_scores.table.get(m.group(1), []) if m else []
    pairs = pairs or [tuple(x) for x in (under_review_entry(url) or {}).get("reviews") or []]
    if not pairs:
        return None
    confs = [c for _, c in pairs if c is not None]
    return sum(s for s, _ in pairs) / len(pairs), sum(confs) / len(confs) if confs else 0


_CHANCES = None


def iclr_chances():
    global _CHANCES
    if _CHANCES is None:
        path = WORK / "under_review.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        _CHANCES = {p["forum"]: float(p["chance"]) for p in data.get("papers", []) + data.get("outside", [])
                    if p.get("chance") is not None}
    return _CHANCES


def decision_order(r):
    date = DECISION_DATES.get(r["venue"], {}).get(r["year"], "9999")
    means = review_means(r.get("url"))
    chance = iclr_chances().get((r.get("url") or "").rsplit("id=", 1)[-1])
    return ([-ord(c) for c in date], VENUE_KEYS.index(r["venue"]), chance is None, -(chance or 0), means is None,
            -(means or (0, 0))[0], -(means or (0, 0))[1], r["title"].lower())


def projection(p):
    i = p["venues"]["iclr"]
    submitted, accepted = (i["submitted"], i["accepted"]) if p["iclr_complete"] else (0, 0)
    ratio = (submitted + 1) / (accepted + 1)
    rows = []
    for y in p["years"]:
        if not y["counts"]:
            rows.append({"year": y["year"], "counts": False})
            continue
        iclr = y["venues"]["iclr"]
        other = sum(c["not_accepted"] for v, c in y["venues"].items() if v != "iclr")
        known = (iclr["not_accepted"] if p["iclr_complete"] else 0) + other
        elsewhere = y["accepted"] - (iclr["accepted"] if p["iclr_complete"] else 0)
        estimated = max(elsewhere * (ratio - 1) - other, 0)
        rows.append({"year": y["year"], "counts": True, "accepted": y["accepted"], "iclr_not_accepted": known,
                     "estimated": estimated, "total": y["accepted"] + known + estimated})
    counted = [r for r in rows if r["counts"]]
    if not any(r["total"] for r in counted):
        return None
    out = {"basis": "own" if submitted else "none", "ratio": f"{ratio:.1f}",
           "ratio_submitted": submitted, "ratio_accepted": accepted,
           "accepted": sum(r["accepted"] for r in counted), "total": f"{sum(r['total'] for r in counted):.0f}",
           "estimated": f"{sum(r['estimated'] for r in counted):.0f}",
           "svg": projection_svg(p["name"], rows), "svg_vi": projection_svg(p["name"], rows, "vi")}
    out["recorded"] = sum(r["iclr_not_accepted"] for r in counted)
    out["rows"] = [{**r, "estimated": f"{r['estimated']:.0f}", "total": f"{r['total']:.0f}"} if r["counts"] else r
                   for r in rows]
    return out


ICLR_TO_4 = {
    2020: {1: 1, 3: 2, 6: 3, 8: 3},
    2021: {1: 1, 2: 1, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3, 8: 3, 9: 4, 10: 4},
    2022: {1: 1, 3: 2, 5: 2, 6: 3, 8: 3, 10: 4},
    2023: {1: 1, 3: 2, 5: 2, 6: 3, 8: 3, 10: 4},
    2024: {1: 1, 3: 2, 5: 2, 6: 3, 8: 3, 10: 4},
    2025: {1: 1, 3: 2, 5: 2, 6: 3, 8: 3, 10: 4},
    2026: {0: 1, 2: 2, 4: 2, 6: 3, 8: 3, 10: 4},
}


def iclr_mean4(r):
    m = re.search(r"openreview\.net/forum\?id=([\w-]+)", r.get("url") or "")
    review_scores(r.get("url"))
    pairs = (review_scores.table.get(m.group(1), []) if m else []) or [tuple(x) for x in (under_review_entry(r.get("url")) or {}).get("reviews") or []]
    if not pairs:
        return None
    scale = ICLR_TO_4.get(r["year"])
    scores = [scale[s] for s, _ in pairs] if scale else [s for s, _ in pairs]
    return sum(scores) / len(scores)


def avg_of(recs):
    seen, means = set(), []
    for r in recs:
        k = r.get("url") or r["title"]
        if k in seen:
            continue
        seen.add(k)
        m = iclr_mean4(r)
        if m is not None:
            means.append(m)
    v = round(sum(means) / len(means), 2) if means else None
    return v, charts.violet(v) if v is not None else 0


ICLR_AREAS = json.loads((JSON_DIR / "iclr_primary_areas.json").read_text(encoding="utf-8"))
AREA_TOPIC = json.loads((JSON_DIR / "iclr_area_topics.json").read_text(encoding="utf-8"))
TOPIC_TITLES = {t["key"]: (t["title"], t["title_vi"]) for t in
                json.loads((FRONTEND / "data" / "challenge_topics.json").read_text(encoding="utf-8"))["topics"]}
ENTROPY_MIN = 2


PAPER_TOPICS = json.loads((JSON_DIR / "paper_topics.json").read_text(encoding="utf-8"))
EXTRA_TOPICS = {}


def paper_topic(r):
    m = re.search(r"id=([\w-]+)", r.get("url") or "")
    if r["venue"] == "iclr" and m:
        k = AREA_TOPIC.get(ICLR_AREAS.get(m.group(1), "").lower().strip())
        if k:
            return k
    key = f"{r['venue']}{r['year']}-{slugify(r['title'])[:60]}"
    return PAPER_TOPICS.get(key) or EXTRA_TOPICS.get(key)


def topic_entropy(recs):
    seen, keys = set(), []
    for r in recs:
        u = r.get("url") or r["title"]
        if u in seen:
            continue
        seen.add(u)
        k = paper_topic(r)
        if k:
            keys.append(k)
    n = len(keys)
    if n < ENTROPY_MIN:
        return None
    c = collections.Counter(keys)
    h = abs(round(-sum(v / n * math.log(v / n) for v in c.values()) / math.log(min(n, len(TOPIC_TITLES))), 2))
    mix = c.most_common()
    return {"value": h, "alpha": round(min(max(h, 0.1), 1), 2), "papers": n,
            "mix": " · ".join(f"{TOPIC_TITLES[k][0]} {v}" for k, v in mix),
            "mix_vi": " · ".join(f"{TOPIC_TITLES[k][1]} {v}" for k, v in mix)}


def iclr_view(professors, acc):
    def exact(recs):
        won = [r for r in recs if r["status"] == "accepted"]
        out = recent_totals({**p, "projection": None}, recs)
        out["rejected_estimated"] = out["rejected"]
        out["acceptance_rate"] = round(100 * len(won) / len(recs)) if recs else None
        return out
    rows = []
    for p in professors:
        recs = p.pop("_iclr")
        if not recs:
            continue
        now = [r for r in recs if r["year"] == LAST_YEAR]
        won = [r for r in recs if r["status"] == "accepted"]
        row = {k: v for k, v in p.items() if k not in ("accepted_papers", "not_accepted_papers", "excluded_papers",
                                                        "workshop_papers", "collab", "authorship", "projection")}
        row.update(summary(recs, acc, p["vn_since"] or None))
        total = exact(recs)
        row["score"], row["score_areas"] = total["score"], total["score_areas"]
        row["rejected_estimated"], row["acceptance_rate"] = total["rejected_estimated"], total["acceptance_rate"]
        row["recent"] = exact(now)
        row["projection"] = {"basis": "own"}
        row["awards"] = award_counts([page_entry(r) for r in won])
        row["avg_review"], row["avg_alpha"] = avg_of(recs)
        row["recent"]["avg_review"], row["recent"]["avg_alpha"] = avg_of(now)
        row["entropy"], row["recent"]["entropy"] = topic_entropy(recs), topic_entropy(now)
        new = p["rank_before"] is None
        row["rank_before"] = row["rank_before_recent"] = None if new else 1
        row["rank_change"] = row["rank_change_recent"] = 0
        rows.append(row)
    rows.sort(key=lambda p: (-p["score"], -p["accepted"], -p["official"], -p["venues"]["iclr"]["submitted"], p["name"]))
    award_order(rows)
    return rows


def recent_totals(p, recs):
    complete = p["iclr_complete"]
    i = p["venues"]["iclr"]
    submitted, accepted = (i["submitted"], i["accepted"]) if complete else (0, 0)
    ratio = (submitted + 1) / (accepted + 1)
    acc = [r for r in recs if r["status"] == "accepted"]
    own = sum(1 for r in acc if r.get("unofficial"))
    out = {"score": round(sum(1 / max(len(r["authors"]), 1) for r in acc), 2), "accepted": len(acc),
           "score_areas": {g["name"]: round(sum(1 / max(len(r["authors"]), 1) for r in acc if r["venue"] in g["venues"]), 4)
                           for g in VENUE_GROUPS},
           "own_page": own, "official": len(acc) - own,
           "rejected": sum(1 for r in recs if r["status"] in NOT_ACCEPTED),
           "rejected_estimated": None, "acceptance_rate": None}
    if not p["projection"]:
        return out
    estimated = 0.0
    for y in {r["year"] for r in recs}:
        ys = [r for r in recs if r["year"] == y]
        other = sum(1 for r in ys if r["venue"] != "iclr" and r["status"] in NOT_ACCEPTED)
        iclr = sum(1 for r in ys if r["venue"] == "iclr" and r["status"] in NOT_ACCEPTED) if complete else 0
        elsewhere = sum(1 for r in ys if r["status"] == "accepted" and not (complete and r["venue"] == "iclr"))
        estimated += iclr + other + max(elsewhere * (ratio - 1) - other, 0)
    out["rejected_estimated"] = round(estimated)
    total = out["accepted"] + out["rejected_estimated"]
    if total:
        out["acceptance_rate"] = round(100 * out["accepted"] / total)
    return out


def overview(professors, acc):
    years = {y: {"accepted": 0, "recorded": 0, "estimated": 0.0} for y in YEARS}
    for p in professors:
        for r in (p["projection"] or {}).get("rows", []):
            if r["counts"]:
                years[r["year"]]["accepted"] += r["accepted"]
                years[r["year"]]["recorded"] += r["iclr_not_accepted"]
                years[r["year"]]["estimated"] += float(r["estimated"])
    rows = [{"year": y, **v, "estimated": round(v["estimated"])} for y, v in years.items()]
    total = {k: sum(r[k] for r in rows) for k in ("accepted", "recorded", "estimated")}
    provisional = sorted({y for v, y in acc.provisional})
    keys = ["accepted", "recorded", "estimated"]
    out = {
        "total": total, "rows": rows, "provisional": provisional,
    }
    for lang, suffix in (("en", ""), ("vi", "_vi")):
        w = CHART_TEXT[lang]
        named = [("acc", w["s_acc"]), ("not", w["s_not"]), ("est", w["s_est"])]
        out["pie" + suffix] = charts.pies(w["pie_label"], [("", [(c, n, total[k]) for (c, n), k in zip(named, keys)])], fit=True)
        out["stack" + suffix] = charts.stacked_area(
            w["stack_label"], YEARS, [(c, n, [r[k] for r in rows]) for (c, n), k in zip(named, keys)],
            provisional=provisional, short={w["s_not"]: w["short_not"], w["s_est"]: w["short_est"]},
            words={"total": w["total"], "incomplete": w["incomplete"]})
        area_of = {v: g["key"] for g in VENUE_GROUPS for v in g["venues"]}
        per = {g["key"]: [0] * len(YEARS) for g in VENUE_GROUPS}
        for p in professors:
            for e in p["accepted_papers"]:
                if e["year"] in YEARS:
                    per[area_of[e["venue"]]][YEARS.index(e["year"])] += 1
        out["areas" + suffix] = charts.stacked_area(
            w["areas_label"], YEARS, [(f"ar-{g['key']}", g["name"], per[g["key"]]) for g in VENUE_GROUPS],
            words={"total": w["total"], "incomplete": w["incomplete"]})
        out["cdf" + suffix] = charts.cdf(w["cdf_label"], [p["score"] for p in professors if p["accepted"]],
                                         {"x": w["cdf_x"], "tip": w["cdf_tip"]})
        out["ent" + suffix] = charts.cdf(w["ent_label"], [p["entropy"]["value"] for p in professors if p.get("entropy")], {"x": w["ent_x"], "tip": w["ent_tip"], "step": 0.25, "top": 1, "cls": " ent"})
    return out


def iclr_overview(professors, rows):
    seen, per = set(), {y: {"accepted": 0, "recorded": 0} for y in YEARS}
    for p in professors:
        for e in p["accepted_papers"] + p["not_accepted_papers"]:
            k = (e["url"] or e["title"]).lower()
            if e["venue"] != "iclr" or e["year"] not in per or k in seen:
                continue
            seen.add(k)
            per[e["year"]]["accepted" if e["status"] == "accepted" else "recorded"] += 1
    now = per[LAST_YEAR]
    every = {k: sum(per[y][k] for y in YEARS) for k in ("accepted", "recorded")}
    out = {"total": now, "all": every}
    for lang, suffix in (("en", ""), ("vi", "_vi")):
        w = CHART_TEXT[lang]
        named = [("acc", w["s_acc"]), ("not", w["s_not"])]
        out["pie" + suffix] = charts.pies(w["pie_label_iclr"], [("", [(c, n, now[k]) for (c, n), k in zip(named, ("accepted", "recorded"))])], fit=True)
        out["stack" + suffix] = charts.stacked_area(
            w["stack_label_iclr"], YEARS, [(c, n, [per[y][k] for y in YEARS]) for (c, n), k in zip(named, ("accepted", "recorded"))],
            short={w["s_not"]: w["short_not"]}, words={"total": w["total"], "incomplete": w["incomplete"]})
        out["cdf" + suffix] = charts.cdf(w["cdf_label_iclr"], [r["recent"]["score"] for r in rows if r["recent"]["accepted"]],
                                         {"x": w["cdf_x"], "tip": w["cdf_tip"]})
        out["ent" + suffix] = charts.cdf(w["ent_label"], [r["recent"]["entropy"]["value"] for r in rows if r["recent"].get("entropy")], {"x": w["ent_x"], "tip": w["ent_tip"], "step": 0.25, "top": 1, "cls": " ent"})
        out["ent_all" + suffix] = charts.cdf(w["ent_label"], [r["entropy"]["value"] for r in rows if r.get("entropy")], {"x": w["ent_x"], "tip": w["ent_tip"], "step": 0.25, "top": 1, "cls": " ent"})
        out["hist" + suffix] = charts.histogram(w["hist_label"], [r["recent"]["avg_review"] for r in rows if r["recent"]["avg_review"] is not None],
                                                {"x": w["hist_x"], "tip": w["hist_tip"], "median": w["hist_median"]})
        out["pie_all" + suffix] = charts.pies(w["pie_label_iclr"], [("", [(c, n, every[k]) for (c, n), k in zip(named, ("accepted", "recorded"))])], fit=True)
        out["cdf_all" + suffix] = charts.cdf(w["cdf_label_iclr"], [r["score"] for r in rows if r["accepted"]],
                                             {"x": w["cdf_x"], "tip": w["cdf_tip"]})
        out["hist_all" + suffix] = charts.histogram(w["hist_label"], [r["avg_review"] for r in rows if r["avg_review"] is not None],
                                                    {"x": w["hist_x"], "tip": w["hist_tip"], "median": w["hist_median"]})
    return out


CHART_TEXT = {
    "en": {"aria": "Papers submitted and accepted per year by {name}; the numbers are in the table below",
           "acc": "Accepted", "not": "Rejected, recorded", "est": "Rejected elsewhere, estimated",
           "tip_acc": "{n} accepted", "tip_not": "{n} rejected, recorded", "tip_est": "about {n} rejected elsewhere (estimate)",
           "about": "about ", "pie_label": "Accepted, recorded rejected and estimated rejected papers, all listed professors",
           "pie_title": "All years and venues", "stack_label": "Accepted, recorded rejected and estimated rejected papers per year",
           "s_acc": "accepted", "s_not": "rejected, recorded", "s_est": "rejected elsewhere, estimated",
           "short_not": "recorded", "short_est": "estimated", "total": "total", "incomplete": "list still being completed",
           "cdf_label": "Cumulative distribution of the CSRankings scores of professors with an accepted paper",
           "cdf_x": "CSRankings score", "cdf_tip": "{count} professors ({share}) score {score} or less",
           "areas_label": "Accepted papers per year in each area (AI, ML, CV, NLP, Rob), all listed professors",
           "pie_label_iclr": "Accepted and rejected ICLR papers of this year, all listed professors",
           "stack_label_iclr": "Accepted and rejected ICLR papers per year, all listed professors",
           "cdf_label_iclr": "Cumulative distribution of this year's ICLR scores of professors with an accepted paper",
           "hist_label": "Professors by their average ICLR review score this year", "hist_x": "Average review score",
           "hist_tip": "{count} professor(s) with an average from {lo} to {hi}", "hist_median": "Median {score}",
           "ent_label": "Cumulative distribution of topic entropy, professors with at least 2 papers", "ent_x": "Topic entropy",
           "ent_tip": "{count} professors ({share}) have topic entropy {score} or less"},
    "vi": {"aria": "Số bài nộp và được nhận theo năm của {name}; số liệu ở bảng bên dưới",
           "acc": "Được nhận", "not": "Bị từ chối, đếm được", "est": "Bị từ chối ở nơi khác, ước tính",
           "tip_acc": "{n} bài được nhận", "tip_not": "{n} bài bị từ chối, đếm được", "tip_est": "khoảng {n} bài bị từ chối ở nơi khác (ước tính)",
           "about": "~", "pie_label": "Bài được nhận, bị từ chối đếm được và bị từ chối ước tính, tất cả giảng viên trong danh sách",
           "pie_title": "Mọi năm và hội nghị", "stack_label": "Bài được nhận, bị từ chối đếm được và ước tính theo năm",
           "s_acc": "được nhận", "s_not": "bị từ chối, đếm được", "s_est": "bị từ chối ở nơi khác, ước tính",
           "short_not": "đếm được", "short_est": "ước tính", "total": "tổng", "incomplete": "danh sách còn đang bổ sung",
           "cdf_label": "Phân bố tích luỹ điểm CSRankings của các giảng viên đã có bài được nhận",
           "cdf_x": "Điểm CSRankings", "cdf_tip": "{count} giảng viên ({share}) có điểm từ {score} trở xuống",
           "areas_label": "Số bài được nhận theo từng năm ở mỗi lĩnh vực (AI, ML, CV, NLP, Rob), tính chung các giảng viên",
           "pie_label_iclr": "Bài ICLR năm nay được nhận và bị từ chối, tất cả giảng viên trong danh sách",
           "stack_label_iclr": "Bài ICLR được nhận và bị từ chối theo năm, tất cả giảng viên trong danh sách",
           "cdf_label_iclr": "Phân bố tích luỹ điểm ICLR năm nay của các giảng viên đã có bài được nhận",
           "hist_label": "Số giảng viên theo điểm phản biện ICLR trung bình năm nay", "hist_x": "Điểm phản biện trung bình",
           "hist_tip": "{count} giảng viên có điểm trung bình từ {lo} đến {hi}", "hist_median": "Trung vị {score}",
           "ent_label": "Phân bố tích luỹ Topic entropy của các giảng viên có từ 2 bài trở lên", "ent_x": "Topic entropy",
           "ent_tip": "{count} giảng viên ({share}) có Topic entropy từ {score} trở xuống"},
}


VENUE_CHART_TEXT = {
    "en": {"aria": "Papers accepted and rejected per year at {name}", "not": "Rejected, recorded",
           "est": "Rejected, estimated", "tip_not": "{n} rejected, recorded", "tip_est": "about {n} rejected (estimate)",
           "pa": "Accepted, projected", "pr": "Rejected, projected", "tip_pa": "about {n} accepted (projected)",
           "tip_pr": "about {n} more rejected (projected)"},
    "vi": {"aria": "Số bài được nhận và bị từ chối theo năm tại {name}", "not": "Bị từ chối, đếm được",
           "est": "Bị từ chối, ước tính", "tip_not": "{n} bài bị từ chối, đếm được",
           "tip_est": "khoảng {n} bài bị từ chối (ước tính)", "pa": "Được nhận, dự báo", "pr": "Bị từ chối, dự báo",
           "tip_pa": "khoảng {n} bài được nhận (dự báo)", "tip_pr": "khoảng {n} bài bị từ chối nữa (dự báo)"},
}


ACCEPT_SCORE = 2.6
SPOTLIGHT_SCORE = 3.33


def merge_hand():
    path, hand = WORK / "under_review.json", WORK / "iclr27_hand.json"
    if not path.exists() or not hand.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    by_number = {str(p.get("number")): p for p in data["papers"]}
    for h in json.loads(hand.read_text(encoding="utf-8")):
        if str(h["number"]) in by_number:
            by_number[str(h["number"])].update(h)
        else:
            data["papers"].append(h)
    moved = {p.get("forum") for p in data["papers"]}
    data["outside"] = [p for p in data.get("outside", []) if p["forum"] not in moved]
    write_json(path, data)


def known_decisions():
    path = WORK / "iclr27_decisions_check.json"
    return {d["forum"]: d["decision"] for d in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}


def judged(p):
    decision = known_decisions().get(p["forum"])
    if decision:
        return decision.startswith("Accept")
    if not p.get("reviews"):
        return None
    return sum(r[0] for r in p["reviews"]) / len(p["reviews"]) > ACCEPT_SCORE


def likely_rejected(year):
    path = WORK / "under_review.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("year") != year:
        return None
    return sum(1 for p in data["papers"] if judged(p) is False)


def likely_accepted(year):
    path = WORK / "under_review.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("year") != year:
        return None
    return sum(1 for p in data["papers"] if judged(p))


_UNDER_REVIEW = None


def mark_decisions():
    page, path = DATA / "under_review.json", WORK / "iclr27_decisions_check.json"
    if not page.exists() or not path.exists():
        return
    known = {d["forum"]: d["decision"] for d in json.loads(path.read_text(encoding="utf-8"))}
    data = json.loads(page.read_text(encoding="utf-8"))
    for p in data.get("papers", []) + data.get("outside", []):
        d = known.get(p["forum"])
        if d:
            p["decision"] = "accepted" if d.startswith("Accept") else "rejected"
    write_json(page, data)


def potential_records(person):
    global _UNDER_REVIEW
    if _UNDER_REVIEW is None:
        path = WORK / "under_review.json"
        _UNDER_REVIEW = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"papers": []}
    known = known_decisions()
    out = []
    for p in _UNDER_REVIEW.get("papers", []):
        decision = known.get(p["forum"])
        accepted = decision.startswith("Accept") if decision else p.get("likely") == "accept"
        if person["slug"] not in {o["slug"] for o in p["professors"]} or not (accepted or decision):
            continue
        if decision:
            authors = list(p.get("authors") or [])
            out.append({"venue": "iclr", "year": _UNDER_REVIEW["year"], "track": "main", "title": p["title"],
                        "status": "accepted" if accepted else "rejected", "note": "", "pres": "", "url": f"https://openreview.net/forum?id={p['forum']}",
                        "authors": authors, "people": [{"name": a, "aff": ""} for a in authors], "self": None, "topic": "",
                        "unofficial": False, "potential": True, "decided": True,
                        "match": f"ICLR decision: {decision} (public on OpenReview); authors from "
                                 f"{p.get('source') or 'the public preprint ' + p['preprint']}, OpenReview has not shown them yet"})
            continue
        n = len(p.get("authors") or []) or 1
        tag = hashlib.sha1(p["forum"].encode()).hexdigest()[:6]
        out.append({"venue": "iclr", "year": _UNDER_REVIEW["year"], "track": "main", "title": f"redacted {tag}",
                    "status": "accepted", "note": "", "pres": "", "url": "", "authors": ["redacted"] * n,
                    "people": [{"name": "redacted", "aff": ""}] * n, "self": None, "topic": "",
                    "unofficial": True, "potential": True,
                    "match": f"potential: mean review score {p['mean']} (above {ACCEPT_SCORE}) on a submission under "
                             f"review, matched through a public preprint"})
    return out


def under_review_links(recs, shown_by_slug):
    path = WORK / "under_review.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    titles = {norm_title(r["title"]) for r, _ in recs}
    out = []
    for p in data.get("papers", []):
        people = [shown_by_slug[o["slug"]] for o in p["professors"] if o["slug"] in shown_by_slug]
        if len(people) < 2 or norm_title(p["title"]) in titles:
            continue
        rec = {"venue": "iclr", "year": data["year"], "title": f"under review {p['forum']}"}
        out += [(rec, person) for person in people]
    return out


def iclr_projection(entries, year, k=2):
    iclr = [e for e in entries if e["venue"] == "iclr"]
    def record(years):
        per, pool = collections.defaultdict(collections.Counter), collections.Counter()
        for e in iclr:
            if e["year"] in years:
                pool["sub"] += 1; pool[e["status"]] += 1
                for o in e["professors"]:
                    per[o["slug"]]["sub"] += 1; per[o["slug"]][e["status"]] += 1
        return per, pool
    wd, wd_pool = record(set(range(year - 3, year)))
    ac, ac_pool = record({year - 1})
    if not wd_pool["withdrawn"] or not ac_pool["sub"]:
        return 0.0, 0.0
    f0, a0 = wd_pool["withdrawn"] / wd_pool["sub"], ac_pool["accepted"] / ac_pool["sub"]
    accepted = rejected = 0.0
    for e in iclr:
        if e["year"] != year or e["status"] not in NOT_ACCEPTED:
            continue
        known = [o["slug"] for o in e["professors"] if ac[o["slug"]]["sub"]]
        if e["status"] != "withdrawn" or not known:
            rejected += 1
            continue
        share = sum((wd[s]["withdrawn"] + k * f0) / (wd[s]["sub"] + k) for s in known) / len(known)
        rate = sum((ac[s]["accepted"] + k * a0) / (ac[s]["sub"] + k) for s in known) / len(known)
        accepted += rate / share
        rejected += (1 - rate) / share
    return accepted, rejected


def projection_svg(name, rows, lang="en", words=None):
    width, height, left, right, top, bottom = 640, 300, 40, 12, 46, 30
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max((r["total"] for r in rows if r["counts"]), default=0)
    step = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if peak / s <= 5)
    top_value = max(step, step * -(-peak // step))
    base = top + plot_h

    def y_of(value):
        return base - value / top_value * plot_h

    w = {**CHART_TEXT[lang], **(words or {})}
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{html.escape(w["aria"].format(name=name))}">']
    x = left
    field = {"acc": "accepted", "not": "iclr_not_accepted", "est": "estimated", "pa": "projected_accepted",
             "pr": "projected_rejected"}
    for cls in ("acc", "not", "est", "pa", "pr"):
        if cls != "acc" and not any(r["counts"] and r.get(field[cls]) for r in rows):
            continue
        out.append(f'<rect class="{cls}" x="{x}" y="8" width="12" height="12"/>'
                   f'<text class="label" x="{x + 18}" y="18">{w[cls]}</text>')
        x += 30 + 6.4 * len(w[cls])
    value = 0
    while value <= top_value:
        y = y_of(value)
        out.append(f'<line class="{"axis" if value == 0 else "grid"}" x1="{left}" y1="{y:.1f}" x2="{width - right}" '
                   f'y2="{y:.1f}"/><text class="tick" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{value}</text>')
        value += step
    band = plot_w / len(rows)
    bar = min(24, band * 0.5)
    for k, r in enumerate(rows):
        cx = left + band * (k + 0.5)
        out.append(f'<text class="{"tick" if r["counts"] else "tick off"}" x="{cx:.1f}" y="{base + 18}" '
                   f'text-anchor="middle">{r["year"]}</text>')
        if not r["counts"]:
            continue
        parts = [(cls, v, text) for cls, v, text in [
            ("acc", r["accepted"], w["tip_acc"].format(n=r["accepted"])),
            ("not", r["iclr_not_accepted"], w["tip_not"].format(n=r["iclr_not_accepted"])),
            ("est", r["estimated"], w["tip_est"].format(n=f"{r['estimated']:.0f}")),
            ("pa", r.get("projected_accepted", 0), w.get("tip_pa", "").format(n=f"{r.get('projected_accepted', 0):.0f}")),
            ("pr", r.get("projected_rejected", 0), w.get("tip_pr", "").format(n=f"{r.get('projected_rejected', 0):.0f}"))]
            if v > 0]
        parts.sort(key=lambda p: ("pa", "acc", "not", "est", "pr").index(p[0]))
        low = base
        for n, (cls, v, text) in enumerate(parts):
            high = low - v / top_value * plot_h
            h = max(low - high - (2 if n else 0), 0.5)
            y, x = low - (2 if n else 0) - h, cx - bar / 2
            rnd = min(4, h) if n == len(parts) - 1 else 0
            shape = (f'M{x:.1f},{y + h:.1f} V{y + rnd:.1f} Q{x:.1f},{y:.1f} {x + rnd:.1f},{y:.1f} H{x + bar - rnd:.1f} '
                     f'Q{x + bar:.1f},{y:.1f} {x + bar:.1f},{y + rnd:.1f} V{y + h:.1f} Z')
            out.append(f'<path class="{cls}" d="{shape}"><title>{r["year"]}: {text}</title></path>')
            low = high
        if r["total"]:
            mark = "" if not (r["estimated"] or r.get("projected_rejected") or r.get("projected_accepted")) else w["about"]
            out.append(f'<text class="value" x="{cx:.1f}" y="{low - 6:.1f}" text-anchor="middle">'
                       f'{mark}{r["total"]:.0f}</text>')
    out.append("</svg>")
    return "".join(out)


def person_links(person):
    links, seen = [], set()

    def kind_of(url):
        u = url.lower()
        for pattern, kind in (("aclanthology.org", "acl"), ("dblp.org", "dblp"), ("scholar.google", "scholar"),
                              ("researchgate.net", "researchgate"), ("linkedin.com", "linkedin"), ("wikipedia.org", "wikipedia"),
                              ("openreview.net", "openreview"), ("publication", "publications")):
            if pattern in u:
                return kind
        if re.search(r"github\.io|sites\.google|users\.soict|/~|wordpress\.com|\.me/?$|\.info/?$|\.xyz/?$|haxuanson|trongld|khoadoan", u):
            return "homepage"
        return "staff" if re.search(r"\.edu\.vn|vinuni|rmit\.edu|/people/|/staff|/giang-vien|soict\.hust|math\.ac\.vn", u) else "website"

    def add(url, kind=None, label=""):
        key = re.sub(r"^https?://(www\.)?|/+$", "", (url or "").strip().lower())
        if not key or key in seen:
            return
        seen.add(key)
        text = re.sub(r"^https?://(www\.)?|/$", "", urllib.parse.unquote(url.strip()))
        links.append({"kind": kind or kind_of(url), "url": url.strip(), "label": label, "text": text})

    add(person["homepage"], {"website": "homepage"}.get(kind_of(person["homepage"] or ""), None))
    f = OPENREVIEW_RAW / f"{person['slug']}.json"
    profiles = json.loads(f.read_text(encoding="utf-8")).get("profiles", []) if f.exists() else []
    known = set()
    for pr in profiles:
        add(f"https://openreview.net/profile?id={pr['id']}", "openreview", pr["id"])
        known |= set(pr.get("usernames", []))
    for pid in person["openreview_ids"]:
        if pid not in known:
            add(f"https://openreview.net/profile?id={pid}", "openreview", pid)
    for page in person["pages"]:
        add(page)
    for pr in profiles:
        add(pr.get("homepage"), "homepage" if kind_of(pr.get("homepage") or "") == "website" else None)
        add(pr.get("dblp"), "dblp")
    return links


def write_stubs(section, items, former=None):
    folder = CONTENT / section
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.md"):
        if not old.name.startswith("_index."):
            old.unlink()
    for key, title, *vi in items:
        for suffix, name in ((".vi.md", vi[0] if vi else title), (".en.md", title)):
            alias = f"aliases: [{json.dumps(f'/{former}/{key}/')}]\n" if former else ""
            stub = f"---\ntitle: {json.dumps(name, ensure_ascii=False)}\nkey: {json.dumps(key)}\n{alias}---\n"
            (folder / f"{key}{suffix}").write_text(stub, encoding="utf-8")


COUNTRY_CODE = {"United States": "US", "Australia": "AU", "United Kingdom": "GB", "France": "FR", "Canada": "CA",
                "Japan": "JP", "Singapore": "SG", "Taiwan": "TW", "Germany": "DE", "South Korea": "KR", "Switzerland": "CH",
                "Netherlands": "NL", "Hong Kong": "HK", "China": "CN", "Finland": "FI", "Sweden": "SE", "Norway": "NO",
                "Denmark": "DK", "Belgium": "BE", "Italy": "IT", "Spain": "ES", "Austria": "AT", "Ireland": "IE",
                "New Zealand": "NZ", "Israel": "IL", "Thailand": "TH", "Malaysia": "MY", "Czechia": "CZ",
                "Czech Republic": "CZ", "Poland": "PL", "Russia": "RU", "United Arab Emirates": "AE", "Qatar": "QA",
                "Saudi Arabia": "SA", "Luxembourg": "LU", "Portugal": "PT", "India": "IN", "Macau": "MO"}


def flag(country):
    return COUNTRY_CODE.get(country, "").lower()


VIETPROFS_URL = "https://vietprofs.roars.dev/people/{}.html"


def place_weight_labels(edges):
    def near_line(x, y, e, pad):
        dx, dy = e["x2"] - e["x1"], e["y2"] - e["y1"]
        t = max(0, min(1, ((x - e["x1"]) * dx + (y - e["y1"]) * dy) / (dx * dx + dy * dy)))
        return math.hypot(x - e["x1"] - t * dx, y - e["y1"] - t * dy) < pad + e["width"] / 2
    placed = []
    for e in sorted((e for e in edges if e["weight"] >= 2), key=lambda e: -e["weight"]):
        half_w = 4 * len(str(e["weight"])) + 3
        best = None
        for t in (0.3, 0.22, 0.38, 0.15, 0.46, 0.54, 0.62, 0.7, 0.78, 0.86):
            x, y = e["x1"] + t * (e["x2"] - e["x1"]), e["y1"] + t * (e["y2"] - e["y1"])
            clash = sum(1 for px, py, pw in placed if abs(px - x) < half_w + pw and abs(py - y) < 15)
            touch = sum(1 for o in edges if o is not e and near_line(x, y, o, 6))
            cost = (clash, touch, abs(t - 0.3))
            if best is None or cost < best[0]:
                best = (cost, x, y)
        _, x, y = best
        placed.append((x, y, half_w))
        e["lx"], e["ly"] = round(x, 1), round(y + 4, 1)


def graph_recent(g, records):
    papers_of = collections.defaultdict(set)
    for r, p in records:
        if is_recent(r["venue"], r["year"]):
            papers_of[graph.paper_key(r)].add(p["slug"])
    weight = collections.Counter()
    for slugs in papers_of.values():
        for a, b in itertools.combinations(sorted(slugs), 2):
            weight[(a, b)] += 1
    degree = collections.Counter()
    for e in g["edges"]:
        e["recent"] = weight[tuple(sorted((e["a"], e["b"])))]
        e["recent_width"] = round(1 + 1.6 * math.sqrt(e["recent"] - 1), 1) if e["recent"] else 0
        if e["recent"]:
            degree[e["a"]] += 1
            degree[e["b"]] += 1
    for n in g["nodes"]:
        n["recent_degree"] = degree[n["id"]]
    return g


def one_per_forum(records):
    forum = lambda r: (re.search(r"openreview\.net/forum\?id=([\w-]+)", r.get("url") or "") or [None, None])[1]
    keep = {}
    for r in records:
        f = forum(r)
        if f is None:
            continue
        k = (r["venue"], r["year"], f)
        if k not in keep or (keep[k].get("match", "").startswith("OpenReview profile") and not r.get("match", "").startswith("OpenReview profile")):
            keep[k] = r
    return [r for r in records if forum(r) is None or keep[(r["venue"], r["year"], forum(r))] is r]


def international_graph(authors, by_slug):
    authors = sorted(authors, key=lambda f: (-len(f["papers"]), f["name"]))
    top, step = 40, 46
    right = []
    for i, f in enumerate(authors):
        right.append({"name": f["name"], "affiliation": f["affs"].most_common(1)[0][0], "papers": len(f["papers"]),
                      "url": VIETPROFS_URL.format(f["vp_id"]), "country": f["country"], "flag": flag(f["country"]), "slugs": f["slugs"], "recent": f["recent"], "recent_n": f["recent_n"], "id": f"f{i}"})
    slugs = sorted({s for f in right for s in f["slugs"] if s in by_slug})
    def centre(s):
        pos = [(i, f["slugs"][s]) for i, f in enumerate(right) if s in f["slugs"]]
        return sum(i * w for i, w in pos) / sum(w for _, w in pos)
    slugs.sort(key=lambda s: (centre(s), s))
    height = top * 2 + step * (max(len(slugs), 1) - 1)
    right_step = (height - 2 * top) / max(len(right) - 1, 1) if len(right) > 1 else 0
    xl, xr = 380, 620
    left = [{"slug": s, "name": by_slug[s]["name"], "name_vi": by_slug[s]["name_vi"], "url": f"professors/{s}/",
             "x": xl, "y": top + step * i, "papers": sum(f["slugs"][s] for f in right),
             "recent": sum(f["recent"][s] for f in right), "id": s}
            for i, s in enumerate(slugs)]
    ly = {n["slug"]: n["y"] for n in left}
    for i, f in enumerate(right):
        f["x"], f["y"] = xr, round(top + right_step * i if len(right) > 1 else height / 2, 1)
        f["professors"] = len([s for s in f["slugs"] if s in ly])
    edges = [{"a": s, "b": f["id"], "weight": w, "x1": xl, "y1": ly[s], "x2": xr, "y2": f["y"],
              "width": round(1 + 1.2 * w, 1), "recent": f["recent"][s], "recent_width": round(1 + 1.2 * f["recent"][s], 1),
              "a_name": by_slug[s]["name"], "a_name_vi": by_slug[s]["name_vi"],
              "b_name": f["name"]}
             for f in right for s, w in sorted(f["slugs"].items()) if s in ly]
    place_weight_labels(edges)
    for f in right:
        f["recent"] = f.pop("recent_n")
        del f["slugs"]
    return {"width": 1000, "height": height, "left": left, "right": right, "edges": edges,
            "authors": len(right), "professors": len(left), "papers": sum(e["weight"] for e in edges)}


def main():
    merge_hand()
    roster = load_roster()
    approved = [p for p in roster if p["approved"] == "yes"]
    coverage = json.loads((WORK / "coverage.json").read_text(encoding="utf-8"))
    queue, warnings, skipped = [], [], []
    acc = Accepted(with_pdf_affiliations(read_jsonl_gz(ACCEPTED), warnings), coverage)
    review_rows, decisions = load_review()
    own_pages, announced = load_self_reported(roster)
    shared = shared_notes(approved)

    professors, all_counted, hidden, graph_recs = [], [], [], []
    namesakes = collections.Counter(token_key(p["name"]) for p in approved)

    def shown_name(person, name):
        return f"{name} ({person['institution_short']})" if namesakes[token_key(person["name"])] > 1 else name

    for person in approved:
        recs, source, fetched, stale = person_records(person, acc, decisions, queue, warnings, skipped,
                                                      own_pages.get(person["slug"], ()),
                                                      shared.get(person["slug"], ()))
        mark_later_acceptance(recs, acc)
        recs += potential_records(person)
        counted, excluded, workshop = apply_rules(person, recs)
        counted = one_per_forum(counted)
        if not counted:
            hidden.append(person["name"])
            continue
        partial = source == "none" and any(r.get("borrowed") and r["venue"] == "iclr" for r in counted)
        complete = source != "none" or partial
        flags = []
        if partial:
            flags.append("Their own OpenReview records have not been fetched. The rejected ICLR papers "
                         "come from the records of co-authors on this site, so there may be more.")
        elif source == "none":
            flags.append("No OpenReview records fetched yet, so only accepted papers are known: "
                         "ICLR submissions and rejections are missing.")
        if stale:
            flags.append("The OpenReview IDs of this professor changed after the last fetch, which has to be repeated.")
        inferred = sum(1 for r in counted if r["note"])
        if inferred:
            flags.append(f"{inferred} outcome(s) inferred because OpenReview had no decision on record.")
        unofficial = sum(1 for r in counted if r.get("unofficial"))
        if unofficial:
            flags.append(f"{unofficial} accepted paper(s) are taken from personal pages and are not in an official "
                         "list yet. They are unofficial until the conference publishes them.")
        for (venue, year), claim in announced.get(person["slug"], {}).items():
            found = sum(1 for r in recs if (r["venue"], r["year"], r["status"]) == (venue, year, "accepted"))
            if int(claim["announced"]) > found and year in YEARS and in_vietnam(person, year):
                flags.append(f"Their page announces {claim['announced']} papers at {VENUE_NAME[venue]} {year}; "
                             f"{found} could be identified.")
        inst_slug = slugify(person["institution_short"])
        s = summary(counted, acc, person["vn_since"])
        professors.append({
            "slug": person["slug"], "name": shown_name(person, person["name"]),
            "name_vi": shown_name(person, person["name_vi"] or person["name"]),
            "aliases": [a for a in dict.fromkeys(person["name_forms"]) if norm_name(a) not in
                        {norm_name(person["name"]), norm_name(person["name_vi"] or "")}],
            "institution": person["institution"],
            "institution_short": person["institution_short"], "institution_slug": inst_slug,
            "rank": person["rank"], "role": person["role"], "role_vi": person["role_vi"] or person["role"],
            "role_source": person["role_source"], "page_note": person["page_note"],
            "page_note_vi": person["page_note_vi"] or person["page_note"], "homepage": person["homepage"], "vn_since": person["vn_since"] or 0,
            "openreview_ids": person["openreview_ids"], "openreview_source": source, "openreview_fetched": fetched,
            "links": person_links(person),
            "score": round(sum(1 / max(len(r["authors"]), 1) for r in counted if r["status"] == "accepted"), 2),
            "_recent": [r for r in counted if is_recent(r["venue"], r["year"])
                        and (not person["vn_since"] or r["year"] >= person["vn_since"])],
            "score_areas": {g["name"]: round(sum(1 / max(len(r["authors"]), 1) for r in counted
                                                 if r["status"] == "accepted" and r["venue"] in g["venues"]), 4)
                            for g in VENUE_GROUPS},
            "iclr_complete": complete, "flags": flags, **s, "collab": collaboration(person, counted, workshop), "authorship": authorship(counted, person),
            "_base": rank_keys_without(counted, RANK_BASELINE),
            "_iclr": [r for r in counted if r["venue"] == "iclr"],
            "entropy": topic_entropy(counted),
            "accepted_papers": [page_entry(r) for r in sorted(counted, key=paper_order) if r["status"] == "accepted"],
            "not_accepted_papers": [page_entry(r) for r in sorted(counted, key=paper_order)
                                    if r["status"] != "accepted"],
            "excluded_papers": [page_entry(r) for r in sorted(excluded, key=paper_order)],
            "workshop_papers": [page_entry(r) for r in sorted(workshop, key=paper_order)],
        })
        all_counted += [{**r, "_who": person} for r in counted]
        graph_recs += [(r, person["slug"]) for r in counted if not r.get("potential") or r.get("decided")]
        graph_recs += [(r, person["slug"]) for r in workshop if in_vietnam(person, r["year"])]
    professors.sort(key=lambda p: (-p["score"], -p["accepted"], -p["official"],
                                   -p["venues"]["iclr"]["submitted"] if p["accepted"]
                                   else -sum(v.get("submitted", 0) for v in p["venues"].values()), p["name"]))

    before = sorted((p for p in professors if p["_base"]["shown"]),
                    key=lambda p: (-p["_base"]["score"], -p["_base"]["accepted"], -p["_base"]["official"],
                                   -p["_base"]["iclr_submitted"] if p["_base"]["accepted"] else -p["_base"]["submitted"],
                                   p["name"]))
    was = {p["slug"]: k + 1 for k, p in enumerate(before)}
    order = {p["slug"]: k for k, p in enumerate(professors)}
    was_recent = {p["slug"]: k + 1 for k, p in enumerate(sorted((p for p in professors if p["_base"]["score_recent"]),
                                                              key=lambda p: (-p["_base"]["score_recent"], order[p["slug"]])))}
    now_recent = sorted(professors, key=lambda p: (-round(sum(1 / max(len(r["authors"]), 1) for r in p["_recent"]
                                                               if r["status"] == "accepted"), 2), order[p["slug"]]))
    for k, p in enumerate(now_recent):
        p["rank_before_recent"] = was_recent.get(p["slug"])
        p["rank_change_recent"] = (was_recent[p["slug"]] - (k + 1)) if p["slug"] in was_recent else None
    for p in professors:
        p["awards"] = award_counts(p["accepted_papers"])
    award_order(professors)
    for k, p in enumerate(professors):
        p.pop("_base")
        p["rank_before"] = was.get(p["slug"])
        p["rank_change"] = (was[p["slug"]] - (k + 1)) if p["slug"] in was else None

    variants = {p["slug"]: p["variants"] for p in approved}
    lists = ("accepted_papers", "not_accepted_papers", "excluded_papers", "workshop_papers")
    holders = collections.defaultdict(set)
    for p in professors:
        for e in (e for k in lists for e in p[k]):
            holders[(e["venue"], e["year"], norm_title(e["title"]))].add(p["slug"])
    words = {p["slug"]: [set(v.split()) for v in variants[p["slug"]]] for p in professors}

    def holder_of(name, mine):
        exact = [s for s in sorted(mine) if norm_name(name) in variants[s]]
        if exact:
            return exact[0]
        part = set(norm_name(name).split())
        loose = [s for s in sorted(mine) if len(part) >= 2 and any(part <= w for w in words[s])]
        return loose[0] if len(loose) == 1 else ""

    for p in professors:
        for e in (e for k in lists for e in p[k]):
            mine = holders[(e["venue"], e["year"], norm_title(e["title"]))]
            e["author_links"] = [{"name": a, "slug": holder_of(a, mine)} for a in e.pop("_authors")]

    owners = collections.defaultdict(list)
    for r in all_counted:
        owners[(r["venue"], r["year"], norm_title(r["title"]))].append(r["_who"])
    papers = unique(all_counted)

    def owned_by(test):
        return [r for r in papers if any(test(p) for p in owners[(r["venue"], r["year"], norm_title(r["title"]))])]

    for p in professors:
        p["projection"] = projection(p)
        p["author_charts"] = authorship_charts(p, p["institution_short"], p["vn_since"] or None)
        p["rejected_estimated"] = (round(sum(r["iclr_not_accepted"] + float(r["estimated"])
                                             for r in p["projection"]["rows"] if r["counts"]))
                                   if p["projection"] else None)
        p["acceptance_rate"] = None
        if p["projection"]:
            pr = p["projection"]
            pr["estimated"] = str(p["rejected_estimated"] - pr["recorded"])
            pr["total"] = str(p["accepted"] + p["rejected_estimated"])
            parts = [("acc", "s_acc", p["accepted"]), ("not", "s_not", pr["recorded"]), ("est", "s_est", int(pr["estimated"]))]
            for lang, suffix in (("en", ""), ("vi", "_vi")):
                w = CHART_TEXT[lang]
                pr["pie" + suffix] = charts.pies(w["pie_label"], [(w["pie_title"], [(c, w[k], v) for c, k, v in parts])], fit=True)
            if int(pr["total"]):
                p["acceptance_rate"] = round(100 * p["accepted"] / int(pr["total"]))
        rr = p.pop("_recent")
        p["recent"] = recent_totals(p, rr)
        p["recent"]["entropy"] = topic_entropy(rr)

    institutions = []
    for slug in sorted({p["institution_slug"] for p in professors}):
        members = [p for p in professors if p["institution_slug"] == slug]
        recs = owned_by(lambda p: slugify(p["institution_short"]) == slug)
        home = {"institution": members[0]["institution"], "institution_short": members[0]["institution_short"]}
        institutions.append({**authorship(recs, home),"slug": slug, "name": members[0]["institution"], "short": members[0]["institution_short"],
                             "professors": [m["slug"] for m in members],
                             "iclr_complete": all(m["iclr_complete"] for m in members),
                             **summary(recs, acc)})
    by_slug = {p["slug"]: p for p in professors}
    for i in institutions:
        i["workshop"] = len({(w["venue"], w["year"], norm_title(w["title"]))
                             for m in i["professors"] for w in by_slug[m]["workshop_papers"]})
    for i in institutions:
        iclr = i["venues"]["iclr"]
        ratio = (iclr["submitted"] + 1) / (iclr["accepted"] + 1)
        elsewhere = i["accepted"] - iclr["accepted"]
        other = sum(c["not_accepted"] for v, c in i["venues"].items() if v != "iclr")
        i["rejected_estimated"] = (round(iclr["not_accepted"] + other + max(elsewhere * (ratio - 1) - other, 0))
                                   if i["accepted"] or iclr["submitted"] or other else None)
        total = i["accepted"] + (i["rejected_estimated"] or 0)
        i["acceptance_rate"] = round(100 * i["accepted"] / total) if i["rejected_estimated"] is not None and total else None
        i["rate_trivial"] = not iclr["submitted"]
    for i in institutions:
        i["author_charts"] = authorship_charts(i, i["short"])
    for i in institutions:
        mine = [p for p in professors if p["institution_slug"] == i["slug"]]
        i["score_areas"] = {g["name"]: round(sum(p["score_areas"][g["name"]] for p in mine), 2) for g in VENUE_GROUPS}
        i["score"] = round(math.prod(v + 1 for v in i["score_areas"].values()) ** (1 / len(VENUE_GROUPS)), 2)
    for i in institutions:
        mine = [p for p in professors if p["institution_slug"] == i["slug"]]
        recs = [r for r in owned_by(lambda p: slugify(p["institution_short"]) == i["slug"]) if is_recent(r["venue"], r["year"])]
        acc_r = [r for r in recs if r["status"] == "accepted"]
        own = sum(1 for r in acc_r if r.get("unofficial"))
        iclr = i["venues"]["iclr"]
        ratio = (iclr["submitted"] + 1) / (iclr["accepted"] + 1)
        iclr_acc = sum(1 for r in acc_r if r["venue"] == "iclr")
        iclr_not = sum(1 for r in recs if r["venue"] == "iclr" and r["status"] in NOT_ACCEPTED)
        other = sum(1 for r in recs if r["venue"] != "iclr" and r["status"] in NOT_ACCEPTED)
        est = round(iclr_not + other + max((len(acc_r) - iclr_acc) * (ratio - 1) - other, 0)) if recs else None
        areas = {g["name"]: sum(p["recent"]["score_areas"][g["name"]] for p in mine) for g in VENUE_GROUPS}
        total = len(acc_r) + (est or 0)
        i["recent"] = {"score": round(math.prod(v + 1 for v in areas.values()) ** (1 / len(VENUE_GROUPS)), 2) if acc_r else 0.0,
                       "accepted": len(acc_r), "own_page": own, "official": len(acc_r) - own,
                       "rejected": iclr_not + other, "rejected_estimated": est,
                       "acceptance_rate": round(100 * len(acc_r) / total) if est is not None and total else None}
    institutions.sort(key=lambda i: (-i["score"], -i["accepted"], -i["official"], i["name"]))
    names_vi = {r["name"]: r["name_vi"] for r in read_csv(CSV_DIR / "institution_names.csv")}
    for i in institutions:
        i["name_vi"] = names_vi.get(i["name"], i["name"])
    write_json(DATA / "institution_names.json", names_vi)
    write_json(DATA / "institution_charts.json", institution_charts(institutions))

    def with_owners(r):
        who = owners[(r["venue"], r["year"], norm_title(r["title"]))]
        e = page_entry(r, [{"slug": p["slug"], "name": p["name"], "name_vi": p["name_vi"]} for p in who])
        mine = {p["slug"] for p in who}
        e["author_links"] = [{"name": a, "slug": holder_of(a, mine)} for a in e.pop("_authors")]
        e["id"] = f"{r['venue']}{r['year']}-{slugify(r['title'])[:60]}"
        return e

    venues = []
    for v in VENUES:
        recs = [r for r in papers if r["venue"] == v["key"]]
        venues.append({**v, **summary(recs, acc),
                       "papers": [with_owners(r) for r in sorted(recs, key=paper_order) if not r.get("potential") or r.get("decided")]})

    known = {(r["professor"], r["venue"], r["year"], norm_title(r["title"])) for r in review_rows}
    new = [q for q in queue if (q["professor"], q["venue"], q["year"], norm_title(q["title"])) not in known]
    if new or not REVIEW.exists():
        first = not REVIEW.exists()
        with open(REVIEW, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=REVIEW_FIELDS)
            if first:
                w.writeheader()
            w.writerows(new)
    names = {p["slug"]: p["name"] for p in roster}
    pending = [{**q, "professor_name": names[q["professor"]], "venue_name": VENUE_NAME[q["venue"]]} for q in queue]

    found = [{**c, "papers": int(c["papers"]), "senior_author": int(c["senior_author"])} for c in read_csv(CANDIDATES)]
    candidate_rows = found
    def neurips_2026_only(c):
        return c["first_year"] == c["last_year"] == "2026" and c["venues"].startswith("NeurIPS ") and "," not in c["venues"]

    candidates = [c for c in found if c["at_university"] == "yes" and not neurips_2026_only(c)]
    companies = [c for c in found if c["at_university"] != "yes"]
    unconfirmed = [c for c in found if c["at_university"] == "yes" and neurips_2026_only(c)]
    roster_ids = {i for p in roster for i in p["openreview_ids"]}
    roster_names = {token_key(n) for p in roster for n in [p["name"], *p["variants"], p.get("name_vi") or ""] if n}
    leads = [r for r in (read_csv(CSV_DIR / "staff_leads.csv") if (CSV_DIR / "staff_leads.csv").exists() else [])
             if r["openreview_id"] not in roster_ids and (r["openreview_id"] or token_key(r["name"]) not in roster_names)]
    def student(c):
        return c.get("openreview_class") == "student" and not c["faculty_page"] and not int(c["senior_author"])
    students = [c for c in candidates if student(c)]
    candidates = [c for c in candidates if not student(c)]
    looked_up = json.loads((OPENREVIEW_RAW / "_candidates.json").read_text(encoding="utf-8")) \
        if (OPENREVIEW_RAW / "_candidates.json").exists() else {}
    lookup_pending = sum(1 for c in candidate_rows if c["at_university"] == "yes" and name_key(c["display_name"]) not in looked_up)
    shown = candidates[:MAX_CANDIDATES_ON_SITE]
    waiting = [{"name": p["name"], "institution": p["institution_short"], "to_confirm": p["to_confirm"]}
               for p in roster if p["approved"] != "yes" and p["approved"] != "no"]

    scholar = json.loads((JSON_DIR / "scholar.json").read_text(encoding="utf-8")) if (JSON_DIR / "scholar.json").exists() else {}
    for p in professors:
        s = scholar.get(p["slug"])
        if not s:
            p["scholar"] = None
            continue
        years = list(s["by_year"])
        values = [s["by_year"][y] for y in years]
        p["scholar"] = {**{k: v for k, v in s.items() if k != "by_year"},
                        "svg": charts.columns(f"Citations per year, Google Scholar, {s['fetched']}", years, values, "{year}: {n} citations"),
                        "svg_vi": charts.columns(f"Số trích dẫn theo năm, Google Scholar, {s['fetched']}", years, values, "{year}: {n} trích dẫn")}
        if not any(l["kind"] == "scholar" for l in p["links"]):
            p["links"].append({"kind": "scholar", "url": s["url"], "label": ""})

    for kind, items, key in (("person", professors, "slug"), ("institution", institutions, "slug"), ("venue", venues, "key")):
        found = {r["key"]: r for r in read_csv(CSV_DIR / "images.csv") if r["kind"] == kind and r["approved"] == "yes"}
        folder = FRONTEND / "static" / "img" / {"person": "people", "institution": "institutions", "venue": "venues"}[kind]
        for item in items:
            files = sorted(folder.glob(f"{item[key]}.*")) if item[key] in found else []
            item["image"] = f"img/{folder.name}/{files[0].name}" if files else ""
            item["image_source"] = found[item[key]]["source_page"] if files else ""
    write_json(DATA / "overview.json", overview(professors, acc))
    on_roster = {i for p in roster for i in p["openreview_ids"]}
    attempted = [{**r, "not_accepted": int(r["not_accepted"])} for r in read_csv(CSV_DIR / "iclr_only.csv")
                 if r["openreview_id"] not in on_roster and not set(r["openreview_id"].split(";")) & on_roster]
    students_attempted = [r for r in attempted if post_class(r["position"]) == "student"]
    attempted = [r for r in attempted if post_class(r["position"]) != "student"]
    write_json(DATA / "attempted.json", {"people": attempted, "students_hidden": len(students_attempted)})
    now = datetime.datetime.now(datetime.timezone.utc)
    iclr_rows = iclr_view(professors, acc)
    write_json(DATA / "professors_iclr.json", iclr_rows)
    write_json(DATA / "overview_iclr.json", iclr_overview(professors, iclr_rows))
    write_json(DATA / "professors.json", professors)
    write_json(DATA / "institutions.json", institutions)
    ratio_of = {}
    for p in professors:
        i = p["venues"]["iclr"]
        if p["iclr_complete"] and i["submitted"]:
            ratio_of[p["slug"]] = (i["submitted"] + 1) / (i["accepted"] + 1)

    def ratios(r):
        return [ratio_of[o["slug"]] for o in owners[(r["venue"], r["year"], norm_title(r["title"]))] if o["slug"] in ratio_of]

    def venue_estimate(key, year=None, recent=False):
        recs = [r for r in papers if r["venue"] == key and (year is None or r["year"] == year)
                and (not recent or is_recent(r["venue"], r["year"]))]
        acc_recs = [r for r in recs if r["status"] == "accepted"]
        rej_recs = [r for r in recs if r["status"] != "accepted"]
        if key == "iclr":
            total = len(acc_recs) + len(rej_recs)
            return len(rej_recs), (round(100 * len(acc_recs) / total) if total else None)
        hidden = sum(sum(rs) / len(rs) - 1 for rs in map(ratios, acc_recs) if rs)
        known_acc = sum(1 for r in acc_recs if ratios(r))
        known_rej = sum(1 for r in rej_recs if ratios(r))
        extra = max(hidden - known_rej, 0)
        total = known_acc + known_rej + extra
        return round(len(rej_recs) + extra), (round(100 * known_acc / total) if known_acc else None)

    reported = collections.defaultdict(lambda: [0, 0, []])
    for r in read_csv(CSV_DIR / "venue_rates.csv"):
        if r["submitted"].isdigit() and r["accepted"].isdigit():
            t = reported[r["venue"].lower()]
            t[0] += int(r["submitted"]); t[1] += int(r["accepted"]); t[2].append(int(r["year"]))

    projection_entries = [with_owners(r) for r in papers]
    for v in venues:
        v["rejected_estimated"], v["acceptance_rate"] = venue_estimate(v["key"])
        mine = [r for r in papers if r["venue"] == v["key"] and is_recent(r["venue"], r["year"])]
        t = tally(mine)[v["key"]]
        est, rate = venue_estimate(v["key"], recent=True)
        rep = [r for r in read_csv(CSV_DIR / "venue_rates.csv") if r["venue"].lower() == v["key"] and r["submitted"].isdigit()
               and r["accepted"].isdigit() and is_recent(v["key"], int(r["year"]))]
        rs, ra = sum(int(r["submitted"]) for r in rep), sum(int(r["accepted"]) for r in rep)
        v["recent"] = {**t, "rejected_estimated": est, "acceptance_rate": rate,
                       "reported_rate": round(100 * ra / rs) if rs else None,
                       "reported_detail": f"{ra} / {rs} ({', '.join(sorted({r['year'] for r in rep}))})" if rs else ""}
        sub, acc_n, yrs = reported.get(v["key"], (0, 0, []))
        v["reported_rate"] = round(100 * acc_n / sub) if sub else None
        v["reported_detail"] = f"{acc_n} / {sub} ({min(yrs)}–{max(yrs)})" if sub else ""
        a = v["venues"][v["key"]]["accepted"]
        v["ratio"] = f"{(a + v['rejected_estimated']) / a:.1f}" if a else "1.0"
        rows = []
        for y in v["years"]:
            c = y["venues"][v["key"]]
            if y["counts"]:
                y["rejected_estimated"] = venue_estimate(v["key"], y["year"])[0]
            if (v["key"] == "iclr" and y["year"] == LAST_YEAR and c.get("held", True) and not c.get("available", True)
                    and c["not_accepted"] and not known_decisions()):
                pa, pr = iclr_projection(projection_entries, y["year"])
                extra = max(pr - c["not_accepted"], 0)
                counted_rejects = likely_rejected(y["year"])
                if counted_rejects is not None:
                    extra = counted_rejects
                crawled = likely_accepted(y["year"])
                if crawled is not None:
                    pa = crawled
                rows.append({"year": y["year"], "counts": True, "accepted": 0, "iclr_not_accepted": c["not_accepted"],
                             "estimated": 0, "projected_accepted": pa, "projected_rejected": extra,
                             "total": c["not_accepted"] + extra + pa})
                continue
            decided_now = v["key"] == "iclr" and y["year"] == LAST_YEAR and bool(known_decisions())
            if not (c.get("held", True) and (c.get("available", True) or decided_now)):
                rows.append({"year": y["year"], "counts": False})
                continue
            recorded = c["not_accepted"]
            guess = max(y.get("rejected_estimated", 0) - recorded, 0)
            rows.append({"year": y["year"], "counts": True, "accepted": c["accepted"], "iclr_not_accepted": recorded,
                         "estimated": guess, "total": c["accepted"] + recorded + guess})
        v["chart"] = {lang: projection_svg(v["name"], rows, lang, VENUE_CHART_TEXT[lang]) for lang in ("en", "vi")}
    write_json(DATA / "venues.json", venues)
    shown_by_slug = {p["slug"]: p for p in professors}
    recs_for_graph = [(r, shown_by_slug[s]) for r, s in graph_recs if s in shown_by_slug]
    if "--keep-graph" not in sys.argv or not (DATA / "graph_people.json").exists():
        write_json(DATA / "graph_people.json", graph.researcher_graph(professors, recs_for_graph + under_review_links(recs_for_graph, shown_by_slug)))
    write_json(DATA / "graph_people.json", graph_recent(json.loads((DATA / "graph_people.json").read_text(encoding="utf-8")),
                                                         recs_for_graph + under_review_links(recs_for_graph, shown_by_slug)))
    write_json(DATA / "institution_links.json", graph.institution_links(professors, recs_for_graph))
    for venue, year in sorted({(r["venue"], r["year"]) for r in papers if r["status"] == "accepted"}):
        if year not in DECISION_DATES.get(venue, {}):
            print(f"warning: no decision date for {VENUE_NAME[venue]} {year} in common.DECISION_DATES; "
                  "its papers sort first on the Papers page")
    page_papers = [with_owners(r) for r in sorted((r for r in papers if not r.get("potential") or r.get("decided")), key=decision_order)]
    write_json(DATA / "papers.json", page_papers)
    write_otd_scores(page_papers)
    excluded = [{"name": p["name"], "institution": p["institution_short"], "reason": p["notes"],
                 "homepage": p["homepage"], "openreview_ids": p["openreview_ids"]}
                for p in roster if p["approved"] == "no"]
    roster_names = {v for p in roster for v in p["variants"]}
    foreign = {}
    for r in papers:
        key = (r["venue"], r["year"], norm_title(r["title"]))
        mine = sorted({w["name"] for w in owners[key]})
        for a in r.get("people") or []:
            aff = (a.get("aff") or "").strip()
            if not aff or vn_institutions(aff) or norm_name(a["name"]) in roster_names:
                continue
            f = foreign.setdefault(name_key(a["name"]), {"name": a["name"], "affs": collections.Counter(),
                                                         "papers": [], "with": collections.Counter(),
                                                         "slugs": collections.Counter(), "recent": collections.Counter(),
                                                         "recent_n": 0})
            f["affs"][aff] += 1
            f["papers"].append(f"{VENUE_NAME[r['venue']]} {r['year']}")
            f["with"].update(mine)
            f["slugs"].update({w["slug"] for w in owners[key]})
            if is_recent(r["venue"], r["year"]):
                f["recent"].update({w["slug"] for w in owners[key]})
                f["recent_n"] += 1
    vietprofs = {name_key(r["name"]): r for r in read_csv(CSV_DIR / "vietprofs.csv") if r["checked"] == "yes"}
    international = international_graph(
        [{**f, "vp_id": vietprofs[k]["vp_id"], "country": vietprofs[k]["country"]} for k, f in foreign.items()
         if k in vietprofs and len(f["papers"]) > FOREIGN_MIN_PAPERS],
        {p["slug"]: p for p in professors})
    foreign_coauthors = sorted(
        ({"name": f["name"], "affiliation": f["affs"].most_common(1)[0][0], "papers": len(f["papers"]),
          "professors": len(f["with"]), "vietprofs": vietprofs[k]["vp_id"] if k in vietprofs else "",
          "with": ", ".join(n for n, _ in f["with"].most_common(5)) + (", ..." if len(f["with"]) > 5 else ""),
          "venues": ", ".join(f"{v} {n}" for v, n in collections.Counter(x.split()[0] for x in f["papers"]).most_common())}
         for k, f in foreign.items() if len(f["papers"]) > FOREIGN_MIN_PAPERS),
        key=lambda f: (-f["papers"], f["name"]))
    write_json(DATA / "international.json", international)
    def ids(text):
        return {i for i in re.split(r"[;,\s]+", text or "") if i}
    to_validate, seen_ids, seen_names = [], set(), set()
    def add(row, profile_ids):
        key = token_key(row["name"])
        if profile_ids & seen_ids or (not profile_ids and key in seen_names) or profile_ids & roster_ids:
            return
        seen_ids.update(profile_ids)
        seen_names.add(key)
        to_validate.append(row)
    for r in leads:
        add({"name": r["name"], "post": r["post"], "evidence": r["papers"], "paper_url": r["paper_url"], "flag": r["note"],
             "profile": f"https://openreview.net/profile?id={r['openreview_id']}" if r["openreview_id"] else r.get("staff_page", ""),
             "source": "added by hand" if r.get("source") == "by hand" else "OpenAlex scan",
             "weight": len(r["papers"].split("; "))}, {r["openreview_id"]} if r["openreview_id"] else set())
    for c in candidates:
        if c.get("openreview_class") == "staff":
            staff_posts = [x for x in c["openreview_position"].split("; ") if post_class(x.split(": ", 1)[-1]) == "staff"]
            add({"name": c["display_name"], "profile": c["openreview_url"], "post": "; ".join(staff_posts),
                 "evidence": f"{c['venues']} ({c['papers']} accepted)", "paper_url": c["sample_url"],
                 "flag": "" if c["openreview_match"] == "profile" else c["openreview_match"],
                 "source": "accepted paper", "weight": int(c["papers"])}, ids(c["openreview_ids"]))
    for r in attempted:
        if r.get("faculty") == "yes":
            add({"name": r["name"], "profile": r["profile"], "post": f"{r['position']} at {r['institution']}",
                 "evidence": f"ICLR {r['years']}: {r['not_accepted']} not accepted", "paper_url": r["sample_url"],
                 "flag": f"same name on an accepted paper: {r['same_name_accepted']}" if r["same_name_accepted"] else "",
                 "source": "ICLR record", "weight": int(r["not_accepted"])}, ids(r["openreview_id"]))
    accepted_by_name = {token_key(c["display_name"]): int(c["papers"]) for c in candidate_rows}
    for r in to_validate:
        r["papers"] = max(accepted_by_name.get(token_key(r["name"]), 0), r["weight"] if r["source"] != "ICLR record" else 0)
    to_validate.sort(key=lambda r: (-r["papers"], r["name"]))
    shown = [c for c in candidates if token_key(c["display_name"]) not in seen_names
             and not ids(c["openreview_ids"]) & seen_ids][:MAX_CANDIDATES_ON_SITE]
    counts = collections.Counter(c.get("openreview_class") or "" for c in candidates)
    write_json(DATA / "candidates.json", {"people": shown, "total": len(candidates), "review": pending,
                                         "to_validate": to_validate, "students_hidden": len(students),
                                         "no_photo": [{"slug": p["slug"], "name": p["name"], "institution": p["institution_short"]}
                                                      for p in professors if not p.get("image")],
                                         "no_scholar": [{"slug": p["slug"], "name": p["name"], "institution": p["institution_short"]}
                                                        for p in professors if not p.get("scholar")],
                                         "researchers": counts["researcher"], "left": counts["left"],
                                         "lookup_pending": lookup_pending,
                                         "waiting": waiting, "excluded": excluded, "foreign": foreign_coauthors,
                                         "companies": companies, "unconfirmed": unconfirmed,
                                         "flags": [{"slug": p["slug"], "name": p["name"], "text": f} for p in professors for f in p["flags"]],
                                         "to_confirm": [{"slug": p["slug"], "name": p["name"], "institution": p["institution_short"],
                                                         "text": p["to_confirm"]} for p in roster
                                                        if p["approved"] == "yes" and p["to_confirm"]]})
    decided = json.loads((JSON_DIR / "iclr_decision_counts.json").read_text(encoding="utf-8"))
    for c in coverage:
        d = decided.get(str(c["year"])) if c["venue"] == "iclr" else None
        if d and not c["papers"]:
            c.update(papers=d["accepted"], with_affiliation=100, provisional=True, sources=["openreview.net"])
    peak = max((c["papers"] for c in coverage if c["papers"]), default=1)
    top_value = next(t for t in (2000, 4000, 6000, 8000, 10000, 12000, 16000, 20000) if t >= peak)
    cov = {(c["venue"], c["year"]): c for c in coverage}
    coverage_charts = {}
    for lang, words in (("en", {"papers": "accepted papers", "no_aff": "the list prints no affiliations"}),
                        ("vi", {"papers": "bài được nhận", "no_aff": "danh sách không in đơn vị"})):
        coverage_charts[lang] = [charts.lines(
            f"{g['name']}: " + ("accepted papers per year" if lang == "en" else "số bài được nhận theo năm"), g["name"], YEARS,
            [(f"cv{k}", VENUE_NAME[v], {y: (cov[(v, y)]["papers"], cov[(v, y)]["with_affiliation"] < 50)
                                        for y in YEARS if (v, y) in cov and cov[(v, y)]["papers"]})
             for k, v in enumerate(g["venues"])], top_value, words) for g in VENUE_GROUPS]
    def stat_cards(iclr, recent):
        keys, tried, profs, insts, confs = set(), set(), set(), set(), set()
        for p in professors:
            for r in (p.get("accepted_papers") or []) + (p.get("not_accepted_papers") or []):
                won = r.get("status") == "accepted"
                if not (won or (r.get("status") in NOT_ACCEPTED and not r.get("potential"))) or (iclr and r["venue"] != "iclr"):
                    continue
                if recent and not (r["year"] == LAST_YEAR if iclr else is_recent(r["venue"], r["year"])):
                    continue
                key = (r["venue"], r["year"], re.sub(r"\W", "", r["title"].lower()))
                tried.add(key)
                if not won:
                    continue
                keys.add(key)
                profs.add(p["slug"])
                insts.add(p["institution_slug"])
                confs.add(r["venue"])
        return {"professors": len(profs), "institutions": len(insts), "accepted": len(keys), "papers": len(tried),
                "conferences": len(confs)}

    write_json(DATA / "meta.json", {
        "coverage_charts": coverage_charts,
        "stats": {f"{sc}_{pe}": stat_cards(sc == "iclr", pe == "recent") for sc in ("iclr", "all") for pe in ("recent", "total")},
        "generated_date": now.strftime("%Y-%m-%d"),
        "first_year": YEARS[0], "last_year": YEARS[-1], "years": YEARS,
        "recent_from": RECENT_FROM[:7],
        "rank_baseline": " + ".join(f"ICLR'{LAST_YEAR % 100:02d}" if b == "potential" else
                                    f"{VENUE_NAME[b[0]]}'{b[1] % 100:02d}" for b in RANK_BASELINE),
        "venues": VENUES, "venue_keys": VENUE_KEYS, "venue_groups": VENUE_GROUPS, "coverage": coverage,
        "professors": len(professors), "papers": len(papers),
        "accepted": sum(r["status"] == "accepted" for r in papers),
        "pending_review": len(pending),
        "provisional": [{"venue": v, "name": VENUE_NAME[v], "year": y} for v, y in sorted(acc.provisional)],
    })
    write_stubs("professors", [(p["slug"], p["name"], p["name_vi"]) for p in professors])
    write_stubs("universities", [(i["slug"], i["name"], i["name_vi"]) for i in institutions], former="institutions")
    write_stubs("conferences", [(v["key"], v["name"]) for v in venues], former="venues")

    (WORK / "build_report.txt").write_text("\n".join(warnings + skipped) + "\n", encoding="utf-8")
    print(f"{'professor':24s}{'ICLR sub/acc/not':>18s}" + "".join(f"{VENUE_NAME[v]:>9s}" for v in VENUE_KEYS[1:])
          + f"{'total':>7s}  OpenReview")
    for p in professors:
        i = p["venues"]["iclr"]
        iclr = f"{i['submitted']}/{i['accepted']}/{i['not_accepted']}" if p["iclr_complete"] else f"-/{i['accepted']}/-"
        print(f"{p['name'][:23]:24s}{iclr:>18s}" + "".join(f"{p['venues'][v]['accepted']:9d}" for v in VENUE_KEYS[1:])
              + f"{p['accepted']:7d}  {p['openreview_source']}")
    print(f"\n{len(professors)} professors, {len(papers)} papers -> {DATA.relative_to(BACKEND.parent)}/")
    if hidden:
        print(f"not shown until they have a counted submission: {', '.join(hidden)}")
    if pending:
        print(f"{len(pending)} uncertain matches wait for a yes/no in {REVIEW.name} ({len(new)} new)")
    if skipped:
        print(f"{len(skipped)} same-name papers from foreign institutions skipped, listed in work/build_report.txt")
    for w in warnings:
        print("warning:", w)
    import guests
    guests.build(acc)
    mark_decisions()


if __name__ == "__main__":
    main()

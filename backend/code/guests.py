import re
import argparse
import collections
import csv
import json
import sys

from common import (award_counts, award_key, load_roster, DECISION_DATES, RECENT_FROM, ACCEPTED, FRONTEND, LAST_YEAR, NOT_ACCEPTED, OPENREVIEW_RAW, STATUS_LABEL, VENUE_KEYS, VENUE_NAME, WORK, YEARS,
                    nice_title, norm_name, norm_title, read_jsonl_gz, token_key, with_pdf_affiliations, write_json)

GUESTS = WORK / "guests.csv"
RAW = OPENREVIEW_RAW / "guests"
OUT = FRONTEND / "data" / "guests.json"
MAX_LEADS = 25
UNDER_REVIEW = WORK / "under_review.json"
HAND = WORK / "guest_papers.json"


def split(text):
    return [x.strip() for x in (text or "").split(";") if x.strip()]


def load_guests():
    if not GUESTS.exists():
        return []
    with open(GUESTS, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        name = r["display_name"].strip()
        forms = [name, *split(r.get("name_variants"))]
        out.append({"slug": r["slug"].strip(), "name": name, "name_forms": forms,
                    "variants": sorted({norm_name(v) for v in forms}), "openreview_ids": split(r.get("openreview_ids")),
                    "notes": (r.get("notes") or "").strip(), "not_theirs": {norm_title(t) for t in split(r.get("not_theirs"))},
                    "vn_since": None, "institution": "", "institution_short": "",
                    "pages": [], "homepage": "", "rank": ""})
    return out


def fetch(only=None):
    from fetch_openreview import fetch_person, is_public, login
    v2, v1 = login()
    for g in load_guests():
        if only and g["slug"] not in only:
            continue
        if not g["openreview_ids"]:
            print(f"{g['name']}: no OpenReview ID, skipped")
            continue
        data = fetch_person(v2, v1, g)
        pubs, seen = [], set()
        for u in data["profile_ids"]:
            for n in v2.get_all_notes(content={"authorids": u}):
                if n.id != n.forum or n.id in seen or not is_public(n):
                    continue
                seen.add(n.id)
                c = n.content
                val = lambda k: (c.get(k) or {}).get("value") if isinstance(c.get(k), dict) else c.get(k)
                pubs.append({"forum": n.id, "title": val("title") or "", "venue": val("venue") or "",
                             "authors": [a for a in val("authors") or [] if isinstance(a, str)]})
        data["publications"] = pubs
        names = v2.get_profile(g["openreview_ids"][0]).content.get("names", [])
        data["preferred_name"] = next((n.get("fullname") for n in names if n.get("preferred")),
                                      names[0].get("fullname") if names else g["name"])
        write_json(RAW / f"{g['slug']}.json", data)
        print(f"{g['name']}: {len(data['notes'])} submissions at the thirteen venues, {len(pubs)} publications")


def entry(r, share):
    return {"venue": r["venue"], "venue_name": VENUE_NAME[r["venue"]], "year": r["year"], "title": nice_title(r["title"]),
            "url": r.get("url", ""), "authors": ", ".join(r["authors"]), "status": r["status"],
            "status_label": STATUS_LABEL[r["status"]], "pres": r.get("pres", ""), "match": r.get("match", ""),
            "share": round(share, 3), "unofficial": bool(r.get("unofficial")), "potential": bool(r.get("potential")), "decided": bool(r.get("decided"))}


def records_of(g, acc):
    import build_site_data as bsd
    path = RAW / f"{g['slug']}.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    person = {**g, "slug": f"guests/{g['slug']}", "variants": []}
    recs, *_ = bsd.person_records(person, acc, {}, [], [], [], (), ())
    by_title = collections.defaultdict(list)
    for p in acc.papers:
        by_title[norm_title(p["title"])].append(p)
    have = {(r["venue"], r["year"], norm_title(r["title"])) for r in recs}
    for pub in data.get("publications", []):
        for p in by_title.get(norm_title(pub["title"]), ()):
            key = (p["venue"], p["year"], norm_title(p["title"]))
            if key in have or p["year"] not in YEARS:
                continue
            have.add(key)
            recs.append({"venue": p["venue"], "year": p["year"], "track": p["track"], "title": p["title"],
                         "status": "accepted", "pres": p["pres"], "url": p["url"],
                         "authors": [a["name"] for a in p["authors"]],
                         "match": "title of a publication on their OpenReview profile, in the official list"})
    places = {norm_name(h["institution"]) for p in data.get("profiles", []) for h in p.get("history", [])
              if len(h.get("institution") or "") > 5}
    for v in g["variants"]:
        for p, i in acc.by_name.get(v, ()):
            key = (p["venue"], p["year"], norm_title(p["title"]))
            aff = norm_name(p["authors"][i]["aff"] or "")
            if key in have or p["year"] not in YEARS or not aff or not any(x in aff or aff in x for x in places):
                continue
            have.add(key)
            recs.append({"venue": p["venue"], "year": p["year"], "track": p["track"], "title": p["title"],
                         "status": "accepted", "pres": p["pres"], "url": p["url"],
                         "authors": [a["name"] for a in p["authors"]],
                         "match": f"name and affiliation ({p['authors'][i]['aff']}, a post on their OpenReview profile)"})
    names = set(g["variants"]) | {norm_name(n) for p in data.get("profiles", []) for n in p.get("names", [])}
    rows, seen_rows = [], set()
    for row in (x for xs in bsd.load_self_reported(load_roster())[0].values() for x in xs):
        k = (row["venue"], row["year"], norm_title(row["title"]))
        if k not in seen_rows:
            seen_rows.add(k)
            rows.append(row)
    for row in rows:
        key = (row["venue"], row["year"], norm_title(row["title"]))
        if key in have or row["year"] not in YEARS or not any(norm_name(a) in names for a in row["authors"]):
            continue
        have.add(key)
        official = acc.find(row["venue"], row["year"], row["title"])
        recs.append({"venue": row["venue"], "year": row["year"], "track": official["track"] if official else row["track"],
                     "title": official["title"] if official else row["title"], "status": "accepted",
                     "pres": (official or {}).get("pres", ""), "url": (official or {}).get("url") or row.get("source_url", ""),
                     "authors": [a["name"] for a in official["authors"]] if official else row["authors"],
                     "unofficial": not official,
                     "match": f"named on {row['label']} (an entry of {row['owner']})" + ("" if official else "; not in the official list yet")})
    for row in json.loads(HAND.read_text(encoding="utf-8")) if HAND.exists() else []:
        key = (row["venue"], row["year"], norm_title(row["title"]))
        if g["slug"] not in row["slugs"] or key in have:
            continue
        have.add(key)
        recs.append({"venue": row["venue"], "year": row["year"], "track": "main", "title": row["title"],
                     "status": row["status"], "pres": row.get("pres", ""), "url": row["url"], "authors": row["authors"],
                     "unofficial": True, "match": f"named on {row['source']} (their own page), decision public on OpenReview"})
    review = json.loads(UNDER_REVIEW.read_text(encoding="utf-8")) if UNDER_REVIEW.exists() else {}
    for p in review.get("papers", []) + review.get("outside", []):
        key = ("iclr", review["year"], norm_title(p["title"]))
        if not bsd.judged(p) or key in have or not any(norm_name(a) in names for a in p.get("authors") or []):
            continue
        have.add(key)
        recs.append({"venue": "iclr", "year": review["year"], "track": "main", "title": p["title"], "status": "accepted",
                     "pres": "", "url": f"https://openreview.net/forum?id={p['forum']}", "authors": p["authors"],
                     "unofficial": True, "potential": True, "decided": p["forum"] in bsd.known_decisions(),
                     "match": f"potential: mean review score {p['mean']} on a submission under review, named on its preprint"})
    counted, other = [], []
    for r in bsd.one_per_forum(recs):
        if r["year"] not in YEARS or norm_title(r["title"]) in g["not_theirs"]:
            continue
        if r["track"] == "main" and (r["status"] == "accepted" or r["status"] in NOT_ACCEPTED):
            counted.append(r)
        else:
            other.append(r)
    leads, seen = [], set()
    mine = {norm_title(r["title"]) for r in recs}
    for v in g["variants"]:
        for p, i in acc.by_name.get(v, ()):
            k = (p["venue"], p["year"], norm_title(p["title"]))
            if k in seen or norm_title(p["title"]) in mine or p["track"] != "main":
                continue
            seen.add(k)
            leads.append({"venue_name": VENUE_NAME[p["venue"]], "year": p["year"], "title": nice_title(p["title"]),
                          "url": p["url"], "name": p["authors"][i]["name"], "aff": p["authors"][i]["aff"]})
    leads.sort(key=lambda x: (-x["year"], x["venue_name"], x["title"]))
    return data, counted, other, leads


def period_cutoffs():
    return {"year": RECENT_FROM, "all": ""}


def decided(r):
    return DECISION_DATES.get(r["venue"], {}).get(r["year"]) or f"{r['year']}-12-31"


def in_period(venue, year, cutoff):
    return not cutoff or DECISION_DATES.get(venue, {}).get(year, "9999") >= cutoff


def professor_scores(professors, cutoff):
    return [round(sum(1 / max(len(e["author_links"]), 1) for e in p["accepted_papers"]
                      if in_period(e["venue"], e["year"], cutoff)), 2) for p in professors]


def rank_among(score, scores):
    return 1 + sum(1 for x in scores if x > score)


def award_rows(professors, rows):
    keys = [award_key(p["awards"]) for p in professors]
    out = []
    for r in rows:
        a = award_counts(r["accepted_papers"])
        if r["identified"] and a["total"]:
            out.append({"slug": r["slug"], "name": r["name"], "awards": a,
                        "rank": 1 + sum(1 for k in keys if k > award_key(a))})
    out.sort(key=lambda x: (x["rank"], x["name"]))
    return out


def build(acc=None):
    guests = load_guests()
    if not guests:
        if OUT.exists():
            OUT.unlink()
        return
    import build_site_data as bsd
    extra = WORK / "guest_topics.json"
    if extra.exists():
        bsd.EXTRA_TOPICS.update(json.loads(extra.read_text(encoding="utf-8")))
    if acc is None:
        coverage = json.loads((WORK / "coverage.json").read_text(encoding="utf-8"))
        acc = bsd.Accepted(with_pdf_affiliations(read_jsonl_gz(ACCEPTED), []), coverage)
    professors = json.loads((FRONTEND / "data" / "professors.json").read_text(encoding="utf-8"))
    cutoffs = period_cutoffs()
    prof_scores = {k: professor_scores(professors, c) for k, c in cutoffs.items()}
    cites_file = WORK / "guest_citations.json"
    cites = json.loads(cites_file.read_text(encoding="utf-8")) if cites_file.exists() else {}
    rev_file = WORK / "guest_reviews.json"
    bsd.review_scores(None)
    if rev_file.exists():
        for f, pairs in json.loads(rev_file.read_text(encoding="utf-8")).items():
            bsd.review_scores.table.setdefault(f, pairs)
    rows = []
    for g in guests:
        data, counted, other, leads = records_of(g, acc)
        accepted = sorted((r for r in counted if r["status"] == "accepted"),
                          key=lambda r: (decided(r), r["title"].lower()), reverse=True)
        profile = (data.get("profiles") or [{}])[0]
        identified = bool(data)
        periods = {}
        for key, cutoff in cutoffs.items():
            mine = [r for r in accepted if in_period(r["venue"], r["year"], cutoff)]
            score = round(sum(1 / max(len(r["authors"]), 1) for r in mine), 2)
            periods[key] = {"score": score, "accepted": len(mine), "unofficial": sum(1 for r in mine if r.get("unofficial")),
                            "not_accepted": sum(1 for r in counted if r["status"] in NOT_ACCEPTED
                                                and in_period(r["venue"], r["year"], cutoff)),
                            "rank": rank_among(score, prof_scores[key]) if identified else None,
                            "entropy": bsd.topic_entropy([r for r in counted if in_period(r["venue"], r["year"], cutoff)]),
                            "venues": ", ".join(f"{VENUE_NAME[v]} {n}" for v, n in
                                                sorted(collections.Counter(r["venue"] for r in mine).items(),
                                                       key=lambda t: VENUE_KEYS.index(t[0])))}
        rows.append({
            "slug": g["slug"], "name": data.get("preferred_name") or g["name"], "note": g["notes"], "identified": identified,
            "openreview_ids": data.get("profile_ids") or g["openreview_ids"],
            "profile_url": f"https://openreview.net/profile?id={g['openreview_ids'][0]}" if g["openreview_ids"] else "",
            "post": next((f"{h['position']}, {h['institution']}" for h in profile.get("history", [])
                          if not h["end"] or h["end"] >= LAST_YEAR), ""),
            "fetched": (data.get("fetched_at") or "")[:10], "periods": periods,
            "accepted_papers": [entry(r, 1 / max(len(r["authors"]), 1)) for r in accepted],
            "not_accepted_papers": [entry(r, 0) for r in sorted((r for r in counted if r["status"] in NOT_ACCEPTED),
                                                                 key=lambda r: (decided(r), r["title"].lower()), reverse=True)],
            "leads": leads[:MAX_LEADS], "leads_total": len(leads),
        })
        for r in rows[-1]["accepted_papers"]:
            c = cites.get(re.sub(r"[^a-z0-9]", "", r["title"].lower()))
            if c is not None:
                r["cites"] = c
            m = bsd.iclr_mean4(r) if r["venue_name"] == "ICLR" else None
            if m is not None:
                r["avg4"] = round(m, 2)
    order = {}
    for key in cutoffs:
        ranked = sorted(rows, key=lambda r: (not r["identified"], -r["periods"][key]["score"], -r["periods"][key]["accepted"], r["name"]))
        order[key] = [r["slug"] for r in ranked]
    rows.sort(key=lambda r: order["all"].index(r["slug"]))
    stats = {}
    for key in cutoffs:
        sc = sorted(prof_scores[key], reverse=True)
        stats[key] = {"top": sc[0] if sc else 0, "median": sc[len(sc) // 2] if sc else 0, "order": order[key]}
    write_json(OUT, {"professors": len(professors), "from": {k: v for k, v in cutoffs.items()}, "periods": stats, "guests": rows,
                    "awards": award_rows(professors, rows)})
    print(f"{len(rows)} guests -> {OUT} (git-ignored)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Guests: people the maintainer names, scored like the professors, for a local-only page.")
    ap.add_argument("--fetch", nargs="*", metavar="SLUG", help="fetch their OpenReview records first (all, or these)")
    args = ap.parse_args()
    if args.fetch is not None:
        fetch(set(args.fetch))
    build()

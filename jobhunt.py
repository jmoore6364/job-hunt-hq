#!/usr/bin/env python3
"""Job hunt engine. The easy way to use it is the web app: double-click "Job Hunt.bat".

Command line (optional):
  python jobhunt.py fetch             search job boards (+ company boards). No AI, no cost.
  python jobhunt.py score 3 7 12-15   AI-score only the jobs you picked; writes report.md
  python jobhunt.py skip 4 5 8-11     hide jobs you are not interested in
Numbers are the job numbers shown in the app and in `tracker.py list`."""
import json, re, html, sys, time, shutil, pathlib
import requests, yaml
import tracker

HERE = pathlib.Path(__file__).parent
CONFIG = HERE / "config.yaml"
UA = {"User-Agent": "personal-jobhunt/0.1"}
BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}

def say(msg, err=False):
    """Progress output. The web app replaces this to show progress on the page."""
    print(msg, file=sys.stderr if err else sys.stdout, flush=True)

def strip(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()

def clean(v):
    """pandas gives NaN/None for missing cells; turn those into ''."""
    return "" if v is None or v != v else str(v).strip()

# ---------- config ----------

def load_config():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

class _Dumper(yaml.SafeDumper): pass
_Dumper.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))

def save_config(cfg):
    backup = HERE / "config.backup.yaml"
    if not backup.exists(): shutil.copy(CONFIG, backup)   # keep the hand-written original, comments and all
    if isinstance(cfg.get("profile"), str):                # trailing spaces would stop YAML using a readable block
        cfg["profile"] = "\n".join(l.rstrip() for l in cfg["profile"].replace("\r", "").split("\n")).strip() + "\n"
    CONFIG.write_text(yaml.dump(cfg, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100000), encoding="utf-8")

# ---------- sources ----------

def greenhouse(slug):
    r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", headers=UA, timeout=30)
    r.raise_for_status()
    for j in r.json()["jobs"]:
        yield dict(id=f"gh:{slug}:{j['id']}", company=slug, title=j["title"],
                   location=(j.get("location") or {}).get("name", ""),
                   url=j["absolute_url"], desc=strip(j.get("content")))

def lever(slug):
    r = requests.get(f"https://api.lever.co/v0/postings/{slug}?mode=json", headers=UA, timeout=30)
    r.raise_for_status()
    for j in r.json():
        yield dict(id=f"lv:{slug}:{j['id']}", company=slug, title=j["text"],
                   location=(j.get("categories") or {}).get("location", ""),
                   url=j["hostedUrl"], desc=j.get("descriptionPlain", ""))

def ashby(slug):
    r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", headers=UA, timeout=30)
    r.raise_for_status()
    for j in r.json()["jobs"]:
        yield dict(id=f"ab:{slug}:{j['id']}", company=slug, title=j["title"],
                   location=j.get("location", ""), url=j["jobUrl"],
                   desc=j.get("descriptionPlain", ""))

SOURCES = dict(greenhouse=greenhouse, lever=lever, ashby=ashby)

def job_boards(s, stop=lambda: False):
    """Search LinkedIn / Indeed / etc. through the JobSpy library."""
    from jobspy import scrape_jobs
    searches = []
    for term in s.get("terms") or []:
        if s.get("remote"): searches.append((term, "United States", True))
        if s.get("local"): searches.append((term, s["local"], False))
    for i, (term, loc, remote) in enumerate(searches):
        if i:   # LinkedIn answers 429 (blocked) when searched back to back
            for _ in range(int(s.get("pause_seconds", 20))):
                if stop(): return
                time.sleep(1)
        if stop(): return
        label = f"'{term}' / {'remote' if remote else loc}"
        say(f"Searching {label} ({i + 1} of {len(searches)})...")
        try:
            df = scrape_jobs(site_name=s.get("sites") or ["linkedin", "indeed"], search_term=term, location=loc,
                             is_remote=remote, distance=s.get("distance_miles", 35),
                             results_wanted=s.get("results_per_search", 25), hours_old=s.get("hours_old", 72),
                             country_indeed="USA", fetch_description=False, verbose=0)
        except Exception as e:
            say(f"! search {label}: {e}", err=True); continue
        say(f"  {label}: {len(df)} results")
        for r in df.to_dict("records"):
            lo, hi, per = clean(r.get("min_amount")), clean(r.get("max_amount")), clean(r.get("interval"))
            salary = f"${float(lo):,.0f} - ${float(hi):,.0f} {per}".strip() if lo and hi else ""
            location = clean(r.get("location"))
            # The site's remote filter is not reliable, so say where the label came from rather than claiming "Remote".
            if remote and "remote" not in location.lower(): location = f"{location} (listed as remote)".strip()
            yield dict(id=f"{r['site']}:{r['id']}", company=clean(r.get("company")), title=clean(r.get("title")),
                       location=location, url=clean(r.get("job_url")), desc=clean(r.get("description")),
                       source=clean(r.get("site")), posted=clean(r.get("date_posted")), salary=salary)

# ---------- Dice ----------
# Dice's robots.txt disallows its search URLs (/jobs?q=...) but allows its keyword landing pages
# (/jobs/q-<term>-l-<place>-jobs) and job pages (/job-detail/...), so only those are used, slowly.
# Both pages embed their data in the Next.js stream (self.__next_f.push), which is parsed here.

def _next_stream(text):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', text)
    return "".join(json.loads(c) for c in chunks)

def _dice_slug(s):
    return requests.utils.quote(s.strip().lower().replace(" ", "+"), safe="+,.")

def dice_page(term, place="", page=1):
    url = f"https://www.dice.com/jobs/q-{_dice_slug(term)}" + (f"-l-{_dice_slug(place)}" if place else "") + "-jobs"
    r = requests.get(url, params={"page": page} if page > 1 else None, headers=BROWSER_UA, timeout=30)
    r.raise_for_status()
    stream = _next_stream(r.text)
    i = stream.find('"jobList":{"data":')
    if i < 0: return []
    return json.JSONDecoder().raw_decode(stream, i + len('"jobList":{"data":'))[0]

def dice(s, stop=lambda: False):
    """Search Dice: for each term, '<term> remote' (kept only if Dice marks it remote) and '<term>' around
    `local`. Landing pages aren't sorted by date, so postings older than dice_days are dropped here."""
    import datetime
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=int(s.get("dice_days", 7)))
    searches = []
    for term in s.get("terms") or []:
        if s.get("remote"): searches.append((f"{term} remote", "", True))
        if s.get("local"): searches.append((term, s["local"], False))
    for i, (term, place, remote) in enumerate(searches):
        label = f"Dice '{term}'" + (f" / {place}" if place else "")
        say(f"Searching {label} ({i + 1} of {len(searches)})...")
        kept = 0
        for page in range(1, int(s.get("dice_pages", 2)) + 1):
            if stop(): return
            time.sleep(3)   # be gentle
            try:
                jobs = dice_page(term, place, page)
            except Exception as e:
                say(f"! {label}: {e}", err=True); break
            if not jobs: break
            for j in jobs:
                types = j.get("workplaceTypes") or []
                if remote and not (j.get("isRemote") or "Remote" in types): continue
                try:
                    if datetime.datetime.fromisoformat(j["postedDate"].replace("Z", "+00:00")) < cutoff: continue
                except (KeyError, ValueError): pass
                loc = ((j.get("jobLocation") or {}).get("displayName") or "").replace(", USA", "")
                if "Remote" in types: loc = f"Remote{' (' + loc + ')' if loc else ''}"
                sal = (j.get("salary") or "").replace("USD ", "$").replace(".00", "")
                kept += 1
                yield dict(id=f"dice:{j['guid']}", company=j.get("companyName") or "", title=j.get("title") or "",
                           location=loc, url=j["detailsPageUrl"], desc=j.get("summary") or "",
                           source="dice", posted=(j.get("postedDate") or "")[:10], salary=sal)
        say(f"  {label}: {kept} recent results")

def dice_description(url):
    """The full description from a Dice job page (its schema.org JobPosting data)."""
    r = requests.get(url, headers=BROWSER_UA, timeout=30)
    r.raise_for_status()
    stream = _next_stream(r.text)
    i = stream.find('"@type": "JobPosting"')
    if i < 0: return ""
    start = stream.rfind("{", 0, stream.rfind('"@context"', 0, i))
    try:
        return strip(json.JSONDecoder().raw_decode(stream, start)[0].get("description", ""))
    except ValueError:
        return ""

def title_ok(job, f):
    t = job["title"].lower()
    if f.get("title_include") and not any(k in t for k in f["title_include"]): return False
    return not any(k in t for k in f.get("title_exclude") or [])

def location_ok(job, f):
    loc = (job["location"] or "").lower()
    return not f.get("location_include") or any(k in loc for k in f["location_include"])

def fetch_description(job):
    """LinkedIn search results come without descriptions; fetch one when a job is actually opened or picked."""
    if "dice.com/job-detail/" in (job["url"] or ""):
        return dice_description(job["url"])
    # Jobs found by the search are "linkedin:li-<id>"; jobs added by hand only have the posting's link.
    m = re.match(r"linkedin:li-(\d+)$", job["job_id"] or "") or re.search(r"linkedin\.com/jobs/view/(\d+)", job["url"] or "")
    if not m: return ""
    for wait in (0, 8, 20, 45):   # LinkedIn answers 429 when asked too quickly; back off and try again
        if wait:
            say(f"  LinkedIn is rate-limiting; trying again in {wait} seconds...")
            time.sleep(wait)
        r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}", headers=BROWSER_UA, timeout=30)
        if r.status_code != 429: break
    r.raise_for_status()
    body = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', r.text, re.S)
    return strip(body.group(1) if body else "")

def ensure_description(n):
    """Return the job's description, fetching and saving it first if we don't have it yet."""
    r = tracker.get(n)
    if r["descr"]: return r["descr"]
    desc = fetch_description(r)
    if desc: tracker.set_descr(n, desc)
    return desc

# ---------- stage 1: find jobs (no AI) ----------

def fetch_jobs(stop=lambda: False):
    cfg = load_config(); f = cfg.get("filters") or {}
    key = lambda company, title: (company.lower().strip(), title.lower().strip())
    known = {key(r["company"] or "", r["title"] or "") for r in tracker.rows()}
    found = added = 0

    def take(job):
        nonlocal found, added
        found += 1
        k = key(job["company"], job["title"])
        if k in known: return               # same role already tracked (or posted in several cities / on several sites)
        known.add(k)
        added += tracker.add(job)

    s = cfg.get("search") or {}
    jobspy_sites = [x for x in (s.get("sites") or ["linkedin", "indeed"]) if x != "dice"]
    if s and jobspy_sites:
        for job in job_boards({**s, "sites": jobspy_sites}, stop):
            if job["title"] and job["url"] and title_ok(job, f): take(job)
    if "dice" in (s.get("sites") or []) and not stop():
        for job in dice(s, stop):
            if job["title"] and title_ok(job, f): take(job)
    for ats, slugs in (cfg.get("companies") or {}).items():
        for slug in slugs or []:
            if stop(): break
            try:
                jobs = [j for j in SOURCES[ats](slug) if title_ok(j, f) and location_ok(j, f)]
            except Exception as e:
                say(f"! {ats}/{slug}: {e}", err=True); continue
            say(f"  {slug}: {len(jobs)} matching postings")
            for j in jobs: take({**j, "location": j["location"] or "", "source": ats})
    say(f"Done: {found} postings passed the title filter, {added} are new.")
    return found, added

# ---------- stage 2: AI scoring of the jobs you picked ----------

PROMPT = """You are screening a job posting for a candidate.

CANDIDATE:
{profile}

JOB: {title} at {company} ({location})
{desc}

How to judge experience with new technology: for AI, LLMs, agents, agentic coding, MCP and other
tools that have only existed in usable form for a year or two, judge the candidate by what he has
actually built and shipped (production work, substantial side projects, depth of design), not by
how many years he has done it. Do not lower the score because a posting asks for more years of
such experience than the technology has realistically existed; at most mention it in red_flags.
Years-of-experience requirements for established skills still count normally.

Reply with ONLY JSON: {{"score": 0-100 fit, "why": "1-2 sentences", "red_flags": "short or empty",
"pitch": "3 sentence tailored opener the candidate could use, grounded ONLY in the profile above; invent nothing"}}"""

def score(client, model, profile, job):
    msg = client.messages.create(model=model, max_tokens=1500, messages=[{"role": "user",
        "content": PROMPT.format(profile=profile, desc=job["desc"][:6000], **{k: job[k] for k in ("title", "company", "location")})}])
    text = msg.content[0].text
    return json.loads(text[text.index("{"): text.rindex("}") + 1])

def score_jobs(ns, progress=lambda done, total: None, stop=lambda: False):
    import anthropic
    cfg = load_config()
    client = anthropic.Anthropic()  # uses ANTHROPIC_API_KEY
    ok = 0
    for i, n in enumerate(ns):
        if stop(): break
        progress(i, len(ns))
        r = tracker.get(n)
        had = bool(r["descr"])
        try: desc = ensure_description(n)
        except Exception as e: desc = ""; say(f"! #{n}: couldn't fetch the description ({e})", err=True)
        if not had and i + 1 < len(ns): time.sleep(3)   # space out description fetches so LinkedIn doesn't block them
        if not desc:
            say(f"! #{n} {r['title']}: no description available, not scored.", err=True); continue
        try:
            s = score(client, cfg["model"], cfg["profile"],
                      dict(title=r["title"], company=r["company"], location=r["location"] or "", desc=desc))
        except Exception as e:
            say(f"! scoring #{n} {r['title']}: {e}", err=True); continue
        tracker.set_score(n, s)   # saved immediately, so stopping loses nothing
        ok += 1
        say(f"Scored {s['score']}: {r['title']} @ {r['company']}")
    progress(len(ns), len(ns))
    write_report()
    return ok

def write_report():
    scored = tracker.rows("score IS NOT NULL AND status NOT IN ('skipped','rejected') ORDER BY score DESC")
    out = ["# Scored jobs\n"]
    for j in scored:
        out += [f"## {j['score']} — #{j['n']} {j['title']} @ {j['company']} ({j['location']})",
                j["url"], f"\n**Status:** {j['status']}" + (f"  |  **Salary:** {j['salary']}" if j["salary"] else ""),
                f"**Why:** {j['why']}", f"**Flags:** {j['flags'] or 'none'}", f"\n**Pitch:** {j['pitch']}\n"]
    (HERE / "report.md").write_text("\n".join(out), encoding="utf-8")

def numbers(args):
    out = []
    for a in " ".join(args).replace(",", " ").split():
        lo, _, hi = a.partition("-")
        out += range(int(lo), int(hi or lo) + 1)
    return out

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # odd characters in titles must not crash the console
    cmd, rest = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    try:
        if cmd == "fetch": fetch_jobs()
        elif cmd == "score" and rest: print(f"{score_jobs(numbers(rest))} scored -> report.md")
        elif cmd == "skip" and rest:
            for n in numbers(rest): tracker.set_status(n, "skipped")
        else: sys.exit(__doc__)
    except KeyboardInterrupt:
        print("\nInterrupted - everything done so far is saved.")

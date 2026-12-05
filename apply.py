#!/usr/bin/env python3
"""Open a tracked job's application form in a visible browser, pre-fill common fields, attach your
resume, then STOP so you can review, answer the custom questions, and click Submit yourself.
The web app's "Apply with auto-fill" button does this.  Command line: python apply.py <n>

The browser keeps its own profile in the .browser folder, so a site you sign in to (LinkedIn,
Indeed, Workday...) stays signed in next time."""
import re, sys, pathlib
import yaml
from playwright.sync_api import sync_playwright
import tracker

HERE = pathlib.Path(__file__).parent
FIELDS = [  # (label regex, profile key, name shown to you)
    (r"^\s*first\s*name|given\s*name", "first_name", "first name"), (r"^\s*last\s*name|surname|family\s*name", "last_name", "last name"),
    (r"^\s*(full|legal)?\s*name\b", "full_name", "name"),
    (r"e-?mail", "email", "email"), (r"phone|mobile", "phone", "phone"), (r"linkedin", "linkedin", "LinkedIn"),
    (r"website|portfolio", "website", "website"),
    (r"^\s*(street\s*)?address(\s*\(?(line)?\s*1\)?)?\s*\*?\s*$|^\s*street", "address", "street address"),
    (r"zip|postal\s*code", "zip", "ZIP"), (r"^\s*city\s*\*?\s*$", "city", "city"),
    (r"^\s*(current\s*)?location|^\s*city", "location", "location"),
]
APPLY = re.compile(r"^\s*(apply|i'?m interested)", re.I)

YES, NO = r"^\s*yes\b", r"^\s*no\b"
STATES = {"CO": "Colorado", "CA": "California", "WA": "Washington", "TX": "Texas", "NY": "New York", "AZ": "Arizona",
          "UT": "Utah", "OR": "Oregon", "FL": "Florida", "IL": "Illinois", "MA": "Massachusetts", "GA": "Georgia"}
# Questions answered from profile.yaml `answers:`. (label regex, answer key or None, typed text, option regex, name shown to you)
# The typed text goes into text boxes and is typed into searchable dropdowns; the option regex picks the
# dropdown option or radio button. Consent and privacy-notice boxes are never ticked: you do those yourself.
def questions(prof, job):
    a = prof.get("answers") or {}
    job = dict(job or {})
    def yn(key):
        """(typed text, option regex) for a Yes/No answer from profile.yaml; nothing when it is blank."""
        v = str(a.get(key) or "").strip()
        return (v or None, YES if v.lower() == "yes" else NO if v.lower() == "no" else None)
    st = str(prof.get("state") or "").strip()
    names = [st, STATES.get(st.upper(), "")] + [k for k, v in STATES.items() if v.lower() == st.lower()]
    state_re = (r"^\s*(" + "|".join(re.escape(x) for x in names if x) + r")\s*$") if st else None
    heard = "LinkedIn" if "linkedin" in (job.get("source") or "") + (job.get("url") or "") else a.get("how_did_you_hear", "")
    return [
        (r"preferred\s*(first\s*)?name", "preferred_name", a.get("preferred_name"), None, "preferred name"),
        (r"^\s*pronouns", "pronouns", a.get("pronouns"), None, "pronouns"),
        (r"^\s*country\b", "country", prof.get("country"), r"^\s*united states(?! minor)\b|^\s*usa?\b", "country"),
        (r"^\s*state\b|province", "state", prof.get("state"), state_re, "state"),
        (r"(legally\s*)?authori[sz]ed to work.*(united states|u\.?s\.?\b|us\b)", "authorized_to_work_in_us", *yn("authorized_to_work_in_us"), "work authorization"),
        (r"sponsor", "requires_sponsorship", *yn("requires_sponsorship"), "sponsorship"),
        (r"18 years|age of 18|over 18|at least 18", "over_18", *yn("over_18"), "over 18"),
        (r"willing to relocate|open to relocat", "willing_to_relocate", *yn("willing_to_relocate"), "relocation"),
        (r"(previously|ever)\s*(been\s*)?(employed|worked)|worked (for|at) .* before", "worked_for_company_before", *yn("worked_for_company_before"), "worked here before"),
        (r"how did you (hear|find|learn)|where did you (hear|find)|referral source|^\s*source\b", "how_did_you_hear", heard,
         re.escape(heard) if heard else None, "how you heard"),
        (r"salary|compensation (expectation|requirement)|desired (pay|compensation)", "salary_expectation",
         "$" + str(a.get("salary_expectation", "")) if a.get("salary_expectation") else None, None, "salary"),
        (r"earliest.*start|when can you start|available to start|notice period", "earliest_start", a.get("earliest_start"), None, "start date"),
        (r"travel", "travel_willingness", a.get("travel_willingness"), None, "travel"),
        (r"phone device type|phone type", "phone_type", "Mobile", r"^\s*(mobile|cell)", "phone type"),
        (r"identify my gender|^\s*gender\b", "gender", a.get("gender"), r"^\s*" + re.escape(a.get("gender", "x")) + r"\b", "gender"),
        (r"hispanic|latino", "hispanic_or_latino", a.get("hispanic_or_latino"), NO if a.get("hispanic_or_latino") == "No" else None, "Hispanic/Latino"),
        (r"race|ethnicity", "race", a.get("race"), r"^\s*white\b" if str(a.get("race", "")).startswith("White") else None, "race"),
        (r"veteran", "veteran_status", a.get("veteran_status"), r"^\s*i am not a (protected )?veteran|^\s*no\b|^\s*i am not\b", "veteran status"),
        (r"disabilit", "disability_status", a.get("disability_status"), r"do(n'?t| not) have a disability|^\s*no\b", "disability status"),
    ]

def _has_value(box):
    """True when a field already holds an answer: typed text, a choice shown by a searchable dropdown,
    a Workday dropdown button showing something other than "Select One", or a Workday picker with a chosen item."""
    try:
        return box.evaluate("""e => {
            if (e.tagName === 'BUTTON') return !/^\\s*(select one|select|)\\s*$/i.test(e.innerText || '');
            if (e.value && e.value.trim()) return true;
            if (e.closest('[class*="control"]')?.querySelector('[class*="single-value"],[class*="multi-value"]')) return true;
            const wd = e.closest('[data-automation-id="multiSelectContainer"],[data-automation-id*="formField"]');
            return !!wd?.querySelector('[data-automation-id="selectedItem"],[data-automation-id="selectedItemList"] li');
        }""")
    except Exception: return True

def _first_try(box):
    """True the first time a field is seen, and marks it. The form is re-checked every few seconds while the
    window is open, so this keeps a field from being retried (or refilled after you clear it) over and over."""
    # Site search bars (LinkedIn's "City, state, or zip code" box) are never part of an application.
    try: return box.evaluate("""e => {
        if (e.type === 'search' || e.closest('header,nav,[role=search],[role=banner]')) return false;
        return e.dataset.jhTried ? false : (e.dataset.jhTried = '1', true); }""")
    except Exception: return False

def _answer_one(frame, box, text, option):
    """Answer one field. Returns True when it was filled."""
    if not box.is_visible() or _has_value(box) or not _first_try(box): return False
    tag = box.evaluate("e => e.tagName.toLowerCase()")
    role = box.get_attribute("role") or ""
    if tag == "button":
        # Workday dropdown: a button that opens a list. Typing jumps to the matching option in long lists.
        if not option or box.get_attribute("aria-haspopup") != "listbox": return False
        box.click(timeout=1500); frame.wait_for_timeout(500)
        opt = frame.get_by_role("option", name=re.compile(option, re.I)).first
        if opt.count() == 0 and text:
            frame.page.keyboard.type(str(text)[:15], delay=40); frame.wait_for_timeout(500)
            opt = frame.get_by_role("option", name=re.compile(option, re.I)).first
        if opt.count(): opt.click(timeout=1500); return True
        frame.page.keyboard.press("Escape"); return False
    if box.get_attribute("data-uxi-widget-type") == "selectinput" or box.get_attribute("data-automation-id") == "searchBox":
        # Workday search picker (e.g. "How did you hear about us?"): type, press Enter, click the match.
        if not text: return False
        box.fill(str(text)[:30], timeout=1500); box.press("Enter"); frame.wait_for_timeout(1500)
        want = re.compile(option or re.escape(str(text)), re.I)
        opt = frame.get_by_role("option", name=want).or_(frame.locator('[data-automation-id="promptOption"]', has_text=want)).first
        if opt.count(): opt.click(timeout=1500); return True
        box.fill("", timeout=1500); return False
    if tag == "select":
        if not option: return False
        pick = next((o for o in box.locator("option").all_inner_texts() if re.search(option, o, re.I)), None)
        if pick: box.select_option(label=pick, timeout=1500)
        return bool(pick)
    if role == "combobox" or box.get_attribute("aria-autocomplete"):
        if not option: return False
        box.click(timeout=1500)
        box.fill(str(text)[:20], timeout=1500)
        frame.wait_for_timeout(600)
        opt = frame.get_by_role("option", name=re.compile(option, re.I)).first
        if opt.count() == 0:            # some dropdowns only list options when the search box is empty
            box.fill("", timeout=1500); frame.wait_for_timeout(600)
            opt = frame.get_by_role("option", name=re.compile(option, re.I)).first
        if opt.count(): opt.click(timeout=1500); return True
        box.fill("", timeout=1500); box.press("Escape"); return False
    if tag == "textarea" or box.get_attribute("type") in (None, "", "text", "email", "tel", "url"):
        box.fill(str(text), timeout=1500); return True
    return False

def answer_questions(frame, prof, job, filled):
    for label, key, text, option, name in questions(prof, job):
        if not text: continue
        rx = re.compile(label, re.I)
        try:
            # Radio buttons: a group named by the question, with an option matching the answer.
            group = frame.get_by_role("radiogroup", name=rx).or_(frame.get_by_role("group", name=rx)).first
            if option and group.count():
                radio = group.get_by_role("radio", name=re.compile(option, re.I)).first
                if radio.count() and not group.get_by_role("radio", checked=True).count():
                    radio.check(timeout=1500)
                    if name not in filled: filled.append(name)
                continue
            # A form can ask the same thing twice (e.g. a company survey and the US government one), so answer each.
            # Pin each field by its id first: answering one dropdown can add elements and shift the matches.
            boxes = frame.get_by_label(rx)
            ids = boxes.evaluate_all("els => els.map(e => e.id)")[:3]
            for i, el_id in enumerate(ids):
                box = frame.locator(f'[id="{el_id}"]').first if el_id else boxes.nth(i)
                try:
                    if _answer_one(frame, box, text, option) and name not in filled: filled.append(name)
                except Exception: pass
        except Exception: pass

LOG = HERE / "fill.log"
_seen = {}
def debug(page, filled, attached):
    """Note in fill.log what the filler saw on each page (only when something changes), so a form it
    can't handle can be diagnosed without seeing the window."""
    try:
        info = page.evaluate("""() => [...document.querySelectorAll('input,textarea,select,button[aria-haspopup]')]
            .filter(e => e.offsetParent && e.type !== 'hidden')
            .map(e => (e.labels?.[0]?.innerText || e.getAttribute('aria-label') || e.name || e.id || '').trim().slice(0, 40))""")
        pw = page.locator("input[type=password]:visible").count()
        key = (page.url, len(info), pw, tuple(filled), attached)
        if _seen.get(id(page)) == key: return
        _seen[id(page)] = key
        import datetime
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%H:%M:%S} {page.url}\n  frames={len(page.frames)} visible password={pw} "
                    f"filled={filled} resume={attached}\n  fields={info[:40]}\n")
    except Exception as e:
        try: LOG.open("a", encoding="utf-8").write(f"  debug failed: {e}\n")
        except Exception: pass

def advance(page, prof):
    """Move through the screens before the form. On a Workday job page: click Apply, then Apply Manually.
    On a sign-in or create-account page: fill in your email only; the password is always yours to type.
    Never clicks anything that submits."""
    try:
        if "myworkdayjobs.com" in page.url or "myworkday.com" in page.url:
            if "/apply" not in page.url:
                btn = page.locator('[data-automation-id="adventureButton"]').or_(page.get_by_role("button", name=re.compile(r"^\s*apply\s*$", re.I))).first
                if btn.count() and btn.is_visible() and not page.evaluate("() => window.__jhApply"):
                    page.evaluate("() => { window.__jhApply = true }")
                    btn.click(timeout=3000); page.wait_for_timeout(1500)
            manual = page.locator('[data-automation-id="applyManually"]').or_(page.get_by_role("button", name=re.compile(r"apply manually", re.I))).first
            if manual.count() and manual.is_visible():
                manual.click(timeout=3000); page.wait_for_timeout(2000)
        if page.locator("input[type=password]:visible").count() and prof.get("email"):
            box = page.locator('input[type=email]:visible, [data-automation-id="email"]:visible').or_(page.get_by_label(re.compile(r"e-?mail", re.I))).first
            if box.count() and box.is_visible() and not _has_value(box) and _first_try(box):
                box.fill(str(prof["email"]), timeout=1500)
    except Exception: pass

def fill_frames(page, prof, resume, job=None):
    """Fill every recognisable field in the page and any embedded forms. Returns (filled names, resume attached?)."""
    filled, attached = [], False
    for frame in page.frames:
        try:
            # A sign-in form, not an application. Only a visible password box counts: Workday keeps a hidden
            # sign-in form on every page of its application.
            if frame.locator("input[type=password]:visible").count(): continue
        except Exception: continue
        for pattern, key, name in FIELDS:
            if not prof.get(key) or name in filled: continue
            try:
                box = frame.get_by_label(re.compile(pattern, re.I)).first
                if box.count() == 0 or not box.is_visible() or _has_value(box) or not _first_try(box): continue
                if (box.get_attribute("role") or "") == "combobox":
                    # A city search only suggests places while you type, so type it key by key, then pick
                    # the suggestion for your own city and state (e.g. "Springfield, Illinois, United States").
                    box.click(timeout=1500)
                    box.press_sequentially(str(prof.get("city") or prof[key]).split(",")[0], delay=60, timeout=5000)
                    frame.wait_for_timeout(2500)
                    state = STATES.get(str(prof.get("state", "")).upper(), str(prof.get("state", "")))
                    want = re.compile(rf"{re.escape(str(prof.get('city', '')))}.*\b({re.escape(state)}|{re.escape(str(prof.get('state', '')))})\b", re.I)
                    opt = frame.get_by_role("option", name=want).first
                    if opt.count() == 0: opt = frame.get_by_role("option").first
                    if opt.count() == 0: box.fill("", timeout=1500); box.press("Escape"); continue
                    opt.click(timeout=1500)
                else:
                    box.fill(str(prof[key]), timeout=1500)
                filled.append(name)
            except Exception: pass
        answer_questions(frame, prof, job or {}, filled)
        if attached: continue
        try:
            files = frame.locator("input[type=file]")
            count = files.count()
            # Attach once per page: the form is re-checked while the window is open.
            if not count or frame.evaluate("() => !!window.__jhResume"): continue
            pick = 0
            for i in range(count):   # prefer the field that is clearly for the resume, not the cover letter
                tag = " ".join(files.nth(i).get_attribute(a) or "" for a in ("id", "name", "aria-label", "data-testid")).lower()
                if re.search(r"resume|cv", tag) and "cover" not in tag: pick = i; break
            files.nth(pick).set_input_files(str(resume), timeout=3000); attached = True
            frame.evaluate("() => { window.__jhResume = true }")
        except Exception: pass
    return filled, attached

def prefill(n, wait=None, headless=False, report=lambda r: None):
    """Open the application, fill what we can, then hold the window open.
    `wait(page)` decides how long; by default we wait until you close the browser window."""
    job = dict(tracker.get(n))
    prof = yaml.safe_load((HERE / "profile.yaml").read_text(encoding="utf-8"))
    prof.setdefault("full_name", f"{prof.get('first_name', '')} {prof.get('last_name', '')}".strip())
    resume = pathlib.Path(prof.get("resume_path") or "resume.docx")
    if not resume.is_absolute(): resume = HERE / resume
    import tailor
    resume = tailor.tailored_path(n) or resume   # the resume tailored for this job, when one has been made
    url = job["url"]
    with sync_playwright() as p:
        # Use your installed Google Chrome with a dedicated, remembered profile. (Chrome does not allow a
        # program to drive your everyday profile, so sign-ins are kept in this one instead: once per site.)
        try:
            ctx = p.chromium.launch_persistent_context(str(HERE / ".browser-chrome"), channel="chrome",
                                                       headless=headless, no_viewport=not headless)
        except Exception as e:
            if "already in use" in str(e) or "ProcessSingleton" in str(e): raise
            ctx = p.chromium.launch_persistent_context(str(HERE / ".browser"), headless=headless, no_viewport=not headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try: page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception: pass
        page.wait_for_timeout(2500)
        filled, attached = fill_frames(page, prof, resume, job)
        if not filled and not attached:
            # The form is often behind an "Apply" link or button, sometimes opening a new tab.
            for frame in page.frames:
                try:
                    btn = frame.get_by_role("link", name=APPLY).or_(frame.get_by_role("button", name=APPLY)).first
                    if btn.count() == 0: continue
                    btn.click(timeout=3000); break
                except Exception: pass
            page.wait_for_timeout(3000)
            page = ctx.pages[-1]
            filled, attached = fill_frames(page, prof, resume, job)
        result = dict(filled=filled, resume=attached, url=page.url, resume_name=resume.name)
        report(result)
        if wait: wait(page)
        else:
            # Keep watching every open tab until you close the window. When you sign in, click through to
            # the company's form (LinkedIn and Indeed work this way) or move to the next step of a
            # multi-page form (Workday keeps the same address for every step), new fields get filled.
            # Each field is only tried once, so nothing you change or clear gets overwritten.
            all_filled, any_attached = list(filled), attached
            while True:
                try:
                    if not ctx.pages: break
                    ctx.pages[0].wait_for_timeout(3000)
                    for pg in list(ctx.pages):
                        advance(pg, prof)
                        try: f, a = fill_frames(pg, prof, resume, job)
                        except Exception: continue   # a tab that is closing or navigating; try again next round
                        debug(pg, f, a)
                        if f or a:
                            all_filled += [x for x in f if x not in all_filled]; any_attached = any_attached or a
                            result = dict(filled=all_filled, resume=any_attached, url=pg.url, resume_name=resume.name); report(result)
                except Exception:
                    if not ctx.pages: break
        try: ctx.close()
        except Exception: pass
    return result

def describe(r):
    if not r["filled"] and not r["resume"]:
        return ("Nothing to fill in on this page yet. In the window that opened, sign in if asked (it will be remembered) "
                "and click Apply; the form will be filled in as soon as it appears.")
    parts = []
    if r["filled"]: parts.append("Filled in: " + ", ".join(r["filled"]))
    parts.append(f"resume attached ({r.get('resume_name', '')})" if r["resume"] else "resume NOT attached (no upload field found yet; attach it by hand)")
    return ". ".join(parts) + ". Check everything, answer the remaining questions and submit it yourself."

if __name__ == "__main__":
    n = int(sys.argv[1])
    job = tracker.get(n)
    if job["pitch"]: print("\nDrafted opener (copy if there's a cover letter field):\n" + job["pitch"] + "\n")
    prefill(n, report=lambda r: print(describe(r)),
            wait=lambda page: input("Review the form, fill the rest, SUBMIT yourself, then press Enter here... "))
    if input("Did you submit? [y/N] ").lower().startswith("y"):
        tracker.set_status(n, "applied"); print("Marked applied.")

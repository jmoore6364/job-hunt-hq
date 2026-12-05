#!/usr/bin/env python3
"""Make a resume tailored to one tracked job.  Command line: python tailor.py <n> [base.docx]

Starts from the base resume that fits the job best (executive, AI platform or engineer), keeps its
layout and formatting, and has Claude rework the summary, skills, bullet order and wording so the
parts of the candidate's background that the posting asks for come first. Claude may only use facts from
config.yaml's profile and profile.yaml's facts and written answers: nothing is invented.

Saves tailored/job-<n>-<company>.docx plus a .md file listing what changed and what the posting
asks for that the resume still can't claim. "Fill the form" attaches the tailored file for that job."""
import copy, json, re, sys, pathlib
import yaml
import docx
import tracker

HERE = pathlib.Path(__file__).parent
OUT = HERE / "tailored"
BASES = {"executive": "resume-executive.docx", "ai": "resume-ai-platform.docx", "engineer": "resume-engineer.docx"}
BULLET = re.compile(r"^\s*[•●▪\-\*]\s*")

def pick_base(title):
    t = (title or "").lower()
    if re.search(r"\b(director|head|vp|vice president|chief|cto|manager|management)\b", t): return "executive"
    if re.search(r"\b(ai|ml|llm|agent|agents|agentic|machine learning|genai)\b", t): return "ai"
    return "engineer"

def tailored_path(n):
    """The tailored resume for job n, if one has been made."""
    hits = sorted(OUT.glob(f"job-{n}-*.docx")) if OUT.exists() else []
    return hits[-1] if hits else None

def slug(s): return re.sub(r"[^a-z0-9]+", "-", (s or "job").lower()).strip("-")[:30] or "job"

def read_paragraphs(doc):
    """The resume as a list Claude can edit: single-run lines as text, multi-run lines as parts."""
    out = []
    for i, p in enumerate(doc.paragraphs):
        if not p.text.strip(): continue
        item = {"i": i}
        runs = [r for r in p.runs if r.text]
        if BULLET.match(p.text): item.update(kind="bullet", text=BULLET.sub("", p.text))
        elif len(runs) > 1: item.update(kind="parts", parts=[r.text for r in runs])
        else:
            item["text"] = p.text
            if p.text.isupper() and len(p.text) < 40: item["kind"] = "heading"
        out.append(item)
    return out

def set_paragraph(p, text=None, parts=None):
    """Replace a paragraph's words while keeping its formatting run by run."""
    runs = [r for r in p.runs if r.text]
    if not runs: p.add_run(text or "".join(parts or [])); return
    if BULLET.match(p.text) and text is not None:
        text = BULLET.match(p.text).group(0) + BULLET.sub("", text)
    if parts is not None and len(parts) == len(runs):
        for r, t in zip(runs, parts): r.text = t
        return
    if parts is not None: text = "".join(parts)
    # One run of text: keep a bold lead-in such as "Languages: " when the new text still starts with it.
    if len(runs) > 1 and text.startswith(runs[0].text.strip()):
        lead = runs[0].text
        runs[0].text = text[:len(lead)]; runs[1].text = text[len(lead):]
        for r in runs[2:]: r.text = ""
        return
    runs[0].text = text
    for r in runs[1:]: r.text = ""

PROMPT = """You are tailoring the candidate's resume for one job. Rework the resume so the experience this
posting cares about is easy to find, while staying 100% truthful.

THE JOB: {title} at {company} ({location})
{desc}

EVERYTHING TRUE ABOUT THE CANDIDATE (the only facts you may use):
{profile}

Extra facts he has confirmed:
{facts}

THE CURRENT RESUME, one entry per line of the document. "i" is the line number. Bullets are shown
without the bullet character. "parts" lines keep separate formatting per part (bold name, title,
dates...); edit them part by part and keep the same number of parts.
{resume}

Rules:
- Never invent anything: no new employers, titles, dates, numbers, technologies, team sizes or
  results that are not in the facts above. Rewording and reordering are fine; stretching is not.
- Do not change names, contact details, employers, job titles or dates.
- Lead with what the posting asks for: rewrite the headline and summary for this job, reorder and
  reword skills lines so the posting's must-haves come first, and reword or swap bullets to show the
  relevant work. Use the posting's own terms where they are true of the candidate.
- You may add a bullet under an existing role, or add a short project entry (for example Python or
  agent projects such as Peach, Creator, agent-pipeline or Job Hunt HQ) when the facts support it and the
  posting needs it. Make room by cutting or shortening weaker bullets: the current resume is {words}
  words and the result must stay at or under {limit} words (two pages). Count before you answer.
- "insert" lines go right after the "after" line, in the order you list them. To add a new entry, list
  its title line first, then its description, then its bullets, all with the same "after".
- Keep the writing plain and specific, in the same style as the current resume. No buzzword lists.

Reply with ONLY JSON:
{{"edits": [{{"i": line, "text": "new text"}} or {{"i": line, "parts": ["...", "..."]}}],
  "delete": [line, ...],
  "insert": [{{"after": line, "like": line to copy formatting from, "text": "..."}} or with "parts"],
  "changes": ["one short sentence per meaningful change, for the candidate to review"],
  "gaps": ["requirements in the posting the resume still cannot truthfully claim"]}}"""

def tailor(n, base=None, log=print):
    import anthropic
    cfg = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
    prof = yaml.safe_load((HERE / "profile.yaml").read_text(encoding="utf-8"))
    job = dict(tracker.get(n))
    if not job.get("descr"):
        import jobhunt
        log("Fetching the job description first...")
        job["descr"] = jobhunt.ensure_description(n)
    if not job.get("descr"): raise RuntimeError("no description is available for this job, so it can't be tailored")
    key = base or pick_base(job["title"])
    base_file = HERE / BASES.get(key, key)
    log(f"Tailoring {base_file.name} for {job['title']} at {job['company']}...")
    doc = docx.Document(base_file)
    lines = read_paragraphs(doc)
    facts = {**(prof.get("facts") or {}), **(prof.get("long_answers") or {})}
    words = sum(len(p.text.split()) for p in doc.paragraphs)
    prompt = PROMPT.format(
        title=job["title"], company=job["company"], location=job.get("location") or "", desc=job["descr"][:9000],
        profile=cfg["profile"], facts=yaml.safe_dump(facts, allow_unicode=True, width=200),
        resume="\n".join(json.dumps(x, ensure_ascii=False) for x in lines), words=words, limit=int(words * 1.05))
    # Streamed, because a long answer can take longer than the SDK allows for a single request.
    with anthropic.Anthropic().messages.stream(model=cfg["model"], max_tokens=32000,
                                               messages=[{"role": "user", "content": prompt}]) as stream:
        msg = stream.get_final_message()
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    if "{" not in text:
        raise RuntimeError(f"Claude didn't return a resume plan (stop reason: {msg.stop_reason}). Try again.")
    plan = json.loads(text[text.index("{"): text.rindex("}") + 1])

    paras = list(doc.paragraphs)   # line numbers refer to this original list
    for e in plan.get("edits", []):
        if 0 <= e.get("i", -1) < len(paras): set_paragraph(paras[e["i"]], e.get("text"), e.get("parts"))
    # Each new line goes straight after its anchor, so lines sharing an anchor are added last-first
    # to come out in the order Claude wrote them.
    inserts = [x for _, x in sorted(enumerate(plan.get("insert", [])), key=lambda t: (t[1].get("after", 0), t[0]), reverse=True)]
    for ins in inserts:
        a, like = ins.get("after", -1), ins.get("like", ins.get("after", -1))
        if not (0 <= a < len(paras) and 0 <= like < len(paras)): continue
        new = copy.deepcopy(paras[like]._p)
        paras[a]._p.addnext(new)
        set_paragraph(docx.text.paragraph.Paragraph(new, paras[a]._parent), ins.get("text"), ins.get("parts"))
    for d in plan.get("delete", []):
        if 0 <= d < len(paras):
            el = paras[d]._p
            if el.getparent() is not None: el.getparent().remove(el)

    OUT.mkdir(exist_ok=True)
    for old in OUT.glob(f"job-{n}-*"): old.unlink()
    out = OUT / f"job-{n}-{slug(job['company'])}.docx"
    doc.save(out)
    changes, gaps = plan.get("changes", []), plan.get("gaps", [])
    out.with_suffix(".md").write_text(
        f"# Tailored resume for #{n}: {job['title']} at {job['company']}\n\nStarted from {base_file.name}.\n\n## What changed\n"
        + "".join(f"- {c}\n" for c in changes) + "\n## Still not on the resume\n" + "".join(f"- {g}\n" for g in gaps),
        encoding="utf-8")
    tracker.add_note(n, f"Tailored resume made from {base_file.name}: {out.name}. Review it before sending.")
    log(f"Saved {out.name}: {len(changes)} changes.")
    return dict(file=out.name, base=base_file.name, changes=changes, gaps=gaps)

def summary(n):
    p = tailored_path(n)
    if not p: return None
    md = p.with_suffix(".md").read_text(encoding="utf-8") if p.with_suffix(".md").exists() else ""
    sect = lambda h: [l[2:] for l in md.split(f"## {h}\n", 1)[-1].split("\n## ")[0].splitlines() if l.startswith("- ")] if f"## {h}" in md else []
    base = re.search(r"Started from (\S+?\.docx)", md)
    return dict(file=p.name, base=base.group(1) if base else "", changes=sect("What changed"), gaps=sect("Still not on the resume"))

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    r = tailor(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
    print("\nWhat changed:\n" + "\n".join("- " + c for c in r["changes"]))
    print("\nStill not on the resume:\n" + "\n".join("- " + g for g in r["gaps"]))

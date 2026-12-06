#!/usr/bin/env python3
"""SQLite application tracker.  Usage:
  python tracker.py list [status]          list jobs (default: everything but skipped/rejected)
  python tracker.py show <n>               full details + notes
  python tracker.py set <n> <status> [note]
  python tracker.py note <n> <text>
  python tracker.py answers <n>            the questions the application asked, and what was answered
  python tracker.py add <company> <title> <url>   track a job you found yourself
  python tracker.py stats
Statuses: new, interested, applied, interview, offer, rejected, skipped"""
import sqlite3, sys, pathlib, datetime

DB = pathlib.Path(__file__).parent / "jobs.db"
STATUSES = ["new", "interested", "applied", "interview", "offer", "rejected", "skipped"]
EXTRA = ["descr", "source", "posted", "salary", "flags"]  # columns added after the first version

def conn():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(
        n INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT UNIQUE, company TEXT, title TEXT,
        location TEXT, url TEXT, score INTEGER, why TEXT, pitch TEXT,
        status TEXT DEFAULT 'new', applied_on TEXT, notes TEXT DEFAULT '', updated TEXT)""")
    have = {r["name"] for r in c.execute("PRAGMA table_info(jobs)")}
    for col in EXTRA:
        if col not in have: c.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
    # The questions an application asked and what was answered, so answers stay consistent and can be
    # reviewed before an interview.
    c.execute("""CREATE TABLE IF NOT EXISTS answers(
        id INTEGER PRIMARY KEY AUTOINCREMENT, n INTEGER REFERENCES jobs(n), question TEXT, answer TEXT,
        recorded TEXT)""")
    return c

def today(): return datetime.date.today().isoformat()

def add(job):
    """Insert a job; returns True if it was new, False if already tracked."""
    with conn() as c:
        cur = c.execute("""INSERT OR IGNORE INTO jobs(job_id,company,title,location,url,score,why,pitch,updated,
                                                      descr,source,posted,salary)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (job["id"], job["company"], job["title"], job.get("location", ""), job["url"],
                         job.get("score"), job.get("why"), job.get("pitch"), today(),
                         job.get("desc", ""), job.get("source", ""), job.get("posted", ""), job.get("salary", "")))
        return cur.rowcount == 1

def get(n):
    r = conn().execute("SELECT * FROM jobs WHERE n=?", (n,)).fetchone()
    if not r: sys.exit(f"no job #{n}")
    return r

def rows(where="1=1", args=()):
    return conn().execute(f"SELECT * FROM jobs WHERE {where}", args).fetchall()

def set_score(n, s):
    with conn() as c:
        c.execute("UPDATE jobs SET score=?, why=?, pitch=?, flags=?, updated=? WHERE n=?",
                  (s["score"], s.get("why"), s.get("pitch"), s.get("red_flags"), today(), n))

def set_descr(n, descr):
    with conn() as c:
        c.execute("UPDATE jobs SET descr=? WHERE n=?", (descr, n))

def set_status(n, status, note=""):
    if status not in STATUSES: sys.exit(f"status must be one of {STATUSES}")
    with conn() as c:
        c.execute("UPDATE jobs SET status=?, updated=?, applied_on=COALESCE(applied_on, ?) WHERE n=?",
                  (status, today(), today() if status == "applied" else None, n))
        if note: add_note(n, note, c)

def add_note(n, text, c=None):
    c = c or conn()
    with c:
        c.execute("UPDATE jobs SET notes = notes || ? WHERE n=?", (f"[{today()}] {text}\n", n))

def add_answers(n, qa):
    """Record an application's questions and answers: qa is a list of (question, answer) pairs.
    A question already recorded for this job is replaced, so re-recording is safe."""
    with conn() as c:
        for q, ans in qa:
            c.execute("DELETE FROM answers WHERE n=? AND question=?", (n, q))
            c.execute("INSERT INTO answers(n, question, answer, recorded) VALUES(?,?,?,?)", (n, q, ans, today()))

def answers(n):
    return conn().execute("SELECT question, answer, recorded FROM answers WHERE n=? ORDER BY id", (n,)).fetchall()

def main(a):
    if not a: sys.exit(__doc__)
    sys.stdout.reconfigure(errors="replace")
    cmd = a[0]
    if cmd == "list":
        q, args = "SELECT * FROM jobs", []
        if len(a) > 1: q += " WHERE status=?"; args = [a[1]]
        else: q += " WHERE status NOT IN ('skipped','rejected')"
        for r in conn().execute(q + " ORDER BY status='new' DESC, score DESC", args):
            score = "-" if r["score"] is None else r["score"]
            print(f"{r['n']:>4}  {r['status']:<10} {score:>3}  {r['company']} — {r['title']}  ({r['applied_on'] or r['updated']})")
    elif cmd == "show":
        r = get(int(a[1]))
        for k in r.keys():
            v = r[k]
            if k == "descr" and v and len(v) > 400: v = v[:400] + " ..."
            print(f"{k}: {v}")
        qa = answers(int(a[1]))
        if qa: print("\nAPPLICATION ANSWERS")
        for r in qa: print(f"Q: {r['question']}\nA: {r['answer']}\n")
    elif cmd == "answers":
        for r in answers(int(a[1])): print(f"Q: {r['question']}\nA: {r['answer']}\n")
    elif cmd == "set": set_status(int(a[1]), a[2], " ".join(a[3:]))
    elif cmd == "note": add_note(int(a[1]), " ".join(a[2:]))
    elif cmd == "add":
        add(dict(id=f"manual:{a[3]}", company=a[1], title=a[2], url=a[3]))
    elif cmd == "stats":
        for r in conn().execute("SELECT status, COUNT(*) c FROM jobs GROUP BY status"): print(f"{r['status']:<10} {r['c']}")
    else: sys.exit(__doc__)

if __name__ == "__main__":
    main(sys.argv[1:])

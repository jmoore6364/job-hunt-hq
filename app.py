#!/usr/bin/env python3
"""Local web app for the job hunt. Start it by double-clicking "Job Hunt.bat" (or: python app.py).
It only listens on this computer (127.0.0.1)."""
import json, os, sys, time, socket, logging, mimetypes, threading, webbrowser, pathlib, urllib.parse
import yaml
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import jobhunt, tracker

HERE = pathlib.Path(__file__).parent
HOST, PORT = "127.0.0.1", int(os.environ.get("JOBHUNT_PORT", 8765))
ORIGIN = f"http://{HOST}:{PORT}"

# One background job at a time (a search or a scoring run); the page polls its progress.
LOCK = threading.Lock()
TASK = dict(kind="", running=False, log=[], done=0, total=0, stop=False, rev=0, notice="")

def log(msg, err=False):
    TASK["log"] = (TASK["log"] + [str(msg)])[-200:]
    TASK["rev"] += 1

jobhunt.say = log

class _JobSpyLog(logging.Handler):
    def emit(self, record):
        msg = record.getMessage()
        log("! LinkedIn is rate-limiting; its results may be incomplete this time." if "429" in msg else f"! {msg}")
_spy = logging.getLogger("jobspy"); _spy.addHandler(_JobSpyLog()); _spy.propagate = False

def start_task(kind, fn):
    with LOCK:
        if TASK["running"]: return False
        TASK.update(kind=kind, running=True, log=[], done=0, total=0, stop=False)
    def run():
        try: fn()
        except Exception as e: log(f"! {type(e).__name__}: {e}")
        finally:
            TASK["running"] = False; TASK["rev"] += 1
    threading.Thread(target=run, daemon=True).start()
    return True

stopped = lambda: TASK["stop"]
def progress(done, total): TASK.update(done=done, total=total); TASK["rev"] += 1

APPLYING = [0]   # form windows open right now; the app never restarts itself while one is open

def start_apply(n):
    def run():
        APPLYING[0] += 1
        try:
            import importlib, apply
            importlib.reload(apply)   # pick up filler fixes without restarting the app
            def report(r): TASK["notice"] = apply.describe(r)
            apply.prefill(n, report=report)
        except Exception as e:
            msg = str(e)
            TASK["notice"] = ("An application window is already open. Close it first, then try again."
                              if "user data directory is already in use" in msg or "ProcessSingleton" in msg
                              else f"Couldn't open the application form: {msg[:200]}")
        finally: APPLYING[0] -= 1
    threading.Thread(target=run, daemon=True).start()

def code_stamp():
    return {p.name: p.stat().st_mtime for p in HERE.glob("*.py")}

def restart_on_change(server):
    """Restart the app by itself when its Python code changes, so a fix takes effect without anyone
    restarting it by hand. Waits until no search, scoring, tailoring or form window is running, and
    skips a change that doesn't load (a half-saved file), trying again once it is fixed."""
    import subprocess
    seen = code_stamp()
    while True:
        time.sleep(3)
        now = code_stamp()
        if now == seen or TASK["running"] or APPLYING[0]: continue
        check = subprocess.run([sys.executable, "-c", "import app, apply, tailor"], cwd=HERE, capture_output=True)
        if check.returncode:
            seen = now; continue
        server.server_close()   # free the port for the new copy
        info = None
        if sys.platform == "win32":   # a new minimised window, like the one it was started in
            info = subprocess.STARTUPINFO(); info.dwFlags |= subprocess.STARTF_USESHOWWINDOW; info.wShowWindow = 7
        subprocess.Popen([sys.executable, str(HERE / "app.py"), "--no-browser"], cwd=HERE, startupinfo=info,
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        os._exit(0)

LIST_FIELDS = ["n", "company", "title", "location", "url", "score", "why", "pitch", "flags", "status",
               "applied_on", "notes", "updated", "source", "posted", "salary"]

def job_list():
    return [{**{k: r[k] for k in LIST_FIELDS}, "has_desc": bool(r["descr"])} for r in tracker.rows("1=1 ORDER BY n DESC")]

SETTINGS_KEYS = ["search", "companies", "filters", "model", "profile"]

# ---------- command center: app settings, answer bank, scheduled checks ----------

DIST = HERE / "web" / "dist"            # the built React app (cd web && npm run build)
APP_FILE = HERE / "app_settings.json"
PROFILE = HERE / "profile.yaml"
APP_DEFAULTS = dict(auto_check=False, check_hours=4, notify_desktop=True, notify_min_score=0,
                    quiet_start="", quiet_end="", remind_days=7, last_seen_n=0,
                    last_check="", last_added=0,
                    backup_dir="", backup_extra=[])   # used by backup.py; edit app_settings.json by hand
APP_EDITABLE = ["auto_check", "check_hours", "notify_desktop", "notify_min_score", "quiet_start", "quiet_end", "remind_days"]
PROFILE_SECTIONS = ["answers", "long_answers", "facts"]

def load_app():
    try: saved = json.loads(APP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError): saved = dict(last_seen_n=max_job_n())   # first run: nothing counts as "new" yet
    return {**APP_DEFAULTS, **{k: v for k, v in saved.items() if k in APP_DEFAULTS}}

def save_app(changes):
    cfg = {**load_app(), **changes}
    APP_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg

def max_job_n():
    return tracker.conn().execute("SELECT COALESCE(MAX(n), 0) FROM jobs").fetchone()[0]

def load_profile():
    prof = yaml.safe_load(PROFILE.read_text(encoding="utf-8")) or {}
    out = {k: prof.get(k) or {} for k in PROFILE_SECTIONS}
    out["contact"] = {k: v for k, v in prof.items() if k not in PROFILE_SECTIONS}
    out["resumes"] = sorted(f.name for f in HERE.glob("resume*.docx") if "backup" not in f.name)
    return out

def save_profile(changes):
    """Rewrite the answer sections of profile.yaml. The first save keeps the hand-written file as a backup."""
    backup = HERE / "profile.backup.yaml"
    if not backup.exists(): backup.write_bytes(PROFILE.read_bytes())
    prof = yaml.safe_load(PROFILE.read_text(encoding="utf-8")) or {}
    for k in PROFILE_SECTIONS:
        if k in changes:
            if not isinstance(changes[k], dict): raise ValueError(f"{k} must be a set of named answers")
            prof[k] = {str(a): str(b) for a, b in changes[k].items() if str(a).strip()}
    PROFILE.write_text(yaml.dump(prof, Dumper=jobhunt._Dumper, sort_keys=False, allow_unicode=True, width=100000), encoding="utf-8")

def scheduled_search():
    before = max_job_n()
    jobhunt.fetch_jobs(stopped)
    save_app(dict(last_check=time.strftime("%Y-%m-%d %H:%M"), last_added=max_job_n() - before))

def scheduler():
    """While the app is running, search for new jobs every `check_hours` hours if that is switched on."""
    while True:
        time.sleep(60)
        try:
            cfg = load_app()
            if not cfg["auto_check"] or TASK["running"]: continue
            last = time.mktime(time.strptime(cfg["last_check"], "%Y-%m-%d %H:%M")) if cfg["last_check"] else 0
            if time.time() - last >= max(1, float(cfg["check_hours"])) * 3600:
                start_task("search", scheduled_search)
        except Exception as e: log(f"! scheduled check: {type(e).__name__}: {e}")

def static_file(path):
    """A file from the built React app, or None. Never serves anything outside web/dist."""
    f = (DIST / path.lstrip("/")).resolve()
    if DIST.resolve() not in f.parents or not f.is_file(): return None
    return f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream"

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, obj, code=200, ctype="application/json"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(url.query)
        try:
            if url.path == "/":
                page = DIST / "index.html"   # the React command center once built; the classic page until then
                self.send((page if page.exists() else HERE / "ui.html").read_bytes(), ctype="text/html")
            elif url.path == "/classic":
                self.send((HERE / "ui.html").read_bytes(), ctype="text/html")
            elif url.path == "/api/app":
                self.send(load_app() | dict(max_n=max_job_n()))
            elif url.path == "/api/profile":
                self.send(load_profile())
            elif url.path == "/api/jobs":
                self.send(dict(jobs=job_list(), has_key=bool(os.environ.get("ANTHROPIC_API_KEY"))))
            elif url.path == "/api/task":
                self.send({k: TASK[k] for k in ("kind", "running", "done", "total", "rev", "notice")} | {"log": TASK["log"][-40:]})
            elif url.path == "/api/answers":
                n = int(q["n"][0])
                self.send(dict(n=n, answers=[dict(r) for r in tracker.answers(n)]))
            elif url.path == "/api/job":
                n = int(q["n"][0]); err = ""
                try: desc = jobhunt.ensure_description(n)
                except Exception as e: desc, err = "", str(e)
                self.send(dict(n=n, descr=desc, error=err))
            elif url.path == "/api/tailored":
                import tailor
                self.send(dict(n=int(q["n"][0]), tailored=tailor.summary(int(q["n"][0]))))
            elif url.path == "/api/settings":
                cfg = jobhunt.load_config()
                self.send({k: cfg.get(k) for k in SETTINGS_KEYS})
            elif not url.path.startswith("/api/") and (hit := static_file(url.path)):
                self.send(hit[0], ctype=hit[1])
            else: self.send(dict(error="not found"), 404)
        except SystemExit as e: self.send(dict(error=str(e)), 404)
        except Exception as e: self.send(dict(error=f"{type(e).__name__}: {e}"), 500)

    def do_POST(self):
        # Only this page may post here: other sites can't send JSON with our origin.
        if self.headers.get("Origin", ORIGIN) != ORIGIN or "application/json" not in self.headers.get("Content-Type", ""):
            return self.send(dict(error="forbidden"), 403)
        try:
            b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            p = self.path
            if p == "/api/fetch":
                ok = start_task("search", scheduled_search)
            elif p == "/api/app":
                save_app({k: b[k] for k in APP_EDITABLE if k in b}); ok = True
            elif p == "/api/seen":
                save_app(dict(last_seen_n=max_job_n())); ok = True
            elif p == "/api/profile":
                save_profile(b); ok = True
            elif p == "/api/add":
                company, title, link = (str(b.get(k) or "").strip() for k in ("company", "title", "url"))
                if not (company and title and link.startswith("http")):
                    return self.send(dict(error="A company, a title and a link starting with http are all needed."), 400)
                if not tracker.add(dict(id=f"manual:{link}", company=company, title=title, url=link, source="manual",
                                        location=str(b.get("location") or "").strip(), salary=str(b.get("salary") or "").strip())):
                    return self.send(dict(error="That link is already in the list."), 409)
                ok = True
            elif p == "/api/score":
                ns = [int(n) for n in b["ns"]]
                if not os.environ.get("ANTHROPIC_API_KEY"): return self.send(dict(error="ANTHROPIC_API_KEY is not set."), 400)
                ok = start_task("score", lambda: jobhunt.score_jobs(ns, progress, stopped))
            elif p == "/api/stop": TASK["stop"] = True; ok = True
            elif p == "/api/status":
                for n in b["ns"]: tracker.set_status(int(n), b["status"])
                ok = True
            elif p == "/api/note": tracker.add_note(int(b["n"]), str(b["text"]).strip()); ok = True
            elif p == "/api/apply": start_apply(int(b["n"])); ok = True
            elif p == "/api/tailor":
                import tailor
                n, base = int(b["n"]), b.get("base") or None
                if not os.environ.get("ANTHROPIC_API_KEY"): return self.send(dict(error="ANTHROPIC_API_KEY is not set."), 400)
                ok = start_task("tailor", lambda: tailor.tailor(n, base, log=log))
            elif p == "/api/open-resume":
                import tailor
                path = tailor.tailored_path(int(b["n"]))
                if not path: return self.send(dict(error="No tailored resume for this job yet."), 404)
                os.startfile(path); ok = True   # opens it in Word (or whatever opens .docx files here)
            elif p == "/api/notice": TASK["notice"] = ""; ok = True
            elif p == "/api/settings":
                cfg = jobhunt.load_config()
                cfg.update({k: b[k] for k in SETTINGS_KEYS if k in b})
                jobhunt.save_config(cfg); ok = True
            elif p == "/api/quit":
                threading.Thread(target=self.server.shutdown, daemon=True).start(); ok = True
            else: return self.send(dict(error="not found"), 404)
            self.send(dict(ok=ok) if ok else dict(error="Something is already running. Wait for it to finish or stop it."), 200 if ok else 409)
        except SystemExit as e: self.send(dict(error=str(e)), 400)
        except Exception as e: self.send(dict(error=f"{type(e).__name__}: {e}"), 500)

def load_saved_key():
    """If this window was opened before the key was saved, pick the saved key up from Windows directly."""
    if os.environ.get("ANTHROPIC_API_KEY") or sys.platform != "win32": return
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            os.environ["ANTHROPIC_API_KEY"] = winreg.QueryValueEx(k, "ANTHROPIC_API_KEY")[0]
    except OSError: pass

def startup_backup():
    """Back up personal data (see backup.py) when the app starts. A failed backup never stops the app."""
    try:
        import backup
        dest, n = backup.run()
        print(f"Backed up to {dest} ({n} files updated)")
    except BaseException as e:
        print(f"Backup skipped: {e}", file=sys.stderr)

def main():
    load_saved_key()
    open_browser = "--no-browser" not in sys.argv
    with socket.socket() as s:
        running = s.connect_ex((HOST, PORT)) == 0
    if running:   # already started: just bring up the page
        if open_browser: webbrowser.open(ORIGIN)
        return
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    threading.Thread(target=scheduler, daemon=True).start()
    threading.Thread(target=restart_on_change, args=(server,), daemon=True).start()
    threading.Thread(target=startup_backup, daemon=True).start()
    print(f"Job Hunt is running at {ORIGIN}\nLeave this window open (it can stay minimised). Close it, or use Quit in the app, to stop.")
    if open_browser: threading.Timer(0.5, lambda: webbrowser.open(ORIGIN)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass

if __name__ == "__main__":
    main()

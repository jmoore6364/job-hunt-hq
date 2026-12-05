#!/usr/bin/env python3
"""Back up your personal Job Hunt data to a synced folder (OneDrive by default).

  python backup.py            back up now

Copies profile.yaml, config.yaml, app_settings.json, every .docx, the tailored/ folder,
report.md and review.html, plus a safe copy of jobs.db (made with SQLite's backup API, so it is
consistent even while the app is running). Keeps one dated copy of jobs.db per day, the newest 30.

Never copies the .browser folders: they hold your site sign-ins and don't belong in the cloud.

Settings (optional) in app_settings.json:
  "backup_dir":   where to back up: one path or a list; "onedrive" means <OneDrive>/JobHunt-Backup
                  (the default), e.g. ["onedrive", "F:/JobHunt-Backup"]
  "backup_extra": a list of other files to include, e.g. notes kept elsewhere
"""
import datetime, json, os, pathlib, shutil, sqlite3, sys, tempfile

HERE = pathlib.Path(__file__).parent
KEEP_DAYS = 30
FILES = ["profile.yaml", "config.yaml", "app_settings.json", "report.md", "review.html"]


def settings():
    try:
        return json.loads((HERE / "app_settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def onedrive():
    base = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer")
    return pathlib.Path(base) / "JobHunt-Backup" if base else None


def targets(cfg):
    """Backup folders: backup_dir may be one path or a list; "onedrive" means the default OneDrive folder."""
    want = cfg.get("backup_dir") or ["onedrive"]
    if isinstance(want, str):
        want = [want]
    out = []
    for w in want:
        p = onedrive() if str(w).lower() == "onedrive" else pathlib.Path(w).expanduser()
        if p:
            out.append(p)
    if not out:
        raise SystemExit("No backup folder: set backup_dir in app_settings.json (OneDrive not found).")
    return out


def copy_if_changed(src, dst):
    """Copy src to dst unless dst already has the same size and modification time."""
    if dst.exists():
        a, b = src.stat(), dst.stat()
        if a.st_size == b.st_size and int(a.st_mtime) == int(b.st_mtime):
            return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return True


def backup_db(dest):
    src = HERE / "jobs.db"
    if not src.exists():
        return
    snaps = dest / "jobs-db-history"
    snaps.mkdir(parents=True, exist_ok=True)
    # Snapshot to a local temp file first (OneDrive may hold files in the synced folder open),
    # and close both connections explicitly: `with sqlite3.connect()` does not close them.
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        a, b = sqlite3.connect(src), sqlite3.connect(tmp)
        try:
            a.backup(b)
        finally:
            b.close(); a.close()
        shutil.copyfile(tmp, dest / "jobs.db")
        shutil.copyfile(tmp, snaps / f"jobs-{datetime.date.today():%Y-%m-%d}.db")
    finally:
        os.unlink(tmp)
    (dest / "jobs.db.tmp").unlink(missing_ok=True)   # left by an older version of this script
    for old in sorted(snaps.glob("jobs-*.db"))[:-KEEP_DAYS]:
        old.unlink()


def run():
    """Back up to every configured folder. Returns (folders, files updated). One failing folder
    (e.g. an unplugged drive) doesn't stop the others; it fails only if all of them fail."""
    cfg = settings()
    done, total, errors = [], 0, []
    for dest in targets(cfg):
        try:
            total += run_one(cfg, dest)
            done.append(dest)
        except OSError as e:
            errors.append(f"{dest}: {e}")
            print(f"backup: {dest} failed: {e}", file=sys.stderr)
    if not done:
        raise SystemExit("backup failed: " + "; ".join(errors))
    return ", ".join(map(str, done)), total


def run_one(cfg, dest):
    dest.mkdir(parents=True, exist_ok=True)
    changed = 0
    for name in FILES:
        if (HERE / name).exists():
            changed += copy_if_changed(HERE / name, dest / name)
    for f in HERE.glob("*.docx"):
        changed += copy_if_changed(f, dest / "resumes" / f.name)
    if (HERE / "tailored").is_dir():
        for f in (HERE / "tailored").rglob("*"):
            if f.is_file():
                changed += copy_if_changed(f, dest / "tailored" / f.relative_to(HERE / "tailored"))
    for extra in cfg.get("backup_extra") or []:
        p = pathlib.Path(extra).expanduser()
        if p.is_file():
            changed += copy_if_changed(p, dest / "extra" / p.name)
        else:
            print(f"backup: skipped missing extra file {p}", file=sys.stderr)
    backup_db(dest)
    (dest / "last-backup.txt").write_text(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n", encoding="utf-8")
    return changed


if __name__ == "__main__":
    d, n = run()
    print(f"Backed up to {d} ({n} files updated, plus jobs.db)")

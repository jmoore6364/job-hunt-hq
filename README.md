# Job Hunt HQ

A local job-search assistant. It finds postings, scores them against your background with Claude,
tracks every application in SQLite, tailors your resume to a posting, and pre-fills application
forms in a real browser. You always review and click Submit yourself.

Everything runs on your own machine. Your profile, resumes, job database and browser sign-ins stay
in local files that are git-ignored.

## What it does

- **Find jobs**: searches LinkedIn and Indeed through [JobSpy](https://github.com/Bunsly/JobSpy), plus
  company boards on Greenhouse, Lever and Ashby. Title and location filters drop the obvious misses.
  No AI and no cost.
- **Score jobs**: sends the postings you pick to Claude with your profile and gets back a fit score,
  the reasons, the gaps, and a short pitch grounded only in what your profile says.
- **Track applications**: every job gets a number and a status (new, interested, applied, interview,
  offer, rejected, skipped) with notes and dates, in `jobs.db`.
- **Tailor resumes**: reorders and rewrites a base `.docx` resume for one posting, using only facts
  from your profile, and writes a list of what changed and what the posting asks for that you can't
  claim.
- **Fill forms**: opens the application in Playwright and fills contact details, the resume upload
  and common questions (work authorization, sponsorship, start date, salary and so on) from your
  standing answers. It never types passwords, never ticks consent boxes, and never submits.
- **Web app**: a dashboard, job list, answer editor and settings page (React + Vite), served by a
  small Python server at http://127.0.0.1:8765.

## Setup

Requires Python 3.11+, Node 18+ (only to build the web app) and an
[Anthropic API key](https://console.anthropic.com/) for scoring and tailoring.

```bash
pip install -r requirements.txt
playwright install chromium

cp config.example.yaml config.yaml     # search terms, location, filters, your background
cp profile.example.yaml profile.yaml   # contact details and standing answers for forms
# put your base resume(s) in this folder as resume*.docx

cd web && npm install && npm run build && cd ..

export ANTHROPIC_API_KEY=sk-ant-...    # Windows: set it as a user environment variable
python app.py                          # or double-click "Job Hunt.bat" on Windows
```

## Command line

```bash
python jobhunt.py fetch              # search the boards (no AI)
python jobhunt.py score 3 7 12-15    # AI-score the jobs you picked; writes report.md
python jobhunt.py skip 4 5 8-11      # hide jobs
python tailor.py 12                  # tailor a resume for job 12
python apply.py 12                   # open job 12 and pre-fill the form
```

## Files

| File | Purpose |
|---|---|
| `app.py` | Local web server and JSON API |
| `jobhunt.py` | Job search and AI scoring |
| `tracker.py` | SQLite job tracker |
| `tailor.py` | Resume tailoring with Claude |
| `apply.py` | Browser form filling with Playwright |
| `web/` | React front end |
| `ui.html` | Fallback page when the React app isn't built |

## Privacy

`.gitignore` keeps out `profile.yaml`, `config.yaml`, `jobs.db`, every `.docx`/`.pdf`, tailored
resumes, reports, logs and the browser profile folders (which hold your site sign-ins). Check
`git status` before you commit.

## Backups

Because your data is git-ignored, `backup.py` keeps a copy somewhere safe. It runs when the app
starts, and you can run `python backup.py` yourself or schedule it (Task Scheduler, cron). It copies
`profile.yaml`, `config.yaml`, `app_settings.json`, every `.docx`, `tailored/`, `report.md`,
`review.html` and a consistent snapshot of `jobs.db` (plus one dated copy per day, the newest 30).
It never copies the browser profile folders.

The default destination is `<OneDrive>/JobHunt-Backup`. To change it, back up to several places,
or include other files, edit `app_settings.json` (`"onedrive"` means the default folder; a drive
that is unplugged is skipped without stopping the others):

```json
"backup_dir": ["onedrive", "D:/Backups/JobHunt"],
"backup_extra": ["C:/path/to/notes.md"]
```

If no OneDrive folder is found and `backup_dir` is empty, the backup is skipped.

## Respect the sites you use

Job boards limit automated access. Keep searches small and spaced out (`pause_seconds` in the
config), and follow each site's terms.

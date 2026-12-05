import React, { useCallback, useEffect, useRef, useState } from 'react';
import { get, post } from './api.js';
import Dashboard from './pages/Dashboard.jsx';
import Jobs from './pages/Jobs.jsx';
import Answers from './pages/Answers.jsx';
import Settings from './pages/Settings.jsx';

const PAGES = [
  ['dashboard', 'Dashboard'],
  ['jobs', 'Jobs'],
  ['answers', 'Answer Bank'],
  ['settings', 'Settings'],
];

const pageFromHash = () => {
  const p = window.location.hash.replace('#', '');
  return PAGES.some(([id]) => id === p) ? p : 'dashboard';
};

// "21:00".."07:00" style quiet hours; an empty start or end means no quiet hours.
function inQuietHours(app) {
  if (!app.quiet_start || !app.quiet_end) return false;
  const now = new Date().toTimeString().slice(0, 5);
  const { quiet_start: s, quiet_end: e } = app;
  return s <= e ? now >= s && now < e : now >= s || now < e;
}

export default function App() {
  const [page, setPage] = useState(pageFromHash);
  const [jobs, setJobs] = useState(null);
  const [hasKey, setHasKey] = useState(false);
  const [app, setApp] = useState(null);
  const [task, setTask] = useState({ running: false, log: [] });
  const [message, setMessage] = useState(null); // { text, bad }
  const knownMax = useRef(null);

  const say = useCallback((text, bad = false) => setMessage({ text, bad }), []);

  const refresh = useCallback(async () => {
    try {
      const [j, a] = await Promise.all([get('/api/jobs'), get('/api/app')]);
      setJobs(j.jobs); setHasKey(j.has_key); setApp(a);
      // Desktop alert when jobs appear that this page has not seen yet.
      if (knownMax.current !== null && a.max_n > knownMax.current) {
        const fresh = j.jobs.filter((x) => x.n > knownMax.current && x.status === 'new'
          && (!a.notify_min_score || (x.score ?? -1) >= a.notify_min_score));
        if (fresh.length && a.notify_desktop && !inQuietHours(a) && window.Notification?.permission === 'granted') {
          new Notification(`${fresh.length} new job${fresh.length === 1 ? '' : 's'} found`, {
            body: fresh.slice(0, 3).map((x) => `${x.title} at ${x.company}`).join('\n'),
          });
        }
      }
      knownMax.current = a.max_n;
    } catch (e) { say(`Couldn't reach the app: ${e.message}`, true); }
  }, [say]);

  useEffect(() => { refresh(); const t = setInterval(refresh, 60000); return () => clearInterval(t); }, [refresh]);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  // Poll the background task (a search or a scoring run); refresh the list when it finishes.
  // `rev` goes up every time the task logs or finishes, so a run that ends between two polls is still noticed.
  const lastRev = useRef(null);
  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const t = await get('/api/task');
        if (stop) return;
        setTask((prev) => (prev.pending && !t.running && t.rev === lastRev.current ? prev : t));
        if (t.notice) { say(t.notice); post('/api/notice').catch(() => {}); }
        if (lastRev.current !== null && t.rev !== lastRev.current && !t.running) {
          // Finished: say how it went. Lines starting with "!" are the problems.
          const problems = t.log.filter((l) => l.startsWith('!')).map((l) => l.slice(1).trim());
          const last = t.log.filter((l) => !l.startsWith('!')).pop();
          const what = { score: 'Scoring', tailor: 'Resume tailoring', search: 'Search' }[t.kind] || 'Search';
          if (problems.length) say(`${what} finished with problems: ${problems.slice(-3).join(' ')}`, true);
          else say(`${what} finished.${last ? ` ${last}` : ''}`);
          refresh();
        }
        lastRev.current = t.rev;
      } catch { /* the app is closed; the next refresh reports it */ }
    };
    tick();
    const t = setInterval(tick, task.running ? 2000 : 8000);
    return () => { stop = true; clearInterval(t); };
  }, [task.running, refresh, say]);

  const go = (id) => { window.location.hash = id; setPage(id); };

  const act = async (path, data, okText) => {
    try { await post(path, data); if (okText) say(okText); await refresh(); return true; }
    catch (e) { say(e.message, true); return false; }
  };

  // Start a background run and show the progress strip straight away, before the next poll.
  const startTask = async (kind, path, data) => {
    try {
      await post(path, data);
      setMessage(null);
      setTask((t) => ({ ...t, running: true, pending: true, kind, done: 0, total: data?.ns?.length || 0, log: ['Starting...'] }));
      return true;
    } catch (e) { say(e.message, true); return false; }
  };
  const runSearch = () => startTask('search', '/api/fetch');
  const scoreJobs = (ns) => startTask('score', '/api/score', { ns });
  const tailorResume = (n, base) => startTask('tailor', '/api/tailor', { n, base });

  const shared = { jobs: jobs || [], app: app || {}, hasKey, task, go, act, say, refresh, runSearch, scoreJobs, tailorResume };

  return (
    <>
      <header className="top">
        <div className="top-in">
          <div className="brand">
            <svg aria-hidden="true" width="44" height="44" viewBox="0 0 44 44">
              <circle cx="22" cy="22" r="21" fill="#E2A72E" /><circle cx="22" cy="22" r="14" fill="#D9601A" /><circle cx="22" cy="22" r="7" fill="#8A3A0C" />
            </svg>
            Job Hunt HQ
          </div>
          <nav className="nav" aria-label="Main">
            {PAGES.map(([id, label]) => (
              <button key={id} type="button" aria-current={page === id ? 'page' : undefined} onClick={() => go(id)}>{label}</button>
            ))}
          </nav>
          <button type="button" className="btn ghost-light" disabled={task.running} onClick={runSearch}>
            {task.running ? 'Working...' : 'Run search now'}
          </button>
        </div>
        <div className="stripes" aria-hidden="true">
          <div style={{ background: '#8A3A0C' }} /><div style={{ background: '#D9601A' }} /><div style={{ background: '#E2A72E' }} />
        </div>
      </header>

      {task.running && (
        <div className="task" role="status">
          <div className="task-in">
            <b>{task.kind === 'score' ? `Scoring ${task.done} of ${task.total}` : task.kind === 'tailor' ? 'Tailoring your resume' : 'Searching for jobs'}</b>
            <span className="log">{task.log[task.log.length - 1] || ''}</span>
            <button type="button" className="btn sm ghost-light" onClick={() => post('/api/stop').catch(() => {})}>Stop</button>
          </div>
        </div>
      )}

      {message && (
        <div className="notice" role="status">
          <div className={message.bad ? 'bad' : ''}>
            <span>{message.text}</span>
            <button type="button" className="btn sm" onClick={() => setMessage(null)}>Dismiss</button>
          </div>
        </div>
      )}

      {jobs === null || app === null ? (
        <main className="page"><div className="empty-msg">Loading your jobs...</div></main>
      ) : (
        <>
          {page === 'dashboard' && <Dashboard {...shared} />}
          {page === 'jobs' && <Jobs {...shared} />}
          {page === 'answers' && <Answers {...shared} />}
          {page === 'settings' && <Settings {...shared} />}
        </>
      )}
    </>
  );
}

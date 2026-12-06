import React, { useEffect, useMemo, useState } from 'react';
import { get, post, isRemote, STATUSES, title } from '../api.js';

const FILTERS = ['all', 'new', 'interested', 'applied', 'interview', 'skipped'];
const PAGE = 60;

function AddJob({ act, onDone }) {
  const [f, setF] = useState({ company: '', title: '', url: '', location: '', salary: '' });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    if (await act('/api/add', f, `Added ${f.title} at ${f.company}.`)) onDone();
  };
  return (
    <form className="card" onSubmit={save}>
      <h2>Add a job by link</h2>
      <div className="fields">
        <label className="field">Company<input required value={f.company} onChange={set('company')} /></label>
        <label className="field">Title<input required value={f.title} onChange={set('title')} /></label>
        <label className="field">Link<input required type="url" placeholder="https://" value={f.url} onChange={set('url')} /></label>
        <label className="field">Location<input value={f.location} onChange={set('location')} /></label>
        <label className="field">Pay<input value={f.salary} onChange={set('salary')} /></label>
      </div>
      <div className="row">
        <button type="submit" className="btn primary">Add to the list</button>
        <button type="button" className="btn" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

const BASES = [['', 'Best match for this job'], ['executive', 'Executive'], ['ai', 'AI platform'], ['engineer', 'Engineer']];

function TailoredResume({ job, hasKey, task, say, tailorResume }) {
  const [info, setInfo] = useState(undefined); // undefined = loading, null = none yet
  const [base, setBase] = useState('');
  const [showAll, setShowAll] = useState(false);
  const load = () => get(`/api/tailored?n=${job.n}`).then((r) => setInfo(r.tailored)).catch(() => setInfo(null));
  useEffect(() => { setInfo(undefined); setShowAll(false); load(); }, [job.n]);
  // Reload when a tailoring run for this job finishes.
  useEffect(() => { if (!task.running && task.kind === 'tailor') load(); }, [task.running]);
  const busy = task.running && task.kind === 'tailor';
  const open = async () => {
    try { await post('/api/open-resume', { n: job.n }); say('Opening the tailored resume in Word.'); } catch (e) { say(e.message, true); }
  };
  const list = (items) => (showAll ? items : items.slice(0, 3));

  return (
    <div className="inset">
      <div className="eyebrow">Resume for this job</div>
      {info === undefined ? <div className="small">Checking...</div> : info ? (
        <>
          <div className="small"><b>{info.file}</b>, made from {info.base || 'your resume'}. "Fill the form" attaches this one.</div>
          {info.changes.length > 0 && <><div className="small"><b>What changed</b></div>
            <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{list(info.changes).map((c) => <li key={c}>{c}</li>)}</ul></>}
          {info.gaps.length > 0 && <><div className="small"><b>Still not on the resume</b></div>
            <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{list(info.gaps).map((g) => <li key={g}>{g}</li>)}</ul></>}
          {(info.changes.length > 3 || info.gaps.length > 3) && (
            <button type="button" className="btn sm ghost-light" style={{ alignSelf: 'flex-start' }} onClick={() => setShowAll(!showAll)}>{showAll ? 'Show less' : 'Show everything'}</button>
          )}
        </>
      ) : <div className="small">Not tailored yet. Tailoring rewrites the summary, skills and bullets around what this posting asks for, using only facts from your profile.</div>}
      <div className="row" style={{ alignItems: 'flex-end' }}>
        {info && <button type="button" className="btn sm gold" onClick={open}>Open in Word</button>}
        <label className="field" style={{ flex: '1 1 150px' }}>Start from
          <select value={base} onChange={(e) => setBase(e.target.value)}>{BASES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </label>
        <button type="button" className="btn sm gold" style={{ minHeight: 44 }} disabled={!hasKey || task.running} onClick={() => tailorResume(job.n, base)}>
          {busy ? 'Tailoring...' : info ? 'Tailor again' : 'Tailor my resume'}
        </button>
      </div>
      {info && <div className="small">Read it before you send it. Tailoring takes a minute or two, and running it again replaces this version.</div>}
    </div>
  );
}

function Detail({ job, hasKey, task, act, say, scoreJobs, tailorResume }) {
  const [descr, setDescr] = useState(null); // null = not loaded
  const [note, setNote] = useState('');
  const [answers, setAnswers] = useState([]);
  useEffect(() => {
    setDescr(null); setNote(''); setAnswers([]);
    get(`/api/answers?n=${job.n}`).then((r) => setAnswers(r.answers || [])).catch(() => {});
  }, [job.n]);

  const loadDescr = async () => {
    try { const r = await get(`/api/job?n=${job.n}`); setDescr(r.descr || r.error || 'No description is available for this job.'); }
    catch (e) { say(e.message, true); }
  };
  const setStatus = (status) => act('/api/status', { ns: [job.n], status });
  const score = () => scoreJobs([job.n]);
  const addNote = async (e) => {
    e.preventDefault();
    if (note.trim() && await act('/api/note', { n: job.n, text: note })) setNote('');
  };
  const apply = async () => {
    try { await post('/api/apply', { n: job.n }); say('Opening the application form in a browser window. It fills what it can, then you review and submit.'); }
    catch (e) { say(e.message, true); }
  };

  return (
    <aside className="card dark side" aria-label="Selected job">
      <div>
        <div className="mono small" style={{ color: '#E2A72E' }}>#{job.n} · {job.source || 'manual'}{job.posted ? ` · posted ${job.posted}` : ''}</div>
        <h2 style={{ fontSize: 26, margin: '6px 0 2px' }}>{job.title}</h2>
        <div style={{ fontWeight: 500 }}>{[job.company, job.location, job.salary].filter(Boolean).join(' · ')}</div>
      </div>

      <div className="inset">
        <div className="eyebrow">Fit</div>
        {job.score == null ? (
          <div className="small">Not scored yet. Scoring reads the posting against your profile.</div>
        ) : (
          <>
            <div><span style={{ font: "400 34px 'Righteous', sans-serif" }}>{job.score}</span> <span className="small">out of 100</span></div>
            {job.why && <div className="small">{job.why}</div>}
            {job.flags && <div className="small"><b>Flags:</b> {job.flags}</div>}
          </>
        )}
        <button type="button" className="btn sm gold" style={{ alignSelf: 'flex-start' }} disabled={!hasKey || task.running} onClick={score}>
          {job.score == null ? 'Score this job' : 'Score again'}
        </button>
        {!hasKey && <div className="small">Scoring needs an Anthropic API key, which is not set on this computer.</div>}
      </div>

      <TailoredResume job={job} hasKey={hasKey} task={task} say={say} tailorResume={tailorResume} />

      {job.pitch && <div className="inset"><div className="eyebrow">Drafted opener</div><div className="small">{job.pitch}</div></div>}

      <div className="row">
        <button type="button" className="btn gold" style={{ flex: '1 1 150px' }} onClick={apply}>Fill the form</button>
        <a className="btn ghost-light" style={{ flex: '1 1 110px' }} href={job.url} target="_blank" rel="noreferrer">Open posting</a>
      </div>
      <div className="small sub">The form is filled for you. You always click Submit yourself.</div>

      <label className="field">Status
        <select value={job.status} onChange={(e) => setStatus(e.target.value)}>
          {STATUSES.map((s) => <option key={s} value={s}>{title(s)}</option>)}
        </select>
      </label>

      {descr === null
        ? <button type="button" className="btn sm ghost-light" style={{ alignSelf: 'flex-start' }} onClick={loadDescr}>Show the description</button>
        : <div className="descr">{descr}</div>}

      {answers.length > 0 && (
        <details className="inset">
          <summary className="eyebrow" style={{ cursor: 'pointer' }}>Application answers ({answers.length})</summary>
          {answers.map((a, i) => (
            <div key={i} className="qa">
              <div className="qa-q">{a.question}</div>
              <div className="notes">{a.answer}</div>
            </div>
          ))}
        </details>
      )}

      {job.notes && <div className="inset"><div className="eyebrow">Notes</div><div className="notes">{job.notes.trim()}</div></div>}
      <form className="row" onSubmit={addNote}>
        <label className="field" style={{ flex: '1 1 200px' }}>Add a note<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <button type="submit" className="btn sm gold" style={{ alignSelf: 'flex-end', minHeight: 44 }}>Save note</button>
      </form>
    </aside>
  );
}

export default function Jobs({ jobs, app, hasKey, task, act, say, scoreJobs, tailorResume }) {
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('new');
  const [remote, setRemote] = useState(true);
  const [sort, setSort] = useState('newest');
  const [limit, setLimit] = useState(PAGE);
  const [picked, setPicked] = useState(null);
  const [adding, setAdding] = useState(false);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = jobs.filter((j) => (status === 'all' || j.status === status)
      && (!remote || isRemote(j))
      && (!needle || `${j.company} ${j.title}`.toLowerCase().includes(needle)));
    if (sort === 'score') list.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || b.n - a.n);
    else list.sort((a, b) => b.n - a.n);
    return list;
  }, [jobs, q, status, remote, sort]);

  useEffect(() => setLimit(PAGE), [q, status, remote, sort]);

  const job = jobs.find((j) => j.n === picked) || shown[0];
  const unscored = shown.filter((j) => j.score == null).slice(0, 20).map((j) => j.n);

  const scoreShown = () => scoreJobs(unscored);

  return (
    <main className="page" style={{ gap: 20 }}>
      <div className="page-head">
        <div>
          <h1>Jobs</h1>
          <div className="sub">{jobs.length} tracked. Showing {shown.length}.</div>
        </div>
        <div className="row">
          <button type="button" className="btn" onClick={() => setAdding(!adding)}>Add a job by link</button>
          <button type="button" className="btn primary" disabled={!hasKey || task.running || !unscored.length} onClick={scoreShown}>
            Score {unscored.length || ''} unscored
          </button>
        </div>
      </div>

      {adding && <AddJob act={act} onDone={() => setAdding(false)} />}

      <section className="card" aria-label="Filters" style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', padding: '16px 20px', gap: 12 }}>
        <label className="field" style={{ flex: '1 1 240px' }}>Search
          <input type="search" placeholder="Company or title" value={q} onChange={(e) => setQ(e.target.value)} style={{ borderRadius: 999 }} />
        </label>
        <div className="row" role="group" aria-label="Status">
          {FILTERS.map((f) => (
            <button key={f} type="button" className="pill" aria-pressed={status === f} onClick={() => setStatus(f)}>{title(f)}</button>
          ))}
        </div>
        <label className="check"><input type="checkbox" checked={remote} onChange={(e) => setRemote(e.target.checked)} />Remote only</label>
        <label className="field">Sort
          <select value={sort} onChange={(e) => setSort(e.target.value)}><option value="newest">Newest first</option><option value="score">Best fit first</option></select>
        </label>
      </section>

      <div className="split">
        <section className="card flush main">
          <div className="table-wrap">
            <table className="jobs">
              <thead><tr><th scope="col">#</th><th scope="col">Role</th><th scope="col">Pay</th><th scope="col">Fit</th><th scope="col">Status</th></tr></thead>
              <tbody>
                {shown.slice(0, limit).map((j) => (
                  <tr key={j.n} aria-selected={job && job.n === j.n} onClick={() => setPicked(j.n)}>
                    <td className="mono small sub">{j.n}{j.n > (app.last_seen_n || 0) && j.status === 'new' ? ' •' : ''}</td>
                    <td>
                      <button type="button" className="rowbtn" onClick={() => setPicked(j.n)}>
                        <b>{j.company}</b><span className="small sub">{j.title}</span>
                        <span className="small sub" style={{ display: 'block' }}>{j.location}</span>
                      </button>
                    </td>
                    <td className="mono small">{j.salary || 'Not listed'}</td>
                    <td className="small">{j.score == null ? <span className="sub">Not scored</span> : <b>{j.score}</b>}</td>
                    <td><span className={`badge ${j.status}`}>{j.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {shown.length === 0 && <div className="empty-msg">No jobs match these filters.</div>}
          {shown.length > limit && (
            <div className="empty-msg"><button type="button" className="btn" onClick={() => setLimit(limit + PAGE)}>Show {Math.min(PAGE, shown.length - limit)} more</button></div>
          )}
        </section>

        {job && <Detail job={job} hasKey={hasKey} task={task} act={act} say={say} scoreJobs={scoreJobs} tailorResume={tailorResume} />}
      </div>
    </main>
  );
}

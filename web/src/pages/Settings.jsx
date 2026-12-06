import React, { useEffect, useState } from 'react';
import { get, post } from '../api.js';

const SITES = [['linkedin', 'LinkedIn'], ['indeed', 'Indeed'], ['google', 'Google'], ['zip_recruiter', 'ZipRecruiter'], ['glassdoor', 'Glassdoor'], ['dice', 'Dice']];
const BOARDS = [['greenhouse', 'Greenhouse'], ['lever', 'Lever'], ['ashby', 'Ashby']];

function Chips({ items, onChange, addLabel, plain }) {
  const [text, setText] = useState('');
  const add = (e) => {
    e.preventDefault();
    const v = text.trim();
    if (v && !items.includes(v)) onChange([...items, v]);
    setText('');
  };
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="chips">
        {items.map((t) => (
          <span className={`chip${plain ? ' plain' : ''}`} key={t}>{t}
            <button type="button" aria-label={`Remove ${t}`} onClick={() => onChange(items.filter((x) => x !== t))}>×</button>
          </span>
        ))}
      </div>
      <form className="row" onSubmit={add} style={{ alignItems: 'flex-end' }}>
        <label className="field" style={{ flex: '1 1 180px' }}>{addLabel}<input value={text} onChange={(e) => setText(e.target.value)} /></label>
        <button type="submit" className="btn sm" style={{ minHeight: 44 }}>Add</button>
      </form>
    </div>
  );
}

export default function Settings({ app, say, refresh }) {
  const [cfg, setCfg] = useState(null);
  const [mine, setMine] = useState(app);
  const [perm, setPerm] = useState(window.Notification ? Notification.permission : 'unsupported');

  useEffect(() => { get('/api/settings').then(setCfg).catch((e) => say(e.message, true)); }, []);
  if (!cfg) return <main className="page"><div className="empty-msg">Loading settings...</div></main>;

  const search = cfg.search || {};
  const companies = cfg.companies || {};
  const filters = cfg.filters || {};
  const setSearch = (k, v) => setCfg({ ...cfg, search: { ...search, [k]: v } });
  const setFilter = (k, v) => setCfg({ ...cfg, filters: { ...filters, [k]: v } });
  const setApp = (k, v) => setMine({ ...mine, [k]: v });
  const sites = search.sites || [];
  const num = (v, fallback) => (v === '' || Number.isNaN(Number(v)) ? fallback : Number(v));

  const save = async () => {
    try {
      await post('/api/settings', { search: cfg.search, companies: cfg.companies, filters: cfg.filters });
      await post('/api/app', mine);
      say('Settings saved.'); refresh();
    } catch (e) { say(e.message, true); }
  };

  const askPermission = async () => setPerm(await Notification.requestPermission());

  return (
    <main className="page">
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <div className="sub">What to search for and when to tell you about new jobs.</div>
        </div>
        <button type="button" className="btn solid" onClick={save}>Save settings</button>
      </div>

      <div className="grid">
        <section className="card">
          <h2>Search</h2>
          <fieldset style={{ margin: 0, padding: 0, border: 0 }}>
            <legend className="eyebrow" style={{ padding: '0 0 6px' }}>Job boards</legend>
            <div className="row" style={{ gap: '4px 20px' }}>
              {SITES.map(([id, name]) => (
                <label className="check" key={id} style={{ fontWeight: 500 }}>
                  <input type="checkbox" checked={sites.includes(id)}
                    onChange={(e) => setSearch('sites', e.target.checked ? [...sites, id] : sites.filter((s) => s !== id))} />{name}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="eyebrow">Search terms</div>
          <Chips items={search.terms || []} onChange={(v) => setSearch('terms', v)} addLabel="Add a term" />
          <label className="check between">Search remote jobs across the US
            <input type="checkbox" checked={!!search.remote} onChange={(e) => setSearch('remote', e.target.checked)} />
          </label>
          <div className="fields">
            <label className="field">Also search near<input value={search.local || ''} onChange={(e) => setSearch('local', e.target.value)} placeholder="Leave blank to skip" /></label>
            <label className="field">Within, miles<input type="number" min="0" value={search.distance_miles ?? 35} onChange={(e) => setSearch('distance_miles', num(e.target.value, 35))} /></label>
            <label className="field">Posted in the last, hours<input type="number" min="1" value={search.hours_old ?? 72} onChange={(e) => setSearch('hours_old', num(e.target.value, 72))} /></label>
            <label className="field">Results per search<input type="number" min="1" value={search.results_per_search ?? 25} onChange={(e) => setSearch('results_per_search', num(e.target.value, 25))} /></label>
          </div>
        </section>

        <section className="card dark">
          <h2>Notifications</h2>
          <div className="sub">Get told when new jobs pop up, so you can be an early applicant.</div>
          <label className="check between">Search for new jobs automatically
            <input type="checkbox" checked={!!mine.auto_check} onChange={(e) => setApp('auto_check', e.target.checked)} />
          </label>
          <label className="check between">Desktop alert for new jobs
            <input type="checkbox" checked={!!mine.notify_desktop} onChange={(e) => setApp('notify_desktop', e.target.checked)} />
          </label>
          {perm !== 'granted' && (
            <div className="inset">
              <div className="small">{perm === 'unsupported' ? 'This browser does not support desktop alerts.'
                : perm === 'denied' ? 'Alerts are blocked for this page in your browser settings.'
                  : 'Your browser has not been asked to allow alerts from this page yet.'}</div>
              {perm === 'default' && <button type="button" className="btn sm gold" style={{ alignSelf: 'flex-start' }} onClick={askPermission}>Allow alerts</button>}
            </div>
          )}
          <div className="fields">
            <label className="field">Check every, hours
              <input type="number" min="1" value={mine.check_hours ?? 4} onChange={(e) => setApp('check_hours', num(e.target.value, 4))} />
            </label>
            <label className="field">Only alert at fit score
              <select value={mine.notify_min_score ?? 0} onChange={(e) => setApp('notify_min_score', Number(e.target.value))}>
                <option value={0}>Any, scored or not</option><option value={60}>60 and up</option><option value={80}>80 and up</option>
              </select>
            </label>
            <label className="field">Quiet from<input type="time" value={mine.quiet_start || ''} onChange={(e) => setApp('quiet_start', e.target.value)} /></label>
            <label className="field">Quiet until<input type="time" value={mine.quiet_end || ''} onChange={(e) => setApp('quiet_end', e.target.value)} /></label>
            <label className="field">Nudge about silent applications after, days
              <input type="number" min="1" value={mine.remind_days ?? 7} onChange={(e) => setApp('remind_days', num(e.target.value, 7))} />
            </label>
          </div>
          <div className="small sub">
            Checks and alerts only happen while the app window is running and this page is open in a browser tab.
            {mine.last_check ? ` Last search: ${mine.last_check}, which added ${mine.last_added}.` : ''}
          </div>
        </section>

        <section className="card">
          <h2>Company boards to watch</h2>
          <div className="sub small">The part of the address after the board's domain, such as "datadog".</div>
          {BOARDS.map(([id, name]) => (
            <div className="stack" key={id} style={{ gap: 8, borderTop: '1px solid #DCC9A2', paddingTop: 12 }}>
              <div className="eyebrow">{name}</div>
              <Chips plain items={companies[id] || []} addLabel={`Watch a ${name} board`}
                onChange={(v) => setCfg({ ...cfg, companies: { ...companies, [id]: v } })} />
            </div>
          ))}
        </section>

        <section className="card">
          <h2>Title filters</h2>
          <div className="sub small">A job is kept when its title has at least one "include" word and none of the "exclude" words.</div>
          <div className="eyebrow">Include</div>
          <Chips plain items={filters.title_include || []} onChange={(v) => setFilter('title_include', v)} addLabel="Add an include word" />
          <div className="eyebrow">Exclude</div>
          <Chips plain items={filters.title_exclude || []} onChange={(v) => setFilter('title_exclude', v)} addLabel="Add an exclude word" />
        </section>
      </div>

      <div className="row" style={{ justifyContent: 'space-between' }}>
        <div className="small sub">Saving rewrites config.yaml without its comments. The original is kept as config.backup.yaml. The <a href="/classic">classic page</a> is still available.</div>
        <button type="button" className="btn solid" onClick={save}>Save settings</button>
      </div>
    </main>
  );
}

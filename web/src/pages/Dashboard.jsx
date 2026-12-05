import React, { useMemo } from 'react';
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { isRemote, shortDay, today } from '../api.js';

const INK = '#2E1B10';
const tick = { fill: '#6B4A33', fontSize: 12, fontFamily: 'DM Mono, monospace' };
const tip = { contentStyle: { background: '#FBF3E1', border: `2px solid ${INK}`, borderRadius: 12, color: INK }, cursor: { fill: '#EADBBB' } };

function daysAgo(iso) {
  return Math.round((new Date(`${today()}T12:00:00`) - new Date(`${iso}T12:00:00`)) / 86400000);
}

export default function Dashboard({ jobs, app, hasKey, go, act }) {
  const s = useMemo(() => {
    const count = (st) => jobs.filter((j) => j.status === st).length;
    const fresh = jobs.filter((j) => j.n > (app.last_seen_n || 0) && j.status === 'new');

    // Applications per day over the last 14 days, including the empty days.
    const perDay = [];
    for (let i = 13; i >= 0; i -= 1) {
      const d = new Date(); d.setDate(d.getDate() - i);
      const iso = new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
      perDay.push({ iso, day: String(d.getDate()), count: jobs.filter((j) => j.applied_on === iso).length });
    }

    const bySource = Object.entries(jobs.reduce((m, j) => {
      const k = j.source || 'other'; m[k] = (m[k] || 0) + 1; return m;
    }, {})).map(([source, n]) => ({ source, n })).sort((a, b) => b.n - a.n);

    const applied = jobs.filter((j) => j.applied_on).sort((a, b) => (b.applied_on + b.n).localeCompare(a.applied_on + a.n));
    const unscored = jobs.filter((j) => j.score == null && j.status === 'new').length;
    const waiting = jobs.filter((j) => j.status === 'applied' && j.applied_on && daysAgo(j.applied_on) >= (app.remind_days || 7));
    const interested = jobs.filter((j) => j.status === 'interested');

    const todo = [];
    if (interested.length) todo.push({ head: `${interested.length} job${interested.length === 1 ? ' is' : 's are'} marked interested`, body: `Not applied yet: ${interested.slice(0, 3).map((j) => j.company).join(', ')}.`, to: 'jobs' });
    if (waiting.length) todo.push({ head: `${waiting.length} application${waiting.length === 1 ? '' : 's'} with no reply in ${app.remind_days || 7}+ days`, body: `Worth a follow-up: ${waiting.slice(0, 3).map((j) => j.company).join(', ')}.`, to: 'jobs' });
    if (unscored) todo.push({ head: `${unscored} new jobs have no fit score`, body: hasKey ? 'Score them from the Jobs page so the best matches rise to the top.' : 'Scoring needs an Anthropic API key, which is not set on this computer.', to: 'jobs' });
    if (!app.auto_check) todo.push({ head: 'Automatic checks are off', body: 'Turn them on in Settings to search for new jobs on a schedule.', to: 'settings' });

    return {
      total: jobs.length, fresh, perDay, bySource, applied, todo,
      counts: { new: count('new'), interested: count('interested'), applied: count('applied'), interview: count('interview'), offer: count('offer'), skipped: count('skipped'), rejected: count('rejected') },
      appliedToday: jobs.filter((j) => j.applied_on === today()).length,
    };
  }, [jobs, app, hasKey]);

  const c = s.counts;
  const funnel = [['New', c.new, '#E2A72E', 100], ['Interested', c.interested, '#E9B95A', 84], ['Applied', c.applied, '#D9601A', 68], ['Interview', c.interview, '#D9601A', 52], ['Offer', c.offer, '#E2A72E', 36]];
  const freshRemote = s.fresh.filter(isRemote).length;

  return (
    <main className="page">
      {s.fresh.length ? (
        <section className="banner">
          <svg aria-hidden="true" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke={INK} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10 21a2 2 0 0 0 4 0" /></svg>
          <div className="grow">
            <h2>{s.fresh.length} new job{s.fresh.length === 1 ? '' : 's'} since you last looked</h2>
            <div>{freshRemote} listed as remote. Newest: {s.fresh.slice(0, 3).map((j) => `${j.title} at ${j.company}`).join('; ')}.</div>
          </div>
          <button type="button" className="btn solid" onClick={() => go('jobs')}>Review new jobs</button>
          <button type="button" className="btn" onClick={() => act('/api/seen')}>Mark as seen</button>
        </section>
      ) : (
        <section className="banner quiet">
          <div className="grow"><h2>Nothing new since you last looked</h2>
            <div className="sub">{app.last_check ? `Last search ${app.last_check}, which added ${app.last_added}.` : 'No search has run from this app yet.'}</div>
          </div>
        </section>
      )}

      <section className="kpis" aria-label="Totals">
        <div className="kpi"><div className="eyebrow">Tracked</div><div className="num">{s.total}</div><div className="small sub">jobs in the list</div></div>
        <div className="kpi hot"><div className="eyebrow">To review</div><div className="num">{c.new}</div><div className="small">still marked new</div></div>
        <div className="kpi"><div className="eyebrow">Applied</div><div className="num">{c.applied}</div><div className="small sub">{s.appliedToday} of them today</div></div>
        <div className="kpi"><div className="eyebrow">Interviews</div><div className="num">{c.interview}</div><div className="small sub">{c.offer} offer{c.offer === 1 ? '' : 's'}</div></div>
        <div className="kpi"><div className="eyebrow">Skipped</div><div className="num">{c.skipped}</div><div className="small sub">plus {c.rejected} rejected</div></div>
      </section>

      <div className="grid">
        <section className="card">
          <h2>Applications sent, last 14 days</h2>
          <div style={{ height: 240 }} role="img" aria-label={`Applications per day: ${s.perDay.filter((d) => d.count).map((d) => `${d.count} on ${shortDay(d.iso)}`).join(', ') || 'none'}`}>
            <ResponsiveContainer>
              <BarChart data={s.perDay} margin={{ top: 20, right: 4, left: 4, bottom: 0 }}>
                <XAxis dataKey="day" tick={tick} axisLine={{ stroke: INK, strokeWidth: 3 }} tickLine={false} interval={0} />
                <YAxis hide allowDecimals={false} />
                <Tooltip {...tip} formatter={(v) => [v, 'Applied']} labelFormatter={(_, p) => shortDay(p?.[0]?.payload?.iso)} />
                <Bar dataKey="count" radius={[8, 8, 0, 0]} minPointSize={3}>
                  {s.perDay.map((d) => <Cell key={d.iso} fill={d.count === 0 ? '#CDB58A' : d.iso === today() ? '#8A3A0C' : '#D9601A'} />)}
                  <LabelList dataKey="count" position="top" style={tick} formatter={(v) => (v ? v : '')} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="small sub">Day of the month along the bottom. Today is the darker bar.</div>
        </section>

        <section className="card">
          <h2>Where the jobs come from</h2>
          <div style={{ height: Math.max(160, s.bySource.length * 36) }} role="img" aria-label={`Jobs by source: ${s.bySource.map((b) => `${b.source} ${b.n}`).join(', ')}`}>
            <ResponsiveContainer>
              <BarChart data={s.bySource} layout="vertical" margin={{ top: 0, right: 44, left: 0, bottom: 0 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="source" width={96} tick={{ fill: INK, fontSize: 14 }} axisLine={false} tickLine={false} />
                <Tooltip {...tip} formatter={(v) => [v, 'Jobs']} />
                <Bar dataKey="n" fill="#8A3A0C" radius={999} barSize={20} minPointSize={6} background={{ fill: '#EADBBB', radius: 999 }}>
                  <LabelList dataKey="n" position="right" style={{ ...tick, fill: INK, fontSize: 14 }} />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="card dark">
          <h2>Pipeline</h2>
          <div className="funnel">
            {funnel.map(([label, n, bg, w]) => (
              <div key={label} className={n ? '' : 'empty'} style={{ width: `${w}%`, background: n ? bg : undefined }}>
                <span>{label}</span><span className="mono">{n}</span>
              </div>
            ))}
          </div>
          <div className="small sub">{c.skipped} skipped and {c.rejected} rejected sit outside the funnel.</div>
        </section>
      </div>

      <div className="grid">
        <section className="card" style={{ gap: 4 }}>
          <div className="row" style={{ justifyContent: 'space-between', alignItems: 'baseline' }}>
            <h2>Latest applications</h2>
            <button type="button" className="btn sm" onClick={() => go('jobs')}>See all {s.applied.length}</button>
          </div>
          {s.applied.length === 0 && <div className="empty-msg">No applications recorded yet.</div>}
          {s.applied.slice(0, 7).map((j) => (
            <div className="list-row" key={j.n}>
              <div className="mono small sub" style={{ flex: 'none', width: 56 }}>{shortDay(j.applied_on)}</div>
              <div className="grow"><b>{j.company}</b><div className="small sub">{j.title}</div></div>
              <span className={`badge ${j.status}`}>{j.status}</span>
            </div>
          ))}
        </section>

        <section className="card" style={{ gap: 4 }}>
          <h2>Needs your attention</h2>
          {s.todo.length === 0 && <div className="empty-msg">All caught up.</div>}
          {s.todo.map((t) => (
            <div className="list-row" key={t.head}>
              <div className="dot" aria-hidden="true" />
              <div className="grow"><b>{t.head}</b><div className="small sub">{t.body}</div></div>
              <button type="button" className="btn sm" onClick={() => go(t.to)}>Open</button>
            </div>
          ))}
        </section>
      </div>
    </main>
  );
}

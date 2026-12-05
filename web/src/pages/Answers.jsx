import React, { useEffect, useState } from 'react';
import { get, post } from '../api.js';

// Self-identification answers are saved and used, but hidden on screen until asked for.
const PRIVATE = ['gender', 'race', 'hispanic_or_latino', 'veteran_status', 'disability_status'];
const label = (key) => { const s = key.replace(/_/g, ' '); return s[0].toUpperCase() + s.slice(1); };

function TextBank({ heading, hint, entries, onChange, addLabel }) {
  const [editing, setEditing] = useState(null);
  const [newKey, setNewKey] = useState('');
  const copy = (text) => navigator.clipboard?.writeText(text);
  const setValue = (key, value) => onChange({ ...entries, [key]: value });
  const remove = (key) => { const next = { ...entries }; delete next[key]; onChange(next); };
  const add = (e) => {
    e.preventDefault();
    const key = newKey.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    if (!key || key in entries) return;
    onChange({ ...entries, [key]: '' }); setEditing(key); setNewKey('');
  };
  return (
    <section className="stack">
      <h2>{heading} <span className="mono small sub">{Object.keys(entries).length} saved</span></h2>
      {hint && <div className="sub">{hint}</div>}
      {Object.entries(entries).map(([key, value]) => (
        <article className="card" key={key} style={{ gap: 8 }}>
          <h3 style={{ fontSize: 17 }}>{label(key)}</h3>
          {editing === key ? (
            <label className="field">Answer
              <textarea rows={8} value={value} onChange={(e) => setValue(key, e.target.value)} />
            </label>
          ) : (
            <p style={{ margin: 0, whiteSpace: 'pre-wrap', color: '#4A3020' }}>{value.length > 320 ? `${value.slice(0, 320)}...` : value}</p>
          )}
          <div className="row">
            <button type="button" className="btn sm" onClick={() => copy(value)}>Copy</button>
            <button type="button" className="btn sm" onClick={() => setEditing(editing === key ? null : key)}>{editing === key ? 'Done editing' : 'Edit'}</button>
            <button type="button" className="btn sm" onClick={() => remove(key)}>Remove</button>
          </div>
        </article>
      ))}
      <form className="row" onSubmit={add}>
        <label className="field" style={{ flex: '1 1 220px' }}>{addLabel}<input value={newKey} onChange={(e) => setNewKey(e.target.value)} placeholder="Short name for it" /></label>
        <button type="submit" className="btn" style={{ alignSelf: 'flex-end' }}>Add</button>
      </form>
    </section>
  );
}

export default function Answers({ say }) {
  const [saved, setSaved] = useState(null);
  const [draft, setDraft] = useState(null);
  const [showPrivate, setShowPrivate] = useState(false);
  const [newQ, setNewQ] = useState('');

  const load = () => get('/api/profile').then((p) => { setSaved(p); setDraft(p); }).catch((e) => say(e.message, true));
  useEffect(() => { load(); }, []);

  if (!draft) return <main className="page"><div className="empty-msg">Loading your answers...</div></main>;

  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const setSection = (name) => (value) => setDraft({ ...draft, [name]: value });
  const setAnswer = (key, value) => setSection('answers')({ ...draft.answers, [key]: value });
  const removeAnswer = (key) => { const next = { ...draft.answers }; delete next[key]; setSection('answers')(next); };
  const addAnswer = (e) => {
    e.preventDefault();
    const key = newQ.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    if (!key || key in draft.answers) return;
    setAnswer(key, ''); setNewQ('');
  };
  const save = async () => {
    try {
      await post('/api/profile', { answers: draft.answers, long_answers: draft.long_answers, facts: draft.facts });
      say('Answers saved to profile.yaml.'); load();
    } catch (e) { say(e.message, true); }
  };

  const keys = Object.keys(draft.answers);
  const open = keys.filter((k) => !PRIVATE.includes(k));
  const hidden = keys.filter((k) => PRIVATE.includes(k));

  return (
    <main className="page">
      <div className="page-head">
        <div>
          <h1>Answer Bank</h1>
          <div className="sub">Everything a form has asked you once, so you never type it twice.</div>
        </div>
        <div className="row">
          {dirty && <button type="button" className="btn" onClick={() => setDraft(saved)}>Discard changes</button>}
          <button type="button" className="btn primary" disabled={!dirty} onClick={save}>{dirty ? 'Save changes' : 'All saved'}</button>
        </div>
      </div>

      <div className="split">
        <section className="stack" style={{ flex: '1 1 380px', minWidth: 0 }}>
          <h2>Standing answers <span className="mono small sub">{keys.length} saved</span></h2>
          <div className="card" style={{ gap: 10 }}>
            {open.map((k) => (
              <div className="row" key={k} style={{ alignItems: 'flex-end' }}>
                <label className="field" style={{ flex: '1 1 200px' }}>{label(k)}
                  <input value={draft.answers[k]} onChange={(e) => setAnswer(k, e.target.value)} />
                </label>
                <button type="button" className="btn sm" aria-label={`Remove ${label(k)}`} onClick={() => removeAnswer(k)}>Remove</button>
              </div>
            ))}
            <form className="row" onSubmit={addAnswer} style={{ alignItems: 'flex-end', borderTop: '1px solid #DCC9A2', paddingTop: 12 }}>
              <label className="field" style={{ flex: '1 1 200px' }}>New question<input value={newQ} onChange={(e) => setNewQ(e.target.value)} placeholder="e.g. notice period" /></label>
              <button type="submit" className="btn sm" style={{ minHeight: 44 }}>Add</button>
            </form>
          </div>

          <div className="card mustard" style={{ gap: 10 }}>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <b>Self-identification</b>
              <button type="button" className="btn sm" onClick={() => setShowPrivate(!showPrivate)}>{showPrivate ? 'Hide' : 'Show'}</button>
            </div>
            {showPrivate
              ? hidden.map((k) => (
                <label className="field" key={k}>{label(k)}<input value={draft.answers[k]} onChange={(e) => setAnswer(k, e.target.value)} /></label>
              ))
              : <div className="small">{hidden.length} answers (gender, race, veteran and disability status) are saved and filled in, but kept off this screen.</div>}
          </div>

          <div className="card" style={{ gap: 6 }}>
            <div className="eyebrow">Resumes in the folder</div>
            {draft.resumes.map((r) => (
              <div className="kv" key={r}><span>{r}</span><span>{r === draft.contact.resume_path ? 'default for auto-fill' : ''}</span></div>
            ))}
          </div>
        </section>

        <div className="stack" style={{ flex: '2 1 520px', minWidth: 0, gap: 28 }}>
          <TextBank heading="Written answers" addLabel="New written answer"
            hint="Long-form answers to reuse or rework for similar questions."
            entries={draft.long_answers} onChange={setSection('long_answers')} />
          <TextBank heading="Facts not on your resume" addLabel="New fact"
            hint="Things you have told the assistant that no resume mentions."
            entries={draft.facts} onChange={setSection('facts')} />
        </div>
      </div>
    </main>
  );
}

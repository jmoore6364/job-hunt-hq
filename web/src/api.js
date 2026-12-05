// Thin wrappers over the Python app's JSON endpoints. Errors come back as { error } and are thrown.
async function read(res) {
  const body = await res.json().catch(() => ({ error: `The app answered ${res.status}.` }));
  if (!res.ok || body.error) throw new Error(body.error || `The app answered ${res.status}.`);
  return body;
}

export const get = (path) => fetch(path).then(read);

export const post = (path, data = {}) =>
  fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then(read);

export const isRemote = (job) => /remote/i.test(job.location || '');

export const STATUSES = ['new', 'interested', 'applied', 'interview', 'offer', 'rejected', 'skipped'];

export const title = (s) => (s ? s[0].toUpperCase() + s.slice(1) : '');

// "2026-11-29" -> "Nov 29"
export function shortDay(iso) {
  if (!iso) return '';
  const d = new Date(`${iso}T12:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}

export function today() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

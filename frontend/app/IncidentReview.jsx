'use client';
import {useState} from 'react';

export const reviewLabels = {open: 'Open', investigating: 'Investigating', resolved: 'Resolved'};

export function IncidentIndex({sessions, current, select}) {
  const [filter, setFilter] = useState('all');
  const incidents = sessions.filter(s => s.root_candidate);
  const visible = incidents.filter(s => filter === 'all' || s.review_status === filter);
  return <section id="incidents" className="panel research-panel">
    <div className="panelhead"><h2>Incident register</h2>
      <select aria-label="Filter incidents by status" value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="all">All statuses ({incidents.length})</option>
        {Object.entries(reviewLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
    </div>
    {visible.length ? <div className="tablewrap"><table><thead><tr><th>Session</th><th>Created locally</th><th>Candidate</th><th>Review status</th></tr></thead>
      <tbody>{visible.map(s => <tr key={s.session_id} className={current === s.session_id ? 'active-row' : ''}>
        <td><button className="lab-link" onClick={() => select(s.session_id)}>{s.session_id.slice(0,8)}</button></td>
        <td>{new Date(s.created_at).toLocaleString()}</td><td>{s.root_candidate}</td><td>{reviewLabels[s.review_status]}</td>
      </tr>)}</tbody></table></div> : <p className="muted">{incidents.length ? 'No incidents match this status.' : 'First alerts appear here as sessions receive telemetry.'}</p>}
  </section>;
}

export function IncidentReview({api, session, disabled, request}) {
  const [draft, setDraft] = useState(null);
  const [saved, setSaved] = useState(null);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const review = saved && saved.revision > session.review.revision ? saved : session.review;
  const value = draft || review;
  const conflict = draft && draft.revision !== review.revision;
  function edit(fields) {
    setDraft({...value, ...fields});
    setMessage('');
  }
  async function submit(event) {
    event.preventDefault();
    if (!draft || disabled || pending || conflict) return;
    setPending(true);
    try {
      const {status, note, revision} = draft;
      const response = await request(api + '/sessions/' + session.session_id + '/review', {
        method: 'PUT', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({status, note, revision}), signal: AbortSignal.timeout(5000)
      });
      if (!response.ok) throw Error(response.status === 409 ? 'Another reviewer saved changes. Reload the saved review.' : 'Save failed (HTTP ' + response.status + ').');
      setSaved(await response.json());
      setDraft(null);
      setMessage('Review saved.');
    } catch (error) {
      setMessage(error.message);
    } finally {
      setPending(false);
    }
  }
  return <section className="panel review-panel">
    <div className="panelhead"><h2>Incident review</h2><span>{session.session_id.slice(0,8)}</span></div>
    <p className="muted">Record the investigation outcome for this first alert. Review status is assigned by the analyst.</p>
    <form onSubmit={submit}>
      <div className="field"><label htmlFor="review-status">Review status</label>
      <select id="review-status" disabled={pending} value={value.status} onChange={e => edit({status:e.target.value})}>
        {Object.entries(reviewLabels).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
      </select></div>
      <div className="field"><label htmlFor="review-note">Investigation note</label>
        <textarea id="review-note" rows={3} maxLength={2000} disabled={pending} value={value.note} onChange={e => edit({note:e.target.value})}/>
      </div>
      <div className="review-actions"><button className="lab-button" disabled={disabled || !draft || conflict || pending}>{pending ? 'Saving…' : 'Save review'}</button>
        {draft && <button type="button" className="lab-link" disabled={pending} onClick={() => {setDraft(null); setMessage('Saved review loaded.');}}>Reload saved review</button>}
        {review.updated_at && <small>Updated {new Date(review.updated_at).toLocaleString()}</small>}
      </div>
      <p role="status">{conflict ? 'A newer review is available. Your draft is still visible.' : message}</p>
    </form>
  </section>;
}

'use client';
import {useCallback, useEffect, useState} from 'react';
import ConsoleHeader from './ConsoleHeader';
import LocalConsole from './LocalConsole';

const api = process.env.NEXT_PUBLIC_SENTINEL_API;

async function connect(key) {
  const deadline = Date.now() + 180000;
  let delay = 1500;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(api + '/identity', {
        headers: {Authorization: 'Bearer ' + key}, cache: 'no-store', redirect: 'error',
        signal: AbortSignal.timeout(15000)
      });
      if (response.status < 500) return response;
    } catch (error) {
      if (!(error instanceof TypeError || error.name === 'TimeoutError')) throw error;
    }
    await new Promise(resolve => setTimeout(resolve, delay));
    delay = Math.min(delay * 2, 8000);
  }
  throw Error('The lab took too long to wake. Please try signing in again.');
}

export default function HostedConsole() {
  const [session, setSession] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!session) return;
    let timer;
    function markActive() {
      clearTimeout(timer);
      timer = setTimeout(() => setSession(null), 15 * 60 * 1000);
    }
    markActive();
    window.addEventListener('pointerdown', markActive);
    window.addEventListener('keydown', markActive);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('pointerdown', markActive);
      window.removeEventListener('keydown', markActive);
    };
  }, [session]);
  async function signIn(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const key = new FormData(form).get('key').trim();
    setPending(true);
    setError('');
    try {
      const response = await connect(key);
      if (!response.ok) throw Error(response.status === 401 ? 'Operator key was declined.' : 'Lab unavailable (HTTP ' + response.status + '). Try again shortly.');
      const {operator} = await response.json();
      form.reset();
      setSession({key, operator});
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(false);
    }
  }
  const request = useCallback((url, options = {}) => {
    if (new URL(url).origin !== api) throw Error('Unexpected API origin');
    return fetch(url, {...options, redirect: 'error', headers: {...options.headers, Authorization: 'Bearer ' + session.key}});
  }, [session]);
  if (session) return <LocalConsole hosted request={request} operator={session.operator} logout={() => setSession(null)}/>;
  return <main><ConsoleHeader current="console"/><section className="intro"><div><h1>Live experiment lab</h1>
    <p className="muted">Run fresh HTTP traffic through six isolated services and inspect the trained models’ diagnosis.</p></div></section>
    <section className="panel"><h2>Operator access</h2><form onSubmit={signIn} className="lab-form">
      <label className="selectLabel">Operator key<input name="key" type="password" required maxLength={128} autoComplete="off"/></label>
      <button className="lab-button" disabled={pending}>{pending?'Connecting…':'Sign in'}</button></form>
      {pending&&<p role="status">Waking the backend. The first connection can take over a minute.</p>}
      {error&&<p className="notice" role="alert">{error}</p>}
      <p className="muted">Use your individual access key to run experiments and manage their incident history. The research dashboard is open to visitors.</p>
    </section></main>;
}

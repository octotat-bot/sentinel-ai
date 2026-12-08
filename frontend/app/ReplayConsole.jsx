'use client';
import {useEffect, useState} from 'react';
import ConsoleHeader from './ConsoleHeader';
import TelemetryPanels from './TelemetryPanels';

const API = process.env.NEXT_PUBLIC_SENTINEL_API;
const WAITING = 'Connecting to the replay service…';

function useRecording(path) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState({message: WAITING});
  useEffect(() => {
    let timer, stopped = false;
    const controller = new AbortController();
    const deadline = Date.now() + 300000;
    async function read() {
      try {
        const response = await fetch(API + path, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]),
          credentials: 'omit'
        });
        if (!response.ok) throw Error('Backend unavailable');
        const value = await response.json();
        if (!stopped) setResult({value});
      } catch {
        if (stopped) return;
        if (Date.now() >= deadline) {
          setResult({error: true, message: 'The replay service could not be reached. The research dashboard is available.'});
        } else {
          setResult({message: 'Waiting for the replay service. A free instance can take a few minutes to wake up and run inference.'});
          timer = setTimeout(read, 4000);
        }
      }
    }
    setResult({message: WAITING});
    read();
    return () => {stopped = true; clearTimeout(timer); controller.abort();};
  }, [path, attempt]);
  return {...result, retry: () => setAttempt(n => n + 1)};
}

function Loading({resource}) {
  return <div className="notice" role="status">{resource.message} {resource.error &&
    <button className="lab-link" onClick={resource.retry}>Retry connection</button>}</div>;
}

function Player({scenario}) {
  const resource = useRecording('/scenarios/' + scenario.id);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [delay, setDelay] = useState(850);
  const replay = resource.value;
  const last = scenario.batch_count - 1;
  useEffect(() => {
    if (!playing) return;
    if (cursor === last) {setPlaying(false); return;}
    const timer = setTimeout(() => setCursor(cursor + 1), delay);
    return () => clearTimeout(timer);
  }, [cursor, playing, last, delay]);
  if (!replay) return <Loading resource={resource}/>;

  const timeline = replay.timeline.slice(0, cursor + 1);
  const entry = timeline[cursor];
  const incident = replay.incident && replay.incident.first_alert_tick <= entry.tick ? replay.incident : null;
  const phase = scenario.onset_tick == null ? 'Healthy control' :
    cursor < scenario.onset_tick ? 'Before intervention' :
    cursor < scenario.recovery_tick ? 'Recorded intervention' : 'After intervention';
  function play() {
    if (!playing && cursor === last) setCursor(0);
    setPlaying(!playing);
  }

  return <>
    <section className="panel replay-player" aria-label="Recorded telemetry playback">
      <div className="panelhead"><h2>{scenario.title}</h2><span>{phase}</span></div>
      <div className="replay-controls">
        <button className="lab-button" onClick={play}>{playing ? 'Pause replay' : cursor === last ? 'Replay again' : 'Play replay'}</button>
        <label>Batch {cursor} of {last}<input type="range" aria-label="Replay batch" min="0" max={last} value={cursor}
          onChange={e => {setPlaying(false); setCursor(Number(e.target.value));}}/></label>
        <label>Speed<select value={delay} onChange={e => setDelay(Number(e.target.value))}>
          <option value={1700}>0.5×</option><option value={850}>1×</option><option value={425}>2×</option>
        </select></label>
      </div>
      <p className="tiny muted">Capture {scenario.capture}, episode {scenario.episode}. {scenario.root ?
        'Recorded target: '+scenario.root+' · intervention batches '+scenario.onset_tick+'–'+(scenario.recovery_tick-1)+'.' : 'Healthy traffic throughout.'}</p>
    </section>
    <TelemetryPanels data={{...replay, timeline, latest:entry, incident}} health={{forecast_enabled:true}}
      forecast={replay.forecasts[cursor]}/>
  </>;
}

export default function ReplayConsole() {
  const catalog = useRecording('/scenarios');
  const [selection, setSelection] = useState('');
  const scenario = catalog.value?.find(s => s.id === selection) || catalog.value?.[0];
  return <main>
    <ConsoleHeader current="console"/>
    <section className="intro"><div><h1>Incident replay</h1>
      <p className="muted">Explore measured HTTP traffic from the local fault lab. Playback uses recorded batches and trained-model inference. Live fault injection is available only in the local application.</p></div>
      {scenario && <label className="selectLabel">Recorded scenario<select value={scenario.id} onChange={e => setSelection(e.target.value)}>
        {catalog.value.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}
      </select></label>}
    </section>
    {scenario ? <Player key={scenario.id} scenario={scenario}/> : <Loading resource={catalog}/>}
    <footer>SENTINEL / RECORDED TELEMETRY</footer>
  </main>;
}

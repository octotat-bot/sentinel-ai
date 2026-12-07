'use client';
import {useEffect,useState} from 'react';
import ExperimentLab from './ExperimentLab';
import IncidentEvidence from './IncidentEvidence';
import ConsoleHeader from './ConsoleHeader';
import {IncidentIndex, IncidentReview} from './IncidentReview';
const API=process.env.NEXT_PUBLIC_SENTINEL_API || 'http://127.0.0.1:8000';
const NAMES={gateway:'API Gateway',orders:'Orders',auth:'Authentication',payments:'Payments',database:'Database',cache:'Cache'};
const POS={gateway:[260,42],orders:[135,126],auth:[385,126],payments:[65,226],database:[220,226],cache:[385,226]};
const EDGES=[['gateway','orders'],['gateway','auth'],['orders','payments'],['orders','database'],['payments','database'],['auth','cache']];
const pct=x=>x==null?'—':(x*100).toFixed(1)+'%';
const num=(x,d=1)=>x==null?'—':x.toFixed(d);
const title=x=>NAMES[x]||x||'—';
async function get(path,signal){
 const res=await fetch(API+path,{cache:'no-store',signal});
 if(!res.ok) throw Error('API '+res.status);
 return res.json();
}
function Topology({entry,incident}){
 const metrics=Object.fromEntries((entry?.services||[]).map(m=>[m.service,m]));
 const rank=Object.fromEntries((entry?.ranking||[]).map(m=>[m.service,m]));
 const root=entry?.streak>0?incident?.root_candidate:null;
 const [focus, setFocus] = useState('gateway');
 const sample = metrics[focus];
 return <><svg className="topology" viewBox="0 0 520 280" role="group" aria-label="Service dependency graph, arrows point to dependencies">
  <defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="#657889"/></marker></defs>
  {EDGES.map(([a,b])=>{const [x,y]=POS[a],[xx,yy]=POS[b];const dx=xx-x,dy=yy-y;const k=1/Math.max(Math.abs(dx)/59,Math.abs(dy)/23);return <line key={a+b} x1={x+dx*k} y1={y+dy*k} x2={xx-dx*k*1.05} y2={yy-dy*k*1.05} stroke="#657889" strokeWidth="1.4" markerEnd="url(#arrow)"/>;})}
  {Object.entries(POS).map(([s,[x,y]])=>{const m=metrics[s],e=rank[s]?.evidence;
   const degraded=m&&(m.error_count>0||e?.latency_ratio>=2||e?.no_traffic);
   const color=s===root?'#ff806d':degraded?'#f6c16f':m?'#75d9b2':'#657889';
   const select = () => setFocus(s);
   return <g key={s} role="button" tabIndex={0} aria-label={'Inspect '+title(s)} aria-pressed={focus===s} onClick={select} onKeyDown={event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();select();}}}><rect strokeWidth={focus===s?3:1} x={x-59} y={y-23} width="118" height="46" rx="7" fill="#15202b" stroke={color}/><circle cx={x-47} cy={y-7} r="3.5" fill={color}/><text x={x+4} y={y-3} fontSize="11" fill="#ecf1f5" textAnchor="middle">{title(s)}</text><text x={x} y={y+12} fontSize="10" fill={color} textAnchor="middle">{m?.latency_mean_ms!=null?num(m.latency_mean_ms)+' ms':m?'No traffic':'No sample'}</text></g>;
  })}
 </svg><div className="service-detail" aria-live="polite"><strong>{title(focus)}</strong><span>{sample ? sample.request_count+' requests · '+sample.error_count+' errors' : 'Awaiting telemetry'}</span><span>Calls {EDGES.filter(([from])=>from===focus).map(([,to])=>title(to)).join(', ')||'no downstream services'}</span></div></>;
}
function ScoreChart({timeline,threshold,alert}){
 const values=timeline.filter(t=>t.detector_score!=null);
 if(!values.length)return <div className="empty">Waiting for scored telemetry after calibration.</div>;
 const max=Math.max(1,timeline.at(-1).tick),x=t=>42+t/max*530,y=s=>154-s*124;
 return <svg className="chart" viewBox="0 0 600 184" role="img" aria-label="Detector score by workload batch">
 { [0,.5,1].map(v=><g key={v}><line x1="42" x2="572" y1={y(v)} y2={y(v)} stroke="#253340"/><text x="34" y={y(v)+4} textAnchor="end" fill="#98a6b6" fontSize="10">{v*100}%</text></g>)}
 <line x1="42" x2="572" y1={y(threshold)} y2={y(threshold)} stroke="#f6c16f" strokeDasharray="5 5"/>
 {alert!=null&&<line x1={x(alert)} x2={x(alert)} y1="30" y2="154" stroke="#ff806d" strokeDasharray="3 4"/>}
 <polyline points={values.map(v=>x(v.tick)+','+y(v.detector_score)).join(' ')} fill="none" stroke="#75d9b2" strokeWidth="2.5" strokeLinejoin="round"/>
 {values.map(v=><circle key={v.tick} cx={x(v.tick)} cy={y(v.detector_score)} r="2.5" fill="#75d9b2"><title>{'Batch '+v.tick+': '+pct(v.detector_score)}</title></circle>)}
 <text x="42" y="174" fontSize="10" fill="#98a6b6">0</text><text x="572" y="174" textAnchor="end" fontSize="10" fill="#98a6b6">{max+' batches (index)'}</text>
 </svg>;
}
export default function Page(){
 const [sessions,setSessions]=useState([]),[selected,setSelected]=useState('auto'),[data,setData]=useState(null),[error,setError]=useState(''),[health,setHealth]=useState(null),[fresh,setFresh]=useState(null),[forecast,setForecast]=useState(null),[historyError,setHistoryError]=useState(''),[deleting,setDeleting]=useState(false);
 useEffect(()=>{
  let stopped=false,timer,controller,lastKey='',cached=null,previousForecast=null;
  async function poll(){
   controller=new AbortController();
   const timeout=setTimeout(()=>controller.abort(),4500);
   try{
    const [h,l]=await Promise.all([get('/health',controller.signal),get('/sessions',controller.signal)]);
    const row=selected==='auto'?l.sessions[0]:l.sessions.find(s=>s.session_id===selected);
    if(!row && selected!=='auto' && !stopped){setSelected('auto');setData(null);setForecast(null);return;}
    const key=JSON.stringify([row,h.forecast_enabled,h.forecast_load_error]);
    if(key!==lastKey){
     const path=row?'/sessions/'+encodeURIComponent(row.session_id):null;
     const d=path?await get(path,controller.signal):null;
     let retryForecast=false;
     const prediction=path&&h.forecast_enabled?await get(path+'/forecast',controller.signal).catch(()=>{
      retryForecast=true;
      return {status:'unavailable',score:null,reason:'Forecast refresh failed.'};
     }):null;
     const mismatch=prediction?.tick!=null&&prediction.tick!==(d?.latest?.tick??-1);
     cached=d;
     previousForecast=mismatch?{status:'updating',score:null}:prediction;
     lastKey=mismatch||retryForecast?'':key;
    }
    if(!stopped){setHealth(h);setSessions(l.sessions);setData(cached);setForecast(previousForecast);setError('');setFresh(new Date());}
   }catch(e){if(!stopped){setError('Cannot refresh API: '+e.message);}}
   finally{clearTimeout(timeout);if(!stopped)timer=setTimeout(poll,900);}
  }
  poll();return()=>{stopped=true;clearTimeout(timer);controller?.abort();};
 },[selected]);
 function chooseSession(id){
  if(selected===id)return;
  setSelected(id);setData(null);setForecast(null);setHistoryError('');
 }
 async function deleteArchive(){
  if(!data?.archived||deleting||error)return;
  if(!window.confirm('Delete this archived session and its recorded telemetry permanently?'))return;
  setDeleting(true);setHistoryError('');
  try{
   const response=await fetch(API+'/sessions/'+encodeURIComponent(data.session_id),{method:'DELETE'});
   if(!response.ok)throw Error('HTTP '+response.status);
   setSelected('auto');setData(null);setForecast(null);
  }catch(e){setHistoryError('Unable to delete archive: '+e.message);}
  finally{setDeleting(false);}
 }
 const entry=data?.latest,incident=data?.incident,ranking=incident?.ranking||[],timeline=data?.timeline||[];
 const total=(entry?.services||[]).reduce((a,m)=>a+m.request_count,0),errors=(entry?.services||[]).reduce((a,m)=>a+m.error_count,0);
 const status=!entry?'Awaiting telemetry':entry.status==='calibrating'?'Calibrating':entry.streak>0?'Elevated score': 'Below alert threshold';
 return <main>
  <ConsoleHeader current="console" connection={error?'API unavailable':health?'API connected':'Connecting…'}/>
  <section className="intro"><div><h1>Service observatory</h1><p className="muted">Measured traffic and first-alert evidence across six local services.</p></div><label className="selectLabel">Monitoring session<select value={selected} onChange={e=>chooseSession(e.target.value)}><option value="auto">Follow newest session</option>{sessions.map(s=><option key={s.session_id} value={s.session_id}>{(s.archived?'Archived · ':'')+s.session_id.slice(0,8)+' · '+s.batches+' batches'+(s.root_candidate?' · '+title(s.root_candidate):'')}</option>)}</select><small>{fresh?'Last refresh '+fresh.toLocaleTimeString():'Waiting for API'}</small></label></section>
  {error&&<div className="notice" role="alert">{error}. Start the local FastAPI server. Existing values, if shown, are stale.</div>}
  {health&&!sessions.length&&!error&&<div className="notice">No session yet. {health?.lab_enabled ? <a href="#experiment">Run a local experiment</a> : 'Replay a recorded capture to begin.'}</div>}
  {data?.archived&&<div className="notice">Archived telemetry from {new Date(data.created_at).toLocaleString()}. The first-alert evidence is frozen. Analyst reviews remain editable. <button className="lab-link" disabled={deleting||!!error} onClick={deleteArchive}>{deleting?'Deleting…':'Delete archived session'}</button></div>}
  {historyError&&<p className="notice" role="alert">{historyError}</p>}
  {health?.history_persistent&&<p className="tiny muted">SQLite history enabled · {sessions.length}/32 stored sessions · {sessions.filter(s=>s.archived).length} restored archives</p>}

  <section className="stats">
   {[[ 'SERVICES OBSERVED',entry?entry.services.length:'—','fixed six-service topology'],['DETECTOR SCORE',pct(entry?.detector_score),status],['REQUESTS / BATCH',entry?total:'—',entry?errors+' errors (including dependency calls)':'waiting for sample'],['INCIDENT RECORD',incident?title(incident.root_candidate):'—',incident?'First alert at batch '+incident.first_alert_tick:'No recorded alert']].map(([label,value,note])=><article className="stat" key={label}><small>{label}</small><strong>{value}</strong><p>{note}</p></article>)}
  </section>
  <section className="two"><article className="panel"><div className="panelhead"><h2>Dependency topology</h2><span>CALLER → DEPENDENCY</span></div><Topology entry={entry} incident={incident}/><p className="legend"><span className="green">● Observed</span><span className="amber">● Elevated / no traffic</span><span className="red">● Recorded candidate while score elevated</span></p><p className="muted tiny">Colors describe current measured symptoms. Historical candidates remain in the incident record, not the live graph.</p></article>
  <article className="panel"><div className="panelhead"><h2>Detector timeline</h2><span>THRESHOLD {pct(data?.threshold??health?.threshold)}</span></div><ScoreChart timeline={timeline} threshold={data?.threshold??.9} alert={incident?.first_alert_tick}/><p className="muted tiny">Scores are uncalibrated. Alert policy requires {data?.persistence??health?.persistence??'—'} consecutive above-threshold batches. Batches are not seconds.</p></article></section>
  <section id="experiment"><ExperimentLab api={API} enabled={!!health?.lab_enabled&&!error} onSession={chooseSession}/></section>
  <IncidentIndex sessions={sessions} current={data?.session_id} select={chooseSession}/>
  {data?.experiment&&<section className="panel research-panel"><div className="panelhead"><h2>Recorded experiment</h2><span>{data.experiment.status}</span></div><p>{({delay:'Latency injection',error:'HTTP error',none:'Healthy control'})[data.experiment.fault]}{data.experiment.selected_service?' · '+title(data.experiment.selected_service):''} {data.experiment.outcome&&' / '+data.experiment.outcome}</p></section>}
  {data?.review&&<IncidentReview key={data.session_id} api={API} session={data} disabled={!!error}/>}
  <section className="two bottom"><article className="panel"><div className="panelhead"><h2>Root cause analysis</h2><span>{incident?'INCIDENT SNAPSHOT':'AWAITING ALERT'}</span></div>
   {incident?<><div className="root"><span>LEADING CANDIDATE</span><h3>{title(incident.root_candidate)}</h3><p>First alert · batch {incident.first_alert_tick}</p></div><div className="ranklist">{ranking.map((m,i)=><div className="rank" key={m.service}><span className="index">{String(i+1).padStart(2,'0')}</span><div><strong>{title(m.service)}</strong><small>{m.evidence.no_traffic?'No observed traffic':num(m.evidence.latency_ratio,2)+'× latency'} · error change {num(m.evidence.error_rate_delta*100,1)} pp</small><div className="track"><div style={{width:pct(m.score)}}/></div></div><strong>{pct(m.score)}</strong></div>)}</div><p className="recommend">{incident.recommendation}</p><p className="tiny muted">{incident.note}</p></>:<div className="empty">The trained detector will record an incident when its alert policy is satisfied.</div>}
  </article><article className="panel"><div className="panelhead"><h2>Service telemetry</h2><span>{entry?'BATCH '+entry.tick:'NO SAMPLE'}</span></div><div className="tablewrap"><table><thead><tr><th>Service</th><th>Requests</th><th>Errors</th><th>Mean ms</th><th>P95 ms</th></tr></thead><tbody>{(entry?.services||[]).map(m=><tr key={m.service}><td>{title(m.service)}</td><td>{m.request_count}</td><td>{m.error_count}</td><td>{num(m.latency_mean_ms)}</td><td>{num(m.latency_p95_ms)}</td></tr>)}</tbody></table></div>{!entry&&<div className="empty">No telemetry received.</div>}<p className="tiny muted">Null measurements display as —. Recorded alerts remain latched; a falling score does not prove recovery.</p></article></section>
  <IncidentEvidence incident={incident} timeline={timeline} calibration={data?.calibration_ticks}/>
  <section className="panel" style={{marginBottom:16}}>
   <div className="panelhead"><h2>Forecast research lab</h2><span className="amber">EXPERIMENTAL · NO OPERATIONAL ALERTS</span></div>
   <p className="muted">Predicts a new gateway latency-limit breach within the next two workload batches, not an outage.</p>
   {health?.forecast_load_error?<p className="notice">Forecast artifact failed to load. Diagnosis remains available.</p>:!health?.forecast_enabled?<p className="muted">Disabled by default. Enable the trusted forecast artifact on the backend to inspect research scores.</p>:!forecast?<p className="muted">Awaiting forecast sample.</p>:<div className="stats" style={{gridTemplateColumns:'repeat(auto-fit,minmax(150px,1fr))',marginTop:16}}>
   <article className="stat"><small>FORECAST SCORE</small><strong>{pct(forecast.score)}</strong><p>Uncalibrated · not a confidence probability</p></article>
   <article className="stat"><small>GATEWAY MEAN LATENCY</small><strong>{num(forecast.latency_ms)} ms</strong><p>Experimental limit: {num(forecast.limit_ms)} ms</p></article>
   <article className="stat"><small>RESEARCH SIGNAL</small><strong style={{fontSize:20}}>{({experimental_signal:'Above score threshold',below_threshold:'Below score threshold',already_above_limit:'Already above latency limit',calibrating:'Calibrating',unavailable:'Unavailable',updating:'Updating'})[forecast.status]||'Awaiting sample'}</strong><p>{forecast.reason||'No change to the incident alert policy.'}</p></article></div>}
   <p className="tiny muted">Reference controlled test: 40% precision, 35.29% recall, 4 of 9 measurable breach onsets warned; 9 false warning batches. Not validated for deployment. A low score does not establish safety.</p>
  </section>
  <footer><span>SENTINEL / LOCAL RESEARCH PROTOTYPE</span><span>Graph-aware RF · fixed topology · one incident per session</span></footer>
 </main>;
}

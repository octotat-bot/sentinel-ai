'use client';
import {useEffect,useState} from 'react';
import ExperimentLab from './ExperimentLab';
import TelemetryPanels, {title} from './TelemetryPanels';
import ConsoleHeader from './ConsoleHeader';
import {IncidentIndex, IncidentReview} from './IncidentReview';
const API=process.env.NEXT_PUBLIC_SENTINEL_API || 'http://127.0.0.1:8000';
async function get(request,path,signal){
 const res=await request(API+path,{cache:'no-store',signal});
 if(!res.ok) throw Error('API '+res.status);
 return res.json();
}
export default function LocalConsole({request=fetch, hosted=false, operator, logout}){
 const [sessions,setSessions]=useState([]),[selected,setSelected]=useState('auto'),[data,setData]=useState(null),[error,setError]=useState(''),[health,setHealth]=useState(null),[fresh,setFresh]=useState(null),[forecast,setForecast]=useState(null),[historyError,setHistoryError]=useState(''),[deleting,setDeleting]=useState(false);
 useEffect(()=>{
  let stopped=false,timer,controller,lastKey='',cached=null,previousForecast=null;
  async function poll(){
   if(hosted && document.hidden){timer=setTimeout(poll,4000);return;}
   controller=new AbortController();
   const timeout=setTimeout(()=>controller.abort(),4500);
   try{
    const [h,l]=await Promise.all([get(request,'/health',controller.signal),get(request,'/sessions',controller.signal)]);
    const row=selected==='auto'?l.sessions[0]:l.sessions.find(s=>s.session_id===selected);
    if(!row && selected!=='auto' && !stopped){setSelected('auto');setData(null);setForecast(null);return;}
    const key=JSON.stringify([row,h.forecast_enabled,h.forecast_load_error]);
    if(key!==lastKey){
     const path=row?'/sessions/'+encodeURIComponent(row.session_id):null;
     const d=path?await get(request,path,controller.signal):null;
     let retryForecast=false;
     const prediction=path&&h.forecast_enabled?await get(request,path+'/forecast',controller.signal).catch(()=>{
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
   finally{clearTimeout(timeout);if(!stopped)timer=setTimeout(poll,hosted?4000:900);}
  }
  poll();return()=>{stopped=true;clearTimeout(timer);controller?.abort();};
 },[selected,request,hosted]);
 function chooseSession(id){
  if(selected===id)return;
  setSelected(id);setData(null);setForecast(null);setHistoryError('');
 }
 async function deleteArchive(){
  if(!data?.archived||deleting||error)return;
  if(!window.confirm('Delete this archived session and its recorded telemetry permanently?'))return;
  setDeleting(true);setHistoryError('');
  try{
   const response=await request(API+'/sessions/'+encodeURIComponent(data.session_id),{method:'DELETE'});
   if(!response.ok)throw Error('HTTP '+response.status);
   setSelected('auto');setData(null);setForecast(null);
  }catch(e){setHistoryError('Unable to delete archive: '+e.message);}
  finally{setDeleting(false);}
 }
 return <main>
  <ConsoleHeader current="console" connection={error?'API unavailable':health?'API connected':'Connecting…'}/>
  {hosted&&<div className="lab-status-head"><span>Operator · {operator}</span><button className="lab-link" onClick={logout}>Sign out</button></div>}
  <section className="intro"><div><h1>Service observatory</h1><p className="muted">Measured traffic and first-alert evidence across six internal HTTP services.</p></div><label className="selectLabel">Monitoring session<select value={selected} onChange={e=>chooseSession(e.target.value)}><option value="auto">Follow newest session</option>{sessions.map(s=><option key={s.session_id} value={s.session_id}>{(s.archived?'Archived · ':'')+s.session_id.slice(0,8)+' · '+s.batches+' batches'+(s.root_candidate?' · '+title(s.root_candidate):'')}</option>)}</select><small>{fresh?'Last refresh '+fresh.toLocaleTimeString():'Waiting for API'}</small></label></section>
  {error&&<div className="notice" role="alert">{error}. {hosted?'Retrying the backend connection.':'Start the local FastAPI server.'} Existing values, if shown, are stale.</div>}
  {health&&!sessions.length&&!error&&<div className="notice">No session yet. {health?.lab_enabled ? <a href="#experiment">Run an experiment</a> : 'Replay a recorded capture to begin.'}</div>}
  {data?.archived&&<div className="notice">Archived telemetry from {new Date(data.created_at).toLocaleString()}. The first-alert evidence is frozen. Analyst reviews remain editable. <button className="lab-link" disabled={deleting||!!error} onClick={deleteArchive}>{deleting?'Deleting…':'Delete archived session'}</button></div>}
  {historyError&&<p className="notice" role="alert">{historyError}</p>}
  {health?.history_persistent&&<p className="tiny muted">{health.storage||'SQLite'} history enabled · {sessions.length}/{hosted?8:32} stored sessions · {sessions.filter(s=>s.archived).length} archives</p>}

  <TelemetryPanels data={data} health={health} forecast={forecast}>
  <section id="experiment"><ExperimentLab request={request} hosted={hosted} api={API} enabled={!!health?.lab_enabled&&!error} onSession={chooseSession}/></section>
  <IncidentIndex sessions={sessions} current={data?.session_id} select={chooseSession}/>
  {data?.experiment&&<section className="panel research-panel"><div className="panelhead"><h2>Recorded experiment</h2><span>{data.experiment.status}</span></div><p>{({delay:'Latency injection',error:'HTTP error',none:'Healthy control'})[data.experiment.fault]}{data.experiment.selected_service?' · '+title(data.experiment.selected_service):''} {data.experiment.outcome&&' / '+data.experiment.outcome}</p></section>}
  {data?.review&&<IncidentReview request={request} key={data.session_id} api={API} session={data} disabled={!!error}/>}
  </TelemetryPanels>
  <footer><span>SENTINEL / INCIDENT INTELLIGENCE</span><span>Graph-aware RF · fixed topology · one incident per session</span></footer>
 </main>;
}

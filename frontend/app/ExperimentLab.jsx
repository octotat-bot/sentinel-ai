'use client';
import {useEffect,useState} from 'react';

const LABELS={gateway:'API Gateway',orders:'Orders',auth:'Authentication',payments:'Payments',database:'Database',cache:'Cache'};
const FAULTS={none:'Healthy control',delay:'Latency injection (+120 ms)',error:'HTTP 503 error'};
const label=x=>LABELS[x]||'—';

export default function ExperimentLab({api,enabled,onSession,request,hosted}){
 const [service,setService]=useState('cache'),[fault,setFault]=useState('delay'),[run,setRun]=useState(null),[pending,setPending]=useState(false),[error,setError]=useState(''),[pollError,setPollError]=useState('');
 useEffect(()=>{
  if(!enabled)return;
  let stopped=false,timer,controller;
  async function poll(){
   if(hosted && document.hidden){timer=setTimeout(poll,4000);return;}
   controller=new AbortController();
   const timeout=setTimeout(()=>controller.abort(),3500);
   try{
    const res=await request(api+'/lab',{cache:'no-store',signal:controller.signal});
    if(!res.ok)throw Error('HTTP '+res.status);
    const value=await res.json();
    if(!stopped){setRun(value);setPollError('');}
   }catch(e){if(!stopped)setPollError('Lab status unavailable: '+e.message);}
   finally{clearTimeout(timeout);if(!stopped)timer=setTimeout(poll,hosted?3000:800);}
  }
  poll();return()=>{stopped=true;clearTimeout(timer);controller?.abort();};
 },[api,enabled,request,hosted]);
 const running=run?.status==='running';
 const blocked=!enabled||pending||running||run?.status==='busy'||!!pollError||!run;
 async function start(e){
  e.preventDefault();
  if(blocked)return;
  setPending(true);setError('');
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),5000);
  try{
   const res=await request(api+'/lab',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({service,fault}),signal:controller.signal});
   const value=await res.json();
   if(!res.ok)throw Error(typeof value.detail==='string'?value.detail:'HTTP '+res.status);
   setRun(value);onSession(value.session_id);
  }catch(e){setError(e.message);}
  finally{clearTimeout(timeout);setPending(false);}
 }
 return <section className="panel lab-panel" aria-label="Live fault experiment">
  <div className="panelhead"><h2>Experiment control</h2><span>ISOLATED HTTP LAB / CONTROLLED FAULTS</span></div>
  <p className="muted">Choose a service and run a fresh 14-batch HTTP experiment. The inference engine receives only measured telemetry, never the selected fault label.</p>
  {!enabled?<p className="notice">{hosted?'Connecting to the lab…':'Lab disabled. Restart the local backend with SENTINEL_ENABLE_LAB=1 to enable controls.'}</p>:<>
  <form className="lab-form" onSubmit={start}>
   <label className="selectLabel">TARGET SERVICE<select value={service} onChange={e=>setService(e.target.value)} disabled={blocked||fault==='none'}>{Object.entries(LABELS).map(([key,name])=><option value={key} key={key}>{name}</option>)}</select></label>
   <label className="selectLabel">INTERVENTION<select value={fault} onChange={e=>setFault(e.target.value)} disabled={blocked}>{Object.entries(FAULTS).map(([key,name])=><option key={key} value={key}>{name}</option>)}</select></label>
   <button className="lab-button" disabled={blocked}>{pending?'Starting…':run?.status==='busy'?'Lab in use':running?'Experiment running…':'Run experiment'}</button>
  </form>
  {(error||pollError)&&<p className="notice" role="alert">{error||pollError}</p>}
  {run?.run_id&&<div className="lab-status" aria-live="polite"><div className="lab-status-head"><strong>{run.status==='complete'?'Experiment finished':run.status==='failed'?'Experiment stopped':run.phase}</strong><span className="muted">{run.batches}/{run.total_batches} batches</span></div>
  <progress max={run.total_batches} value={run.batches}/><div className="lab-status-head"><span>{FAULTS[run.fault]} · {label(run.selected_service)}</span><button className="lab-link" onClick={()=>onSession(run.session_id)}>View session</button></div>
  {run.status==='complete'&&<div className="lab-verdict"><div><small>INJECTED ROOT</small><strong>{label(run.selected_service)}</strong></div><div><small>MODEL CANDIDATE</small><strong>{label(run.predicted_service)}</strong></div><div><small>CONTROLLED RESULT</small><strong>{run.outcome}</strong></div></div>}
  {run.error&&<p className="notice">{run.error}</p>}
  </div>}
  </>}
  <p className="tiny muted">One bounded experiment at a time; six local service processes only. No external hosts or production systems. Completed runs are demonstrations, not independent benchmark claims.</p>
 </section>;
}

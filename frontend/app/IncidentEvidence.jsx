'use client';
const labels={gateway:'API Gateway',orders:'Orders',auth:'Authentication',payments:'Payments',database:'Database',cache:'Cache'};
const fmt=x=>x==null?'—':x.toFixed(1);
function median(values){
 const v=values.filter(x=>x!=null&&Number.isFinite(x)).sort((a,b)=>a-b);
 return v.length?(v[Math.floor((v.length-1)/2)]+v[Math.floor(v.length/2)])/2:null;
}
export default function IncidentEvidence({incident,timeline,calibration}){
 if(!incident)return null;
 const alert=timeline.find(t=>t.tick===incident.first_alert_tick);
 const baseline=timeline.filter(t=>t.tick<calibration);
 if(!alert||baseline.length!==calibration)return null;
 const byService=Object.fromEntries(alert.services.map(m=>[m.service,m]));
 const ranked=incident.ranking.map(r=>{
  const at=byService[r.service];
  const pre=median(baseline.map(t=>t.services.find(m=>m.service===r.service)?.latency_mean_ms));
  return {...r,at,pre};
 });
 return <section className="panel research-panel"><div className="panelhead"><h2>Incident evidence</h2><span>FROZEN AT ALERT · BATCH {alert.tick}</span></div>
 <p className="muted">Compare the first alert with the healthy calibration period. These measured features support investigation; they do not measure individual feature attribution or establish causality.</p>
 <div className="tablewrap"><table><thead><tr><th>Ranked service</th><th>Baseline mean*</th><th>Alert mean</th><th>Latency ratio</th><th>HTTP errors / requests</th><th>Model score</th></tr></thead><tbody>{ranked.map((r,i)=><tr key={r.service}><td>{i+1}. {labels[r.service]}{i===0&&<small className="red"> · CANDIDATE</small>}</td><td>{fmt(r.pre)} ms</td><td>{fmt(r.at?.latency_mean_ms)} ms</td><td>{r.evidence.latency_ratio==null?'—':r.evidence.latency_ratio.toFixed(2)+'×'}</td><td>{r.at?r.at.error_count+' / '+r.at.request_count:'—'}</td><td>{(r.score*100).toFixed(1)}%</td></tr>)}</tbody></table></div>
 <p className="tiny muted">*Median of per-batch mean latency across the first {calibration} calibration batches. Model ratios use a 0.1 ms denominator floor and clip at 100×; scores are uncalibrated. No-traffic measurements remain missing rather than zero.</p>
 </section>;
}

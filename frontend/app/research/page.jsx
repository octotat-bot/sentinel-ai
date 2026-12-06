import Link from 'next/link';
import results from './results.json';

const holdout=results['m04-holdout-results.json'];
const forecast=results['m06-forecast-results.json'];
const benchmark=results['rcaeval-m02-results.json'];
const names={heuristic:'Statistical heuristic',service_only_rf:'Service-only Random Forest',graph_features_rf:'Graph-aware Random Forest',node_mlp:'Node MLP',directed_gnn:'Directed GNN',persistence:'Persistence',near_threshold:'Near-threshold heuristic',linear_trend:'Linear trend',random_forest:'Random Forest'};
const pct=v=>(v*100).toFixed(2)+'%';

function Metric({label,value,note}){
 return <article className="stat"><small>{label}</small><strong>{value}</strong><p>{note}</p></article>;
}
export default function Research(){
 const a=holdout.alerts,b=benchmark.test_model,h=benchmark.test_baseline;
 return <main>
  <header><div className="brand"><div className="mark">S</div><div><strong>SENTINEL<span> / 02</span></strong><small>RESEARCH & VALIDATION</small></div></div><nav className="console-nav"><Link href="/">Live console</Link><Link href="/research" aria-current="page">Research</Link></nav></header>
  <section className="intro"><div><p className="eyebrow">EXPERIMENTS / EVIDENCE</p><h1>Measure the claim.</h1><p className="muted">Recorded experimental results, model ablations and the limits of the evidence.</p></div></section>
  <div className="notice">Research snapshot from the project owner's reported local runs. These are fixed historical measurements, not live service metrics or production guarantees.</div>
  <section className="stats">
   <Metric label="INCIDENT F1" value={pct(a.event_f1)} note="Independent local capture"/>
   <Metric label="INCIDENT RECALL" value={pct(a.event_recall)} note={a.detected+'/'+(a.detected+a.missed)+' faults detected'}/>
   <Metric label="HEALTHY EPISODES ALERTED" value={a.healthy_alert+'/'+(a.healthy_alert+a.healthy_clear)} note="Small controlled sample"/>
   <Metric label="RCA TOP-1" value={pct(holdout.ranking.graph_features_rf.top1_end_to_end)} note="End-to-end, misses included"/>
  </section>
  <section className="panel research-panel"><div className="panelhead"><h2>Independent workload holdout</h2><span>45 EPISODES · 6 REQUESTS/BATCH</span></div>
  <p className="muted">Same six-service topology and fault types; new measurements with 50% more requests per batch. All rankers share the frozen detector. A missed alert counts as an incorrect end-to-end diagnosis.</p>
  <div className="tablewrap"><table><thead><tr><th>Model</th><th>Top-1 (end-to-end)</th><th>Top-3</th><th>MRR</th></tr></thead><tbody>
  {Object.entries(holdout.ranking).map(([k,m])=><tr key={k}><td>{names[k]}{k==='graph_features_rf'&&<small className="green"> · DEFAULT</small>}</td><td><div className="research-bar"><span className="track"><span style={{width:pct(m.top1_end_to_end)}}/></span>{pct(m.top1_end_to_end)}</div></td><td>{pct(m.top3_end_to_end)}</td><td>{m.mrr_end_to_end.toFixed(3)}</td></tr>)}
  </tbody></table></div><p className="recommend">{holdout.decision}</p><p className="tiny muted">{holdout.limitations}</p></section>
  <section className="two"><article className="panel"><div className="panelhead"><h2>Recorded RCAEval benchmark</h2><span>RE1-OB · 25 TEST CASES</span></div><p className="muted">Known onset; retrospective root-cause ranking. Not comparable directly to end-to-end local incident detection.</p><div className="tablewrap"><table><thead><tr><th>Method</th><th>Top-1</th><th>Top-3</th><th>MRR</th></tr></thead><tbody>{[['Random Forest',b],['Largest shift',h]].map(([n,m])=><tr key={n}><td>{n}</td><td>{pct(m.top1)}</td><td>{pct(m.top3)}</td><td>{m.mrr.toFixed(3)}</td></tr>)}</tbody></table></div><p className="tiny muted">{benchmark.protocol}. Split: {benchmark.split}. The RF improves Top-1 by two cases but loses one at Top-3.</p></article>
  <article className="panel"><div className="panelhead"><h2>Forecasting research</h2><span>EXPERIMENTAL · 13 TEST EPISODES</span></div><p className="muted">Predict a new measured gateway latency breach within two batches while below the experimental limit.</p><div className="tablewrap"><table><thead><tr><th>Method</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>{Object.entries(forecast.test.methods).map(([k,m])=><tr key={k}><td>{names[k]}</td><td>{pct(m.precision)}</td><td>{pct(m.recall)}</td><td>{pct(m.f1)}</td></tr>)}</tbody></table></div><p className="tiny muted">RF warned of 4/9 measurable breach onsets with 9 false warning batches. No operational alerts. {forecast.decision}</p></article></section>
  <section className="panel research-panel"><div className="panelhead"><h2>Research boundaries</h2><span>WHAT WE CAN CLAIM</span></div><p>Dependency features improved root ranking in our controlled workload experiment; the GNN tied the simpler graph-aware RF. We have not established superiority across new topologies or fault families. The forecast model is not reliable enough to drive alerts.</p><p className="muted">Episode-disjoint splits, validation-only thresholds, frozen detector comparisons and an independent measured workload capture reduce leakage. The holdout is now observed and must not be reused as a fresh confirmatory test.</p><p className="tiny muted">Bundled snapshots mirror docs/m04-holdout-results.json, docs/m06-forecast-results.json and docs/rcaeval-m02-results.json at M07B. See the repository for protocols and reproducibility steps.</p></section>
  <footer><span>SENTINEL / RESEARCH SNAPSHOT</span><Link href="/">Return to monitoring console</Link></footer>
 </main>;
}

"""Train on disjoint episodes; tune thresholds on validation only."""
import json
from pathlib import Path
import joblib
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import precision_recall_fscore_support, average_precision_score
from sklearn.model_selection import train_test_split
from .simulate import generate
from .features import extract, FEATURES


def split_episodes(ids, seed=42):
    train, rest=train_test_split(np.array(sorted(set(ids))),test_size=.30,random_state=seed)
    val,test=train_test_split(rest,test_size=.50,random_state=seed)
    return train,val,test


def detection_metrics(y, scores, threshold):
    y=np.asarray(y); pred=np.asarray(scores)>=threshold
    p,r,f,_=precision_recall_fscore_support(y,pred,average='binary',zero_division=0)
    return {'precision':float(p),'recall':float(r),'f1':float(f),
            'average_precision':float(average_precision_score(y,scores)) if y.any() else None,
            'false_positive_rate':float(pred[~y.astype(bool)].mean()) if (~y.astype(bool)).any() else None}


def ranking_metrics(data, ranker, anomaly, threshold):
    ranks=[]; baseline=[]; oracle=[]; delays=[]; missed=0; early=0
    healthy_alerts=0; healthy_total=0
    for _,ep in data.groupby('episode'):
        ep=ep.copy()
        ep['anomaly']=-anomaly.score_samples(ep[FEATURES])
        root=ep.root.iloc[0]; onset=int(ep.onset.iloc[0]);
        alerts=ep.loc[ep.anomaly>=threshold,'time']
        if not root:
            healthy_total+=1; healthy_alerts+=int(not alerts.empty); continue
        early+=int((alerts<onset).any())
        after=alerts[alerts>=onset]
        # A retrospective fixed-horizon diagnostic, separated from online-style detection.
        snapshot=ep[ep.time==onset+10].copy()
        if not snapshot.empty:
            snapshot['score']=ranker.predict_proba(snapshot[FEATURES])[:,1]
            oracle.append(list(snapshot.sort_values('score',ascending=False).service).index(root)+1)
        if after.empty:
            missed+=1; continue
        t=int(after.min()); delays.append(t-onset)
        snapshot=ep[ep.time==t].copy()
        snapshot['score']=ranker.predict_proba(snapshot[FEATURES])[:,1]
        ranks.append(list(snapshot.sort_values('score',ascending=False).service).index(root)+1)
        baseline.append(list(snapshot.sort_values('own_shift',ascending=False).service).index(root)+1)
    total=len(ranks)+missed
    def summarize(r, denom):
        return {'top1':sum(x==1 for x in r)/denom if denom else None,
                'top3':sum(x<=3 for x in r)/denom if denom else None,
                'mrr':sum(1/x for x in r)/denom if denom else None}
    return {'fault_episodes':total,'missed_episodes':missed,'episodes_with_pre_onset_alert':early,
            'healthy_episodes':healthy_total,'healthy_episodes_with_alert':healthy_alerts,
            'median_detection_delay_ticks':float(np.median(delays)) if delays else None,
            'first_post_onset_alert_ranking':summarize(ranks,total),
            'first_post_onset_largest_shift_baseline':summarize(baseline,total),
            'fixed_horizon_ranking_oracle_onset':summarize(oracle,len(oracle))}


def run(out='artifacts', episodes=240, seed=42):
    if episodes < 60: raise ValueError('Use at least 60 episodes')
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    raw=generate(episodes,seed); data=extract(raw)
    train_ids,val_ids,test_ids=split_episodes(data.episode,seed)
    train,val,test=[data[data.episode.isin(ids)] for ids in (train_ids,val_ids,test_ids)]
    if any(not frame.affected.any() for frame in (train,val,test)):
        raise ValueError('Split lacks fault examples; increase episodes or change seed')
    anomaly=IsolationForest(n_estimators=100,random_state=seed,n_jobs=1)
    anomaly.fit(train.loc[train.affected==0,FEATURES])
    vs=-anomaly.score_samples(val[FEATURES]);
    candidates=np.unique(np.quantile(vs,np.linspace(.55,.99,45)))
    threshold=float(max(candidates,key=lambda t:detection_metrics(val.affected,vs,t)['f1']))
    ranker=RandomForestClassifier(n_estimators=120,max_depth=12,min_samples_leaf=4,class_weight='balanced',random_state=seed,n_jobs=1)
    # Include only fault-episode windows at/after onset for root model training.
    tr=train[(train.root!='') & (train.time>=train.onset)]
    ranker.fit(tr[FEATURES],tr.is_root)
    scores=-anomaly.score_samples(test[FEATURES])
    report={'dataset':'synthetic simulator only','seed':seed,'episode_counts':{'train':len(train_ids),'validation':len(val_ids),'test':len(test_ids)},
            'threshold':threshold,'test_detection':detection_metrics(test.affected,scores,threshold),
            'test_ranking':ranking_metrics(test,ranker,anomaly,threshold)}
    raw.to_csv(out/'telemetry.csv',index=False)
    joblib.dump({'anomaly':anomaly,'ranker':ranker,'threshold':threshold,'features':FEATURES},out/'models.joblib')
    (out/'evaluation.json').write_text(json.dumps(report,indent=2)+'\n')
    (out/'splits.json').write_text(json.dumps({k:list(map(int,v)) for k,v in [('train',train_ids),('validation',val_ids),('test',test_ids)]},indent=2)+'\n')
    return report

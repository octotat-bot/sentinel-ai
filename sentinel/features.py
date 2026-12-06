"""Causal rolling-window features: only samples at or before the scored time."""
import numpy as np
import pandas as pd
from .simulate import METRICS, EDGES, SCALE

FEATURES = [f'{m}_{stat}' for m in METRICS for stat in ('mean_shift','max_shift','trend')] + ['dependency_shift','caller_shift','own_shift']


def extract(telemetry, window=5, baseline=12):
    if window < 2 or baseline < 2:
        raise ValueError('window and baseline must be >=2')
    frames=[]
    for (_, _), rows in telemetry.groupby(['episode','service'],sort=False):
        rows=rows.sort_values('time').reset_index(drop=True)
        vals=rows[list(METRICS)].to_numpy()
        if len(vals) < baseline+window:
            continue
        center=vals[:baseline].mean(axis=0)
        spread=np.maximum(vals[:baseline].std(axis=0),SCALE*.35)
        z=(vals-center)/spread
        out=rows[['episode','time','service','root','fault','onset','affected','is_root']].copy()
        for j,m in enumerate(METRICS):
            series=pd.Series(z[:,j])
            out[f'{m}_mean_shift']=series.rolling(window).mean()
            out[f'{m}_max_shift']=series.abs().rolling(window).max()
            out[f'{m}_trend']=(series-series.shift(window-1))/(window-1)
        frames.append(out.iloc[baseline+window-1:].copy())
    if not frames:
        raise ValueError('No complete windows')
    data=pd.concat(frames,ignore_index=True)
    data['own_shift']=data[[f'{m}_mean_shift' for m in METRICS]].abs().mean(axis=1)
    lookup=data.set_index(['episode','time','service'])['own_shift']
    for name, reverse in [('dependency_shift',False),('caller_shift',True)]:
        values=np.zeros(len(data))
        for service in data.service.unique():
            peers=[a if reverse else b for a,b in EDGES if (b if reverse else a)==service]
            mask=data.service==service
            if peers:
                subset=data.loc[mask,['episode','time']]
                peer_values=[]
                for peer in peers:
                    keys=pd.MultiIndex.from_arrays([subset.episode,subset.time,[peer]*len(subset)])
                    peer_values.append(lookup.reindex(keys).fillna(0).to_numpy())
                values[mask.to_numpy()]=np.max(peer_values,axis=0)
        data[name]=values
    return data

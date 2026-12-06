"""Synthetic telemetry, NOT real infrastructure measurements.
Edges point from caller to dependency; symptoms propagate in reverse.
"""
import numpy as np
import pandas as pd

SERVICES = ('gateway', 'orders', 'auth', 'payments', 'database', 'cache')
EDGES = (('gateway','orders'), ('gateway','auth'), ('orders','payments'),
         ('orders','database'), ('payments','database'), ('auth','cache'))
METRICS = ('cpu', 'memory', 'latency_ms', 'error_rate')
FAULTS = ('cpu_pressure','memory_pressure','latency','dependency_errors')
BASE = np.array([35., 45., 100., .005])
SCALE = np.array([7., 7., 22., .006])
SIGNATURES = np.array([[4.5,.3,2.4,1.4],[.4,4.5,1.4,1.0],
                       [.2,.3,4.8,1.7],[.3,.3,2.2,4.8]])


def upstream_distances(root):
    distance = {root: 0}
    queue = [root]
    while queue:
        node = queue.pop(0)
        for caller, dependency in EDGES:
            if dependency == node and caller not in distance:
                distance[caller] = distance[node]+1
                queue.append(caller)
    return distance


def generate(n=240, seed=42, steps=60):
    if n < 1 or steps < 48:
        raise ValueError('Need at least one episode and 48 time steps')
    rng = np.random.default_rng(seed)
    records = []
    for episode in range(n):
        healthy = rng.random() < .25
        root = '' if healthy else str(rng.choice(SERVICES))
        fault = 'none' if healthy else str(rng.choice(FAULTS))
        onset = -1 if healthy else int(rng.integers(20, 36))
        distances = {} if healthy else upstream_distances(root)
        base = BASE + rng.normal(0, SCALE*.65, (len(SERVICES), 4))
        strength = rng.uniform(.8, 2.1)
        lag = int(rng.integers(2,5))
        noise = np.zeros_like(base)
        # Shared workload changes can resemble incidents without being faults.
        load = rng.normal(0,.35,steps).cumsum() / 3
        for t in range(steps):
            noise = .55*noise + rng.normal(0,.55,base.shape)*SCALE
            for j, service in enumerate(SERVICES):
                values = base[j] + noise[j] + load[t]*SCALE
                distance = distances.get(service)
                active = distance is not None and t >= onset + distance*lag
                if active:
                    ramp = min(1., (t-onset-distance*lag+1)/5)
                    if distance == 0:
                        sig = SIGNATURES[FAULTS.index(fault)]
                    else:
                        sig = np.array([.15,.15,3.8,2.8]) * (.8**(distance-1))
                    values = values + sig*SCALE*strength*ramp*rng.uniform(.85,1.15,4)
                values = np.maximum(values, 0.)
                values[:2] = np.minimum(values[:2],100.)
                values[3] = min(values[3],1.)
                records.append((episode,t,service,*values,root,fault,onset,int(active),int(active and service==root)))
    return pd.DataFrame(records, columns=['episode','time','service',*METRICS,'root','fault','onset','affected','is_root'])

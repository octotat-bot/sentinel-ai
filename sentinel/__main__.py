import argparse
import json
from .pipeline import run


def main():
    p=argparse.ArgumentParser(description='SENTINEL synthetic telemetry baseline')
    p.add_argument('--episodes',type=int,default=240)
    p.add_argument('--seed',type=int,default=42)
    p.add_argument('--out',default='artifacts')
    args=p.parse_args()
    print(json.dumps(run(args.out,args.episodes,args.seed),indent=2))

if __name__=='__main__': main()

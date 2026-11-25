import argparse
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "runs.jsonl"
EXE = ".exe" if os.name == "nt" else ""

DATASETS = {
    "longitudes": ("bench_f64", 100_000_000, 200_000_000),
    "lognormal": ("bench_i64", 100_000_000, 190_000_000),
}
WORKLOADS = {
    "read_only": dict(reads=1, inserts=0),
    "read_heavy": dict(reads=19, inserts=1),
    "write_heavy": dict(reads=1, inserts=1),
}
TUNED_AS = {"read_only": "read_only", "read_heavy": "read_only", "write_heavy": "write_heavy"}
PAGES = [128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]
BTREE_CONFIGS = [dict(page=p, search=s) for p in PAGES for s in ("binary", "linear") if s == "binary" or p <= 8192]


class Runner:
    def __init__(self, core, total):
        self.core = core
        self.total = total
        self.count = 0
        self.rows = []
        if RESULTS.exists():
            self.rows = [json.loads(l) for l in RESULTS.read_text().splitlines()]
        self.done = {json.dumps(r["params"], sort_keys=True) for r in self.rows}

    def run(self, exp, dataset, **kw):
        self.count += 1
        exe, init, total = DATASETS[dataset]
        params = dict(exp=exp, dataset=dataset, init=init, total=total)
        params.update(kw)
        key = json.dumps(params, sort_keys=True)
        if key in self.done:
            return
        args = {k: v for k, v in params.items() if k not in ("exp", "dataset", "workload")}
        args["keys"] = ROOT / "data" / f"{dataset}.bin"
        args["core"] = self.core
        cmd = [str(ROOT / "build" / (exe + EXE))] + [f"--{k}={v}" for k, v in args.items()]
        label = " ".join(f"{k}={v}" for k, v in kw.items())
        print(f"[{self.count}/{self.total}] {exp} {dataset} {label}", end=" ", flush=True)
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            print(f"FAILED: {p.stderr.strip()}", flush=True)
            return
        row = dict(params=params, result=json.loads(p.stdout.splitlines()[-1]))
        self.rows.append(row)
        self.done.add(key)
        with open(RESULTS, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"-> {row['result']['mops']:.2f} Mops/s", flush=True)

    def best(self, dataset, workload):
        rows = [r for r in self.rows if r["params"]["exp"] == "tune" and r["params"]["dataset"] == dataset
                and r["params"]["workload"] == TUNED_AS[workload]]
        top = max(rows, key=lambda r: r["result"]["mops"])
        return {k: top["params"][k] for k in ("page", "search")}


def tune(r):
    for d in DATASETS:
        for w in ("read_only", "write_heavy"):
            for cfg in BTREE_CONFIGS:
                r.run("tune", d, workload=w, index="btree", seconds=5, **cfg, **WORKLOADS[w])


def main_workloads(r):
    for d in DATASETS:
        for w in WORKLOADS:
            r.run("main", d, workload=w, index="alex", structure=1, seconds=60, **WORKLOADS[w])
            r.run("main", d, workload=w, index="btree", seconds=60, **r.best(d, w), **WORKLOADS[w])


EXPERIMENTS = dict(tune=tune, main=main_workloads)
RUNS = dict(tune=len(DATASETS) * 2 * len(BTREE_CONFIGS), main=len(DATASETS) * len(WORKLOADS) * 2)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiments", nargs="*")
    parser.add_argument("--core", type=int, default=-1)
    args = parser.parse_args()
    RESULTS.parent.mkdir(exist_ok=True)
    names = args.experiments or list(EXPERIMENTS)
    runner = Runner(args.core, sum(RUNS[n] for n in names))
    for name in names:
        EXPERIMENTS[name](runner)

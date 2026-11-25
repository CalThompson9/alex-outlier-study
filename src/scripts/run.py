import argparse
import json
import os
import platform
import statistics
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
PAGES = [128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]
BTREE_CONFIGS = [dict(page=p, search=s) for p in PAGES for s in ("binary", "linear") if s == "binary" or p <= 8192]
REPEATS = 3


def cpu_name():
    if os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor()


class Runner:
    def __init__(self, core, total):
        self.core = core
        self.env = dict(cpu=cpu_name(), core=core)
        self.total = total
        self.count = 0
        self.rows = []
        if RESULTS.exists():
            rows = [json.loads(l) for l in RESULTS.read_text().splitlines()]
            self.rows = [r for r in rows if r.get("env") == self.env]
        self.done = {json.dumps(r["params"], sort_keys=True) for r in self.rows}

    def run(self, exp, dataset, **kw):
        self.count += 1
        exe, init, total = DATASETS[dataset]
        params = dict(exp=exp, dataset=dataset, init=init, total=total)
        params.update(kw)
        key = json.dumps(params, sort_keys=True)
        if key in self.done:
            return
        args = {k: v for k, v in params.items() if k not in ("exp", "dataset", "workload", "repeat")}
        args["keys"] = ROOT / "data" / f"{dataset}.bin"
        args["core"] = self.core
        cmd = [str(ROOT / "build" / (exe + EXE))] + [f"--{k}={v}" for k, v in args.items()]
        label = " ".join(f"{k}={v}" for k, v in kw.items())
        print(f"[{self.count}/{self.total}] {exp} {dataset} {label}", end=" ", flush=True)
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            print(f"FAILED: {p.stderr.strip()}", flush=True)
            return
        row = dict(env=self.env, params=params, result=json.loads(p.stdout.splitlines()[-1]))
        self.rows.append(row)
        self.done.add(key)
        with open(RESULTS, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"-> {row['result']['mops']:.2f} Mops/s", flush=True)

    def best(self, dataset, workload):
        rows = [r for r in self.rows if r["params"]["exp"] == "tune" and r["params"]["dataset"] == dataset
                and r["params"]["workload"] == workload]
        top = max(rows, key=lambda r: r["result"]["mops"])
        return {k: top["params"][k] for k in ("page", "search")}


def tune(r):
    for d in DATASETS:
        for w in WORKLOADS:
            for cfg in BTREE_CONFIGS:
                r.run("tune", d, workload=w, index="btree", seconds=5, **cfg, **WORKLOADS[w])


def main_workloads(r):
    for repeat in range(1, REPEATS + 1):
        for d in DATASETS:
            for w, mix in WORKLOADS.items():
                insert_frac = mix["inserts"] / (mix["reads"] + mix["inserts"])
                r.run("main", d, workload=w, index="alex", insert_frac=insert_frac, structure=1, seconds=60,
                      repeat=repeat, **mix)
                r.run("main", d, workload=w, index="btree", seconds=60, repeat=repeat, **r.best(d, w), **mix)


def summary(r):
    for d in DATASETS:
        for w in WORKLOADS:
            for index in ("alex", "btree"):
                rows = [x for x in r.rows if x["params"]["exp"] == "main" and x["params"]["dataset"] == d
                        and x["params"]["workload"] == w and x["params"]["index"] == index]
                if not rows:
                    continue
                mops = [x["result"]["mops"] for x in rows]
                size = statistics.median(x["result"]["index_bytes"] for x in rows)
                per_key = statistics.median(x["result"]["index_bytes"] / (x["params"]["init"] + x["result"]["inserted"])
                                            for x in rows)
                print(f"{d} {w} {index}: median {statistics.median(mops):.2f} Mops/s ({min(mops):.2f}-{max(mops):.2f}, "
                      f"{len(mops)} runs), index {size / 2**20:.2f} MiB, {per_key:.4f} bytes/key")


EXPERIMENTS = dict(tune=tune, main=main_workloads, summary=summary)
RUNS = dict(tune=len(DATASETS) * len(WORKLOADS) * len(BTREE_CONFIGS),
            main=len(DATASETS) * len(WORKLOADS) * 2 * REPEATS, summary=0)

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

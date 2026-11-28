import argparse
import json
import os
import platform
import statistics
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
EXE = ".exe" if os.name == "nt" else ""

DATASETS = {
    "longitudes": ("bench_f64", 100_000_000, 200_000_000),
    "longlat": ("bench_f64", 100_000_000, 200_000_000),
    "lognormal": ("bench_i64", 100_000_000, 190_000_000),
    "ycsb": ("bench_u64", 100_000_000, 200_000_000),
    "longitudes_o0.1": ("bench_f64", 100_000_000, 200_000_000),
    "longitudes_o1": ("bench_f64", 100_000_000, 200_000_000),
    "lognormal_o0.1": ("bench_i64", 100_000_000, 190_000_000),
    "lognormal_o1": ("bench_i64", 100_000_000, 190_000_000),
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


def load_rows(folder):
    rows = []
    for path in sorted(folder.glob("*.jsonl")):
        rows += [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    return rows


class Runner:
    def __init__(self, folder, core, total):
        self.folder = folder
        self.core = core
        self.total = total
        self.count = 0
        info_path = folder / "info.json"
        if info_path.exists():
            info = json.loads(info_path.read_text())
            if info["core"] != core or info["cpu"] != cpu_name():
                raise SystemExit(f"{folder.name} was run on {info['cpu']} core {info['core']}: use the same --core")
        else:
            folder.mkdir(parents=True)
            info = dict(cpu=cpu_name(), core=core, started=datetime.now().isoformat(timespec="seconds"))
            info_path.write_text(json.dumps(info, indent=2) + "\n")
        self.rows = load_rows(folder)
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
        row = dict(params=params, result=json.loads(p.stdout.splitlines()[-1]))
        self.rows.append(row)
        self.done.add(key)
        with open(self.folder / f"{exp}.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"-> {row['result']['mops']:.2f} Mops/s", flush=True)

    def best(self, dataset, workload):
        rows = [r for r in self.rows if r["params"]["exp"] == "tune" and r["params"]["dataset"] == dataset
                and r["params"]["workload"] == workload]
        if not rows:
            raise SystemExit(f"no tune results for {dataset} {workload} in {self.folder.name}: "
                             "run 'tune' in the same folder first")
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
                r.run("main", d, workload=w, index="alex", structure=1, seconds=60, repeat=repeat, **mix)
                r.run("main", d, workload=w, index="btree", seconds=60, repeat=repeat, **r.best(d, w), **mix)


def summary(folder):
    info = json.loads((folder / "info.json").read_text())
    print(f"{folder.name}: {info['cpu']}, core {info['core']}")
    all_rows = load_rows(folder)
    for d in DATASETS:
        for w in WORKLOADS:
            for index in ("alex", "btree"):
                rows = [x for x in all_rows if x["params"]["exp"] == "main" and x["params"]["dataset"] == d
                        and x["params"]["workload"] == w and x["params"]["index"] == index]
                if not rows:
                    continue
                mops = [x["result"]["mops"] for x in rows]
                size = statistics.median(x["result"]["index_bytes"] for x in rows)
                per_key = statistics.median(x["result"]["index_bytes"] / (x["params"]["init"] + x["result"]["inserted"])
                                            for x in rows)
                nodes = statistics.median(x["result"]["init_data_nodes"] for x in rows) if index == "alex" else None
                extra = f", {nodes:.0f} data nodes after load" if nodes is not None else ""
                print(f"{d} {w} {index}: median {statistics.median(mops):.2f} Mops/s ({min(mops):.2f}-{max(mops):.2f}, "
                      f"{len(mops)} runs), index {size / 2**20:.2f} MiB, {per_key:.4f} bytes/key{extra}")


EXPERIMENTS = dict(tune=tune, main=main_workloads)
RUNS = dict(tune=len(DATASETS) * len(WORKLOADS) * len(BTREE_CONFIGS),
            main=len(DATASETS) * len(WORKLOADS) * 2 * REPEATS)


def latest_folder():
    folders = sorted(p for p in RESULTS.glob("*") if (p / "info.json").exists())
    if not folders:
        raise SystemExit("no results folders yet")
    return folders[-1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiments", nargs="*", choices=[*EXPERIMENTS, "summary"])
    parser.add_argument("--core", type=int, default=-1)
    parser.add_argument("--folder", help="results folder to resume or summarise (default: a new one, "
                                         "or the latest for summary)")
    args = parser.parse_args()
    names = args.experiments or [*EXPERIMENTS, "summary"]
    benchmarks = [n for n in names if n != "summary"]
    folder = RESULTS / args.folder if args.folder else None
    if benchmarks:
        folder = folder or RESULTS / datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        runner = Runner(folder, args.core, sum(RUNS[n] for n in benchmarks))
        print(f"results: {folder.relative_to(ROOT)}", flush=True)
        for name in benchmarks:
            EXPERIMENTS[name](runner)
    if "summary" in names:
        summary(folder or latest_folder())

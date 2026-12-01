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

BASE_DATASETS = {
    "longitudes": ("bench_f64", 100_000_000, 200_000_000),
    "longlat": ("bench_f64", 100_000_000, 200_000_000),
    "lognormal": ("bench_i64", 100_000_000, 190_000_000),
    "ycsb": ("bench_u64", 100_000_000, 200_000_000),
}
OUTLIER_BASES = ("longitudes", "lognormal")
OUTLIER_KINDS = {"above max": "_o", "in range": "_i"}  # file suffix, as in make_outliers.py
OUTLIER_LEVELS = ["0.1", "1", "5"]  # percent of keys
# outlier copies run with the same binary and key counts as their base dataset
ALL_DATASETS = dict(BASE_DATASETS)
ALL_DATASETS.update({base + suffix + level: BASE_DATASETS[base] for base in OUTLIER_BASES
                     for suffix in OUTLIER_KINDS.values() for level in OUTLIER_LEVELS})
MODES = {
    "baseline": list(BASE_DATASETS),
    "outliers": [d for base in OUTLIER_BASES for d in ALL_DATASETS if d.split("_")[0] == base],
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
    def __init__(self, folder, mode, core, experiments):
        self.folder = folder
        self.datasets = MODES[mode]
        self.core = core
        self.total = sum(RUNS[n] for n in experiments) * len(self.datasets)
        self.count = 0
        missing = [f"data/{d}.bin" for d in self.datasets if not (ROOT / "data" / f"{d}.bin").exists()]
        if missing:
            script = "make_outliers.py" if mode == "outliers" else "download.py"
            raise SystemExit(f"missing {', '.join(missing)}: run {script} first")
        info_path = folder / "info.json"
        if info_path.exists():
            info = json.loads(info_path.read_text())
            if folder_mode(folder) != mode:
                raise SystemExit(f"{folder.name} is a {folder_mode(folder)} run: use --mode {folder_mode(folder)}")
            if info["core"] != core or info["cpu"] != cpu_name():
                raise SystemExit(f"{folder.name} was run on {info['cpu']} core {info['core']}: use the same --core")
        else:
            folder.mkdir(parents=True)
            info = dict(mode=mode, cpu=cpu_name(), core=core, started=datetime.now().isoformat(timespec="seconds"))
            info_path.write_text(json.dumps(info, indent=2) + "\n")
        self.rows = load_rows(folder)
        self.done = {json.dumps(r["params"], sort_keys=True) for r in self.rows}

    def run(self, exp, dataset, **kw):
        self.count += 1
        exe, init, total = ALL_DATASETS[dataset]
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
        cfg = pooled_best(self.rows, dataset, workload)
        if cfg is None:
            raise SystemExit(f"no tune results for {dataset} {workload} in {self.folder.name}: "
                             "run 'tune' in the same folder first")
        return cfg


def pooled_best(rows, dataset, workload):
    """The B+Tree setting with the best median tuning speed across the dataset and all its outlier
    copies, so every outlier level of a dataset uses the same B+Tree. A dataset with no copies in
    the folder (all of baseline mode) is tuned on its own."""
    base = dataset.split("_")[0]
    speeds = {}
    for r in rows:
        p = r["params"]
        if p["exp"] == "tune" and p["dataset"].split("_")[0] == base and p["workload"] == workload:
            speeds.setdefault((p["page"], p["search"]), []).append(r["result"]["mops"])
    if not speeds:
        return None
    page, search = max(speeds, key=lambda c: statistics.median(speeds[c]))
    return dict(page=page, search=search)


def tune(r):
    for d in r.datasets:
        for w in WORKLOADS:
            for cfg in BTREE_CONFIGS:
                r.run("tune", d, workload=w, index="btree", seconds=5, **cfg, **WORKLOADS[w])


def main_workloads(r):
    for repeat in range(1, REPEATS + 1):
        for d in r.datasets:
            for w, mix in WORKLOADS.items():
                r.run("main", d, workload=w, index="alex", structure=1, seconds=60, repeat=repeat, **mix)
                r.run("main", d, workload=w, index="btree", seconds=60, repeat=repeat, **r.best(d, w), **mix)


def main_rows(all_rows, d, w, index):
    """main runs for one dataset, workload and index; B+Tree runs only with the pooled setting, so
    runs from before pooled tuning in the same folder are left out."""
    rows = [x for x in all_rows if x["params"]["exp"] == "main" and x["params"]["dataset"] == d
            and x["params"]["workload"] == w and x["params"]["index"] == index]
    cfg = pooled_best(all_rows, d, w) if index == "btree" else None
    if cfg:
        rows = [x for x in rows if all(x["params"][k] == v for k, v in cfg.items())]
    return rows


def median_mops(rows):
    return statistics.median(x["result"]["mops"] for x in rows) if rows else None


def folder_mode(folder):
    # folders from before modes existed are baseline runs
    return json.loads((folder / "info.json").read_text()).get("mode", "baseline")


def summary(folder):
    info = json.loads((folder / "info.json").read_text())
    mode = folder_mode(folder)
    print(f"{folder.name}: {mode}, {info['cpu']}, core {info['core']}")
    all_rows = load_rows(folder)
    for d in MODES[mode]:
        for w in WORKLOADS:
            for index in ("alex", "btree"):
                rows = main_rows(all_rows, d, w, index)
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
    if mode == "outliers":
        outlier_summary(all_rows)


def outlier_summary(all_rows):
    def show(v, v0):
        return f"{v:.2f}" + (f" ({v / v0 - 1:+.1%} vs 0%)" if v0 else "")

    print("\noutliers (median Mops/s, change vs the same dataset without outliers):")
    levels = [("no", "")] + [(f"{kind} {level}%", suffix + level)
                             for kind, suffix in OUTLIER_KINDS.items() for level in OUTLIER_LEVELS]
    for base in OUTLIER_BASES:
        for w in WORKLOADS:
            alex0 = median_mops(main_rows(all_rows, base, w, "alex"))
            btree0 = median_mops(main_rows(all_rows, base, w, "btree"))
            for label, suffix in levels:
                alex = median_mops(main_rows(all_rows, base + suffix, w, "alex"))
                btree = median_mops(main_rows(all_rows, base + suffix, w, "btree"))
                if alex is None or btree is None:
                    continue
                if suffix:
                    alex_s, btree_s = show(alex, alex0), show(btree, btree0)
                else:
                    alex_s, btree_s = f"{alex:.2f}", f"{btree:.2f}"
                print(f"{base} {w} {label} outliers: alex {alex_s}, btree {btree_s}, alex/btree {alex / btree:.2f}x")


EXPERIMENTS = dict(tune=tune, main=main_workloads)
# runs per dataset
RUNS = dict(tune=len(WORKLOADS) * len(BTREE_CONFIGS), main=len(WORKLOADS) * 2 * REPEATS)


def latest_folder(mode):
    folders = sorted(p for p in RESULTS.glob("*") if (p / "info.json").exists() and folder_mode(p) == mode)
    if not folders:
        raise SystemExit(f"no {mode} results folders yet")
    return folders[-1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiments", nargs="*", choices=[*EXPERIMENTS, "summary"])
    parser.add_argument("--mode", choices=MODES, default="baseline",
                        help="baseline: the paper's four datasets; outliers: longitudes and lognormal with "
                             "no outliers and 0.1%%, 1%% and 5%% outliers above the max and in range")
    parser.add_argument("--core", type=int, default=-1)
    parser.add_argument("--folder", help="results folder to resume or summarise (default: a new one, "
                                         "or the latest of this mode for summary)")
    args = parser.parse_args()
    names = args.experiments or [*EXPERIMENTS, "summary"]
    benchmarks = [n for n in names if n != "summary"]
    folder = RESULTS / args.folder if args.folder else None
    if benchmarks:
        folder = folder or RESULTS / (datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + f"_{args.mode}")
        runner = Runner(folder, args.mode, args.core, benchmarks)
        print(f"results: {folder.relative_to(ROOT)}", flush=True)
        for name in benchmarks:
            EXPERIMENTS[name](runner)
    if "summary" in names:
        summary(folder or latest_folder(args.mode))

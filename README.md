# ALEX Outlier Study

Reproduces the throughput and index size comparison between [ALEX](https://arxiv.org/abs/1905.08898) (SIGMOD 2020) and a B+Tree.

A B+Tree finds a key by following signposts down a tree. ALEX instead fits simple formulas to the data to guess where a key is, searches nearby to correct the guess, and leaves gaps so new keys are cheap to add. The paper claims this is faster and much smaller. To test that, we build both indexes with 100M keys from the authors' datasets, tune the B+Tree to its fastest settings, and give both the same mix of lookups and inserts. We measure operations per second, memory used, and how far off ALEX's guesses are. We expect the same pattern as the paper, not identical numbers, since our hardware and dataset sizes differ.

## Layout

| Path | Contents |
|---|---|
| `third_party/alex` | [microsoft/ALEX](https://github.com/microsoft/ALEX) @ `4370da6`, unmodified |
| `third_party/stx-btree` | [bingmann/stx-btree](https://github.com/bingmann/stx-btree) @ `eff5e36`, unmodified |
| `src/indexes` | adapters for both indexes |
| `src/bench.cpp` | workload harness |
| `src/scripts` | download, build, run |

## Setup

Needs an x86-64 CPU, Python 3.10+, about 8 GB of free RAM and 4 GB of disk. The compiler (Zig/Clang) and CMake come from pip.

```sh
python -m venv .venv
.venv\Scripts\Activate.ps1        # Linux: source .venv/bin/activate
pip install -r requirements.txt
python src/scripts/download.py
python src/scripts/build.py
```

`download.py` fetches the authors' longitudes and lognormal datasets (3.1 GB).

## Run

```sh
python src/scripts/run.py --core 2
```

`--core` pins to one logical CPU; keep it the same for every run. Output goes to `results/runs.jsonl` with the CPU name and core. Finished runs on the same CPU and core are skipped on restart.

| Experiment | Runs |
|---|---|
| `tune` | tries different B+Tree page sizes and search modes and keeps the fastest, so ALEX is compared against a B+Tree at its best (102 runs of 5 s) |
| `main` | ALEX and the tuned B+Tree on each dataset and workload, three times each (36 runs of up to 60 s) |
| `summary` | prints the median speed and index size of the `main` runs |

To run one, name it: `run.py tune --core 2`. Run `tune` first.

Each run starts from 100M keys. Workloads are read-only, read-heavy (19 reads per insert) and write-heavy (1 read per insert), with Zipfian reads. Results hold throughput and index and data size; ALEX runs in `main` add node counts, depth, expansions and prediction errors. ALEX is told the fraction of inserts to expect in each workload.

The authors' own benchmark is also built, as `build/alex_benchmark`.

## Results

Expected values are from the paper. "Up to" means the best case across its four datasets.

| ALEX vs B+Tree | Expected | Actual (longitudes) | Actual (lognormal) |
|---|---|---|---|
| Throughput, read-only | up to 4.1× higher | | |
| Throughput, read-heavy | up to 4.0× higher (one figure for all read-write workloads) | | |
| Throughput, write-heavy | up to 4.0× higher (same figure), with a smaller lead than read-heavy | | |
| Index size, read-only | up to 800× smaller | | |
| Index size, read-heavy and write-heavy | up to 2000× smaller | | |
| ALEX data nodes after bulk load (read-only) | longitudes 4,450, lognormal 757 | | |
| ALEX average depth after bulk load (read-only) | longitudes 1.01, lognormal 1.80 | | |

## Differences from the paper

| | Paper | Here |
|---|---|---|
| Compared with ALEX | B+Tree, Model B+Tree, Learned Index, ART | B+Tree |
| Datasets | longitudes, longlat, lognormal, YCSB | longitudes, lognormal |
| Longitudes size | 1B keys | 200M keys |
| Workloads | read-only, read-heavy, write-heavy, range scan, write-only | read-only, read-heavy, write-heavy |
| ALEX expected inserts | not stated; the released benchmark uses the default (100%) | each workload's insert fraction |
| B+Tree code | STX | STX, with a patched copy that turns its disabled binary search back on. The STX author [found linear search faster on small pages](http://panthema.net/2013/0504-STX-B+Tree-Binary-vs-Linear-Search) (up to 256 B), but we found no stated reason for turning binary search off on larger ones. Without it, large pages are slowed by checking keys one by one. |

# ALEX Outlier Study

Reproduces the throughput and index size comparison between [ALEX](https://arxiv.org/abs/1905.08898) (SIGMOD 2020) and a B+Tree.

A B+Tree finds a key by following signposts down a tree. ALEX instead fits simple formulas to the data to guess where a key is, searches nearby to correct the guess, and leaves gaps so new keys are cheap to add. The paper claims this is faster and much smaller. To test that, we build both indexes with 100M keys from each of the authors' four datasets and give both the same mixes of lookups and inserts. For each mix, we tune the B+Tree to its fastest settings and run ALEX with its default settings. We run each test three times, report the median speed and index size, and record how far off ALEX's guesses are. We expect the same pattern as the paper, not identical numbers, since our hardware, some settings and the size of the longitudes dataset differ.

## Layout

| Path | Contents |
|---|---|
| `third_party/alex` | [microsoft/ALEX](https://github.com/microsoft/ALEX) @ `4370da6`, unmodified |
| `third_party/stx-btree` | [bingmann/stx-btree](https://github.com/bingmann/stx-btree) @ `eff5e36`, unmodified |
| `src/indexes` | adapters for both indexes |
| `src/bench.cpp` | workload harness |
| `src/scripts` | download, build, run |

## Datasets

| Dataset | What it is |
|---|---|
| Longitudes | Real data: 200M east-west map coordinates from OpenStreetMap, between -180 and 180. They bunch up where many places are mapped, such as cities, and thin out over oceans, so the pattern is uneven and harder for ALEX to learn. |
| Longlat | Real data: 200M map locations from OpenStreetMap, with each longitude and latitude pair squeezed into one number. The result jumps around a lot, so the paper treats it as the hardest dataset for ALEX. |
| Lognormal | Synthetic data: 190M whole numbers drawn at random from a lognormal distribution. Most are fairly small and a few are huge, but they follow one smooth curve, so the pattern is easier for ALEX to learn. |
| YCSB | Synthetic data: 200M user IDs from the YCSB database benchmark, spread almost evenly across all 64-bit numbers, so the pattern is the easiest of the four. |

All four come from the ALEX authors. None contain repeated keys, and all are in random order, so the first 100M keys are a fair sample of the rest.

## Setup

Needs an x86-64 CPU, Python 3.10+, about 8 GB of free RAM and 7 GB of disk. The compiler (Zig/Clang) and CMake come from pip.

```sh
python -m venv .venv
.venv\Scripts\Activate.ps1        # Linux: source .venv/bin/activate
pip install -r requirements.txt
python src/scripts/download.py
python src/scripts/build.py
```

`download.py` fetches the authors' four datasets (6.3 GB).

## Run

```sh
python src/scripts/run.py --core 2
```

`--core` pins to one logical CPU. Each time you run `run.py`, it makes a new folder named after the start time, such as `results/2026-11-27_18-30-05/`, holding:

| File | Contents |
|---|---|
| `info.json` | CPU name, core and start time |
| `tune.jsonl` | one line per B+Tree tuning run |
| `main.jsonl` | one line per ALEX or B+Tree run in `main` |

| Experiment | Runs |
|---|---|
| `tune` | tries different B+Tree page sizes and search modes and keeps the fastest, so ALEX is compared against a B+Tree at its best (204 runs of 5 s) |
| `main` | ALEX and the tuned B+Tree on each dataset and workload, three times each (72 runs of up to 60 s). Uses the `tune` results from the same folder. |
| `summary` | prints the median speed, index size and ALEX data nodes of the `main` runs. Uses the latest folder unless given `--folder` |

With no experiment named, `run.py` runs all three. To run one, name it: `run.py tune --core 2`. To carry on with an interrupted run, pass its folder: `run.py --core 2 --folder 2026-11-27_18-30-05`. Finished runs in that folder are skipped.

### Cache size

On a Ryzen 9 9950X3D (Callum's CPU), logical CPUs 0–15 share a 96 MB L3 cache and 16–31 share a 32 MB one. To see how much the large cache helps the B+Tree, run everything twice on matching cores:

```sh
python src/scripts/run.py --core 2     # 96 MB cache
python src/scripts/run.py --core 18    # 32 MB cache
```

The two groups of cores also run at slightly different clock speeds, so a gap between them is not only down to the cache.

Each run starts from 100M keys. Workloads are read-only, read-heavy (19 reads per insert) and write-heavy (1 read per insert), with Zipfian reads. Results hold throughput and index and data size; ALEX runs in `main` add node counts, depth, expansions and prediction errors. ALEX keeps its default settings, as in the authors' benchmark.

The authors' own benchmark is also built, as `build/alex_benchmark`.

## Results

### Two datasets, core 2 (96 MB cache), ALEX told the share of inserts

Expected values are from the paper. "Up to" means the best case across its four datasets. Actual values are medians of three runs on one core (`--core 2`) of a Ryzen 9 9950X3D, from `results/2026-11-25_10-03-00`. That run used an older setup that told ALEX the share of inserts to expect (0% read-only, 5% read-heavy, 50% write-heavy); ALEX now keeps its default. Brackets show ALEX vs B+Tree. Our index sizes are per key, since the two indexes can finish with different numbers of keys.

| ALEX vs B+Tree | Expected | Actual (longitudes) | Actual (lognormal) |
|---|---|---|---|
| Throughput, read-only | up to 4.1× higher | 2.7× higher (15.74 vs 5.87 Mops/s) | 2.5× higher (15.74 vs 6.28 Mops/s) |
| Throughput, read-heavy | up to 4.0× higher (one figure for all read-write workloads) | 3.1× higher (14.00 vs 4.45 Mops/s) | 3.2× higher (15.24 vs 4.75 Mops/s) |
| Throughput, write-heavy | up to 4.0× higher (same figure), with a smaller lead than read-heavy | 2.7× higher (8.57 vs 3.22 Mops/s) | 3.1× higher (10.44 vs 3.35 Mops/s) |
| Index size, read-only | up to 800× smaller | 26× smaller (0.020 vs 0.516 bytes/key) | 22× smaller (0.023 vs 0.516 bytes/key) |
| Index size, read-heavy | up to 2000× smaller (one figure for all read-write workloads) | 17× smaller (0.073 vs 1.248 bytes/key) | 5.7× smaller (0.117 vs 0.665 bytes/key) |
| Index size, write-heavy | up to 2000× smaller (same figure) | 19× smaller (0.056 vs 1.067 bytes/key) | 6.0× smaller (0.090 vs 0.540 bytes/key) |
| ALEX data nodes after bulk load (read-only) | longitudes 4,450, lognormal 757 | 8,795 | 1,028 |
| ALEX average depth after bulk load (read-only) | longitudes 1.01, lognormal 1.80 | 1.00 | 1.79 |

ALEX was faster and had a smaller index in every test, so the paper's main result holds. It was 2.5 to 3.2 times faster, with repeats within about 3% of each other, and its lead was smaller on write-heavy than on read-heavy, as the paper found. The size savings were far below the paper's best cases. They are also approximate, because two B+Tree page sizes were nearly tied for fastest in some tests and the larger one roughly halves the B+Tree's index. A smaller index also does not always mean less memory: counting the stored data, ALEX used about 34% more than the B+Tree on read-only. ALEX's depth matches the paper closely, but it built more data nodes, about twice as many on longitudes. After loading, it guessed the exact position of 69% of lognormal keys but only 48% of longitudes keys, so longitudes is the harder dataset to learn.

### Four datasets, core 18 (32 MB cache), ALEX on default settings

Actual values are medians of three runs on core 18 of the same Ryzen 9 9950X3D, from `results/2026-11-27_18-19-08`. Core 18 has a 32 MB L3 cache instead of core 2's 96 MB. ALEX keeps its default settings, as in the authors' benchmark. Brackets show ALEX vs B+Tree, as above.

| ALEX vs B+Tree | Expected | Actual (longitudes) | Actual (longlat) | Actual (lognormal) | Actual (YCSB) |
|---|---|---|---|---|---|
| Throughput, read-only | up to 4.1× higher | 3.2× higher (13.81 vs 4.30 Mops/s) | 2.1× higher (8.27 vs 3.97 Mops/s) | 3.0× higher (12.94 vs 4.28 Mops/s) | 3.1× higher (13.98 vs 4.49 Mops/s) |
| Throughput, read-heavy | up to 4.0× higher (one figure for all read-write workloads) | 3.7× higher (13.12 vs 3.57 Mops/s) | 2.5× higher (7.60 vs 3.07 Mops/s) | 3.5× higher (11.95 vs 3.38 Mops/s) | 3.8× higher (13.54 vs 3.56 Mops/s) |
| Throughput, write-heavy | up to 4.0× higher (same figure), with a smaller lead than read-heavy | 3.3× higher (7.70 vs 2.34 Mops/s) | 1.7× higher (4.22 vs 2.43 Mops/s) | 3.5× higher (9.33 vs 2.65 Mops/s) | 3.3× higher (8.75 vs 2.69 Mops/s) |
| Index size, read-only | up to 800× smaller | 16× smaller (0.032 vs 0.516 bytes/key) | 4.6× smaller (0.233 vs 1.063 bytes/key) | 3.0× smaller (0.171 vs 0.516 bytes/key) | 788× smaller (0.00065 vs 0.516 bytes/key) |
| Index size, read-heavy | up to 2000× smaller (one figure for all read-write workloads) | 47× smaller (0.025 vs 1.182 bytes/key) | 4.3× smaller (0.260 vs 1.128 bytes/key) | 9.3× smaller (0.126 vs 1.162 bytes/key) | 2,716× smaller (0.00047 vs 1.264 bytes/key) |
| Index size, write-heavy | up to 2000× smaller (same figure) | 46× smaller (0.025 vs 1.181 bytes/key) | 7.3× smaller (0.162 vs 1.178 bytes/key) | 13× smaller (0.090 vs 1.168 bytes/key) | 3,544× smaller (0.00033 vs 1.160 bytes/key) |
| ALEX data nodes after bulk load (read-only) | longitudes 4,450, lognormal 757 | 14,221 | 69,349 | 1,357 | 260 |
| ALEX average depth after bulk load (read-only) | longitudes 1.01, lognormal 1.80 | 1.00 | 1.26 | 1.46 | 2.00 |
| Keys whose position ALEX guessed exactly after loading | not reported | 49% | 37% | 69% | 57% |

ALEX was again faster and had a smaller index in every test, now on all four of the paper's datasets. It was 1.7 to 3.8 times faster. On YCSB, its index was up to about 3,500 times smaller, which matches the paper's "up to 2000×". The paper's large size savings therefore come from YCSB, a dataset whose keys are spread so evenly that ALEX needs only 260 data nodes for 100M keys. Longlat was the hardest dataset for ALEX: it built the most data nodes, guessed the fewest positions exactly and had the smallest lead in every workload. Across the four datasets, the harder the data was to learn, the smaller ALEX's lead over the B+Tree, which is the pattern our outlier experiment tests. Counting the stored data as well as the index, ALEX still used 25–34% more memory than the B+Tree on read-only.

The PC slowed down during parts of this session, so speeds varied by up to 30% between repeats. Each ALEX run is followed straight away by its B+Tree run, so both slowed together and the speed-up within each repeat varied far less: within 5% in 9 of the 12 tests, and up to 17% in longitudes write-heavy, lognormal read-heavy and lognormal write-heavy. Treat the exact Mops/s values with care, and the speed-ups as reliable to about one decimal place.

Both indexes were slower than on core 2, but the B+Tree lost more speed (for example, 27% on longitudes read-only, against 12% for ALEX), so ALEX's lead grew on the smaller cache. This session also changed ALEX's settings, so part of that change may come from the settings rather than the cache. A matching session on core 2 would separate the two. ALEX's structure after loading does not depend on the CPU. With default settings it built more data nodes than when told the share of inserts (14,221 vs 8,795 on longitudes, 1,357 vs 1,028 on lognormal), moving further from the paper. Lognormal's depth also moved away from the paper's (1.46 vs 1.80). So the setting does not explain why we build more data nodes than the paper. The smaller longitudes dataset (200M keys vs 1B) is the most likely remaining reason.

## Differences from the paper

| | Paper | Here |
|---|---|---|
| Compared with ALEX | B+Tree, Model B+Tree, Learned Index, ART | B+Tree |
| Datasets | longitudes, longlat, lognormal, YCSB | the same four |
| Longitudes size | 1B keys | 200M keys, the most the authors published. Making 1B ourselves would mean processing all of OpenStreetMap (about 80 GB) without knowing how the authors picked their keys. Each run only adds up to 100M keys anyway. |
| Workloads | read-only, read-heavy, write-heavy, range scan, write-only | read-only, read-heavy, write-heavy |
| B+Tree code | STX | STX, with a patched copy that turns its disabled binary search back on. The STX author [found linear search faster on small pages](http://panthema.net/2013/0504-STX-B+Tree-Binary-vs-Linear-Search) (up to 256 B), but we found no stated reason for turning binary search off on larger ones. Without it, large pages are slowed by checking keys one by one. |

## TODO

- [x] Set up ALEX, the STX B+Tree and the datasets
- [x] Reproduce ALEX's throughput and index size results against the B+Tree
- [ ] Literature review: Kraska et al. (RMI), ALEX and the papers they build on
- [ ] Decide the number and placement of outliers, and confirm the dataset sizes
- [ ] Create copies of longitudes and lognormal with increasing amounts of outliers
- [ ] Run ALEX and the B+Tree on the regular and outlier datasets, using the same machine and core
- [ ] Analyse how ALEX's speed changes as outliers increase, and whether its lead over the B+Tree shrinks (our hypothesis)
- [ ] Make charts, then write the report and presentation

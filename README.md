# ALEX Outlier Study

Reproduces the throughput and index size comparison between [ALEX](https://arxiv.org/abs/1905.08898) (SIGMOD 2020) and a B+Tree.

A B+Tree finds a key by following signposts down a tree. ALEX instead fits simple formulas to the data to guess where a key is, searches nearby to correct the guess, and leaves gaps so new keys are cheap to add. The paper claims this is faster and much smaller. To test that, we build both indexes with 100M keys from two of the authors' datasets, longitudes and lognormal, and give both the same mixes of lookups and inserts. For each mix, we tune the B+Tree to its fastest settings and tell ALEX what share of inserts to expect. We run each test three times, report the median speed and index size, and record how far off ALEX's guesses are. We expect the same pattern as the paper, not identical numbers, since our hardware, some settings and the size of the longitudes dataset differ.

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
| Lognormal | Made-up data: 190M whole numbers drawn at random from a lognormal distribution. Most are fairly small and a few are huge, but they follow one smooth curve, so the pattern is easier for ALEX to learn. |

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

Each run starts from 100M keys. Workloads are read-only, read-heavy (19 reads per insert) and write-heavy (1 read per insert), with Zipfian reads. Results hold throughput and index and data size; ALEX runs in `main` add node counts, depth, expansions and prediction errors. ALEX is told what share of operations will be inserts: 0% for read-only, 5% for read-heavy and 50% for write-heavy.

The authors' own benchmark is also built, as `build/alex_benchmark`.

## Results

Expected values are from the paper. "Up to" means the best case across its four datasets. Actual values are medians of three runs on one core (`--core 2`) of a Ryzen 9 9950X3D. Brackets show ALEX vs B+Tree. Our index sizes are per key, since the two indexes can finish with different numbers of keys.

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

## Differences from the paper

| | Paper | Here |
|---|---|---|
| Compared with ALEX | B+Tree, Model B+Tree, Learned Index, ART | B+Tree |
| Datasets | longitudes, longlat, lognormal, YCSB | longitudes, lognormal |
| Longitudes size | 1B keys | 200M keys |
| Workloads | read-only, read-heavy, write-heavy, range scan, write-only | read-only, read-heavy, write-heavy |
| Share of inserts ALEX plans for when it is built | not stated; the authors' benchmark keeps ALEX's default, which assumes every operation is an insert (100%) | the real share for each workload: 0% for read-only, 5% for read-heavy, 50% for write-heavy |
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

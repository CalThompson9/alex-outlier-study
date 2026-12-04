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
| `src/scripts` | download, make outliers, build, run |
| `charts` | the README's charts |

## Datasets

| Dataset | What it is |
|---|---|
| Longitudes | Real data: 200M east-west map coordinates from OpenStreetMap, between -180 and 180. They bunch up where many places are mapped, such as cities, and thin out over oceans, so the pattern is uneven and harder for ALEX to learn. |
| Longlat | Real data: 200M map locations from OpenStreetMap, with each longitude and latitude pair squeezed into one number. The result jumps around a lot, so the paper treats it as the hardest dataset for ALEX. |
| Lognormal | Synthetic data: 190M whole numbers drawn at random from a lognormal distribution. Most are fairly small and a few are huge, but they follow one smooth curve, so the pattern is easier for ALEX to learn. |
| YCSB | Synthetic data: 200M user IDs from the YCSB database benchmark, spread almost evenly across all 64-bit numbers, so the pattern is the easiest of the four. |

All four come from the ALEX authors. None contain repeated keys, and all are in random order, so the first 100M keys are a fair sample of the rest.

## Setup

Needs an x86-64 CPU, Python 3.10+, about 8 GB of free RAM and 25 GB of disk (7 GB without the outlier datasets). The compiler (Zig/Clang) and CMake come from pip.

```sh
python -m venv .venv
.venv\Scripts\Activate.ps1        # Linux: source .venv/bin/activate
pip install -r requirements.txt
python src/scripts/download.py
python src/scripts/make_outliers.py
python src/scripts/build.py
```

`download.py` fetches the authors' four datasets (6.3 GB). `make_outliers.py` makes the outlier copies of longitudes and lognormal (18.7 GB, see [Outliers](#outliers)).

## Run

```sh
python src/scripts/run.py --core 18                    # baseline comparison
python src/scripts/run.py --core 18 --mode outliers    # outlier comparison
```

`--core` pins to one logical CPU. We use core 18, whose 32 MB L3 cache is closer to the paper's setup (see [Cache size](#cache-size)). `--mode` picks the datasets:

| Mode | Datasets |
|---|---|
| `baseline` (default) | longitudes, longlat, lognormal and YCSB, to compare ALEX and the B+Tree as in the paper |
| `outliers` | longitudes and lognormal, each with no outliers and with 0.1%, 1% and 5% outliers of both kinds (see [Outliers](#outliers)) |

`run.py` stops straight away if a dataset file for the mode is missing. Each time you run it, it makes a new folder named after the start time and mode, such as `results/2026-11-27_18-30-05_outliers/`, holding:

| File | Contents |
|---|---|
| `info.json` | mode, CPU name, core and start time |
| `tune.jsonl` | one line per B+Tree tuning run |
| `main.jsonl` | one line per ALEX or B+Tree run in `main` |

| Experiment | Runs |
|---|---|
| `tune` | tries different B+Tree page sizes and search modes and keeps the fastest, so ALEX is compared against a B+Tree at its best (51 runs of 5 s per dataset) |
| `main` | ALEX and the tuned B+Tree on each dataset and workload, three times each (18 runs of up to 60 s per dataset). Uses the `tune` results from the same folder. |
| `summary` | prints the median speed, index size and ALEX data nodes of the `main` runs, and in `outliers` mode the [outlier comparison](#outliers). Uses the latest folder of the given mode unless given `--folder` |

With no experiment named, `run.py` runs all three.

### Cache size

On a Ryzen 9 9950X3D (Callum's CPU), logical CPUs 0–15 share a 96 MB L3 cache and 16–31 share a 32 MB one. To see how much the large cache helps the B+Tree, run everything twice on matching cores:

```sh
python src/scripts/run.py --core 2     # 96 MB cache
python src/scripts/run.py --core 18    # 32 MB cache
```

The two groups of cores also run at slightly different clock speeds, so a gap between them is not only down to the cache.

Each run starts from 100M keys. Workloads are read-only, read-heavy (19 reads per insert) and write-heavy (1 read per insert), with Zipfian reads. Results hold throughput, in Mops/s (millions of lookups and inserts per second), and index and data size; ALEX runs in `main` add node counts, depth, the size and fanout of the largest inner node and the root, expansions and prediction errors. ALEX keeps its default settings, as in the authors' benchmark.

The authors' own benchmark is also built, as `build/alex_benchmark`.

## Outliers

The outlier experiment tests whether ALEX's lead over the B+Tree shrinks as its data gets harder to learn. `make_outliers.py` makes copies of longitudes and lognormal in which 0.1%, 1% or 5% of keys are replaced by one of two kinds of outlier:

| Kind | Files | Outliers |
|---|---|---|
| Above max | `<dataset>_o0.1.bin`, `_o1.bin`, `_o5.bin` | single keys above the dataset's largest key, by a distance drawn evenly on a log scale between 0.001 and 100 times the dataset's range (for longitudes, the range is 360, so they land between about 180.4 and 36,180) |
| In range | `<dataset>_i0.1.bin`, `_i1.bin`, `_i5.bin` | clusters of 100 keys, each squeezed in next to a randomly picked existing key, so they sit among the normal keys and follow the data's own density |

Above-max outliers stretch the key range, and ALEX can move them into nodes of their own. In-range clusters put far more keys in one small spot than the data around it has, which bends the straight-line fit of the data node that covers that spot. On longitudes, a cluster's 100 keys are spread evenly across the gap between two neighbouring keys. Lognormal keys are whole numbers, and the median gap between neighbours is only 26, so a cluster takes the free whole numbers of that gap and carries on into the next ones until it has 100, usually spanning about 5 gaps. Clusters never share a gap, and a spot with too few free numbers nearby is skipped.

The replaced keys are picked at random, so about half the outliers are in the first 100M keys that are bulk loaded, and the rest arrive as inserts. Read-only runs therefore see only the first half, while write-heavy runs insert all remaining keys and see both.

Each dataset and kind has its own fixed seed, so the files are the same every time. Each level's outliers are the first part of the next level's, at the same positions and with the same values, so a difference between levels comes from the number of outliers rather than a different random draw. The above-max 0.1% and 1% files are unchanged from before the 5% level was added; its extra outliers come from a separate draw. The script stops without writing a file if it would contain a repeated key, and skips files that already exist; delete a file to make it again.

In `outliers` mode, the B+Tree uses one setting per dataset and workload for all its outlier copies: the setting with the best median speed across the `tune` runs of the dataset and all its copies. The B+Tree only compares keys, so outliers should not change its best setting, and each `tune` run is a single 5 s run that a brief slowdown of the PC can spoil. Pooling them keeps any of that noise out of the comparison between levels. `summary` counts only B+Tree runs that used the pooled setting.

## Results

### Baseline

Expected values are from the paper. "Up to" means the best case across its four datasets. Actual values are medians of three runs on core 18 (32 MB L3 cache) of a Ryzen 9 9950X3D, from `results/2026-11-27_18-19-08`. ALEX keeps its default settings, as in the authors' benchmark. Brackets show ALEX vs B+Tree. Our index sizes are per key, since the two indexes can finish with different numbers of keys.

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

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="charts/baseline_dark.svg">
  <img alt="Column chart of ALEX's speed divided by the B+Tree's on longitudes, longlat, lognormal and YCSB for the three workloads; ALEX is 1.7 to 3.8 times faster, below the paper's best case of 4.1 times" src="charts/baseline_light.svg">
</picture>

ALEX was faster and had a smaller index in every test, on all four of the paper's datasets, so the paper's main result holds. It was 1.7 to 3.8 times faster. On YCSB, its index was up to about 3,500 times smaller, which matches the paper's "up to 2000×". The paper's large size savings therefore come from YCSB, a dataset whose keys are spread so evenly that ALEX needs only 260 data nodes for 100M keys. Longlat was the hardest dataset for ALEX: it built the most data nodes, guessed the fewest positions exactly and had the smallest lead in every workload. Across the four datasets, the harder the data was to learn, the smaller ALEX's lead over the B+Tree, which is the pattern our outlier experiment tests. Counting the stored data as well as the index, ALEX still used 25–34% more memory than the B+Tree on read-only.

The PC slowed down during parts of this session, so speeds varied by up to 30% between repeats. Each ALEX run is followed straight away by its B+Tree run, so both slowed together and the speed-up within each repeat varied far less: within 5% in 9 of the 12 tests, and up to 17% in longitudes write-heavy, lognormal read-heavy and lognormal write-heavy. Treat the exact Mops/s values with care, and the speed-ups as reliable to about one decimal place.

ALEX's structure after loading does not depend on the CPU. It built more data nodes than the paper (14,221 vs 4,450 on longitudes, 1,357 vs 757 on lognormal), and lognormal's depth differs from the paper's (1.46 vs 1.80). The smaller longitudes dataset (200M keys vs 1B) is the most likely reason for the gap on longitudes.

### Outliers

Medians of three runs on core 18 of the same Ryzen 9 9950X3D, from `results/2026-11-30_21-59-16_outliers`. Pooled tuning picked 512 B pages with linear search for every dataset and workload, so the B+Tree is the same in every test. The three repeats of each test agreed to within 4%, except one B+Tree run slowed by the PC (longitudes in range 5% write-heavy, repeat 3), which the median leaves out. The table shows ALEX's speed divided by the B+Tree's.

| ALEX ÷ B+Tree | No outliers | Above max 0.1% / 1% / 5% | In range 0.1% / 1% / 5% |
|---|---|---|---|
| Longitudes, read-only | 3.19× | 2.99× / 3.02× / 2.94× | 3.17× / 2.98× / 2.65× |
| Longitudes, read-heavy | 3.60× | 3.53× / 3.53× / 3.51× | 3.64× / 3.46× / 3.01× |
| Longitudes, write-heavy | 2.91× | 2.73× / 2.76× / 2.70× | 2.89× / 2.76× / 2.40× |
| Lognormal, read-only | 3.08× | 3.01× / 3.05× / 2.94× | 3.12× / 2.94× / 2.57× |
| Lognormal, read-heavy | 3.88× | 3.87× / 3.84× / 3.74× | 3.84× / 3.70× / 3.25× |
| Lognormal, write-heavy | 3.73× | 3.78× / 3.73× / 3.63× | 3.71× / 3.52× / 2.90× |

| ALEX after bulk load (read-only) | No outliers | Above max 5% | In range 5% |
|---|---|---|---|
| Longitudes: data nodes, average depth | 14,221, 1.00 | 7,087, 1.17 | 14,955, 1.00 |
| Longitudes: keys predicted within 8 positions | 98% | 97% | 85% |
| Lognormal: data nodes, average depth | 1,357, 1.46 | 2,564, 1.94 | 2,232, 1.47 |
| Lognormal: keys predicted within 8 positions | 100% | 100% | 87% |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="charts/outliers_dark.svg">
  <img alt="Six line charts, one per dataset and workload, of how ALEX's lead over the B+Tree changes at 0.1%, 1% and 5% outliers; in-range outliers cut it by 16 to 22% at 5%, above-max outliers by 3 to 8%" src="charts/outliers_light.svg">
</picture>

In-range outliers shrink ALEX's lead, and more of them shrink it more. At 0.1% they made no difference, at 1% ALEX was about 5% slower, and at 5% it was 17–23% slower. The B+Tree's speed stayed within 2% throughout, so ALEX's lead fell by 16–22% at 5%. The pattern is the same on both datasets and all three workloads, which supports our hypothesis, although ALEX was still 2.4–3.3 times faster than the B+Tree. The clusters make ALEX's position guesses worse (85–87% within 8 positions instead of 98–100%) without much change to its structure, so its models simply fit the data less well.

Above-max outliers barely mattered. On longitudes, ALEX's lead fell by 5–8% in read-only and write-heavy and 2–3% in read-heavy as soon as there were any, changing little from 0.1% to 5%. On lognormal, it fell by only 3–4%, and only at 5%. ALEX moves these outliers into nodes of their own, adding a level for some keys, and its guesses for the normal keys stay as accurate as before. Their main cost is size: on longitudes, ALEX's index grew from 5.4 to 17.5 MiB in read-heavy and write-heavy runs, because inserting keys beyond the bulk-loaded range made ALEX enlarge its root from 4 to 16 MiB. In-range outliers did not grow the index.

Lognormal's in-range clusters are less dense than longitudes' (about 20 vs 100 times the usual number of keys in that spot, because lognormal keys are whole numbers), yet the effect was about the same, so the number of outliers seems to matter more than how tightly they are packed. In lognormal above-max 1% write-heavy, ALEX ended up with a new root of 2 children above its old one; the depth figures for that case probably miss this extra level, though its speed was not affected.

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
- [x] Decide the number and placement of outliers, and confirm the dataset sizes
- [x] Script to create copies of longitudes and lognormal with increasing amounts of outliers (`make_outliers.py`)
- [x] Run ALEX and the B+Tree on the regular and outlier datasets, using the same machine and core
- [x] Analyse how ALEX's speed changes as outliers increase, and whether its lead over the B+Tree shrinks (our hypothesis)
- [ ] Make charts, then write the report and presentation

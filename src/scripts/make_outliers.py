import numpy as np

rng = np.random.default_rng(42)
SETS = {"longitudes": ("<f8", 200_000_000), "lognormal": ("<i8", 190_000_000)}

for name, (dtype, n) in SETS.items():
    keys = np.fromfile(f"data/{name}.bin", dtype=dtype, count=n)
    lo, hi = float(keys.min()), float(keys.max())
    span = hi - lo
    for frac, tag in [(0.001, "0.1"), (0.01, "1")]:
        m = int(n * frac)
        k = keys.copy()
        pos = rng.choice(n, size=m, replace=False)
        vals = np.linspace(hi + span * 100 / m, hi + span * 100, m)
        if dtype == "<i8":
            vals = np.round(vals).astype(np.int64)
        vals = vals.astype(dtype)
        rng.shuffle(vals)
        k[pos] = vals
        k.tofile(f"data/{name}_o{tag}.bin")
        print(f"{name}_o{tag}: {len(k):,} keys, {m:,} outliers, "
              f"min {k.min()}, max {k.max()}, above old max {(k > hi).sum():,}, "
              f"unique {len(np.unique(k)) == len(k)}")
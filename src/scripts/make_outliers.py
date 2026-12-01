from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
# name: (dtype, keys, seed)
SETS = {"longitudes": ("<f8", 200_000_000, 1), "lognormal": ("<i8", 190_000_000, 2)}
LEVELS = [(0.001, "0.1"), (0.01, "1"), (0.05, "5")]
CLUSTER = 100  # keys per in-range cluster


def above_max(keys, dtype, seed, m):
    """m outliers above the largest key, a log-uniform 0.001x-100x the key range past it.

    The first 1% come from the original draw, so the 0.1% and 1% files made before the 5% level
    existed are unchanged; the rest come from a second stream, at positions not already used."""
    n = len(keys)
    lo, hi = float(keys.min()), float(keys.max())
    span = hi - lo
    rng = np.random.default_rng(seed)
    m1 = min(m, int(n * 0.01))
    pos = rng.choice(n, size=int(n * 0.01), replace=False)[:m1]
    vals = hi + span * 10 ** rng.uniform(-3, 2, int(n * 0.01))[:m1]
    def draw(rng, size):
        v = hi + span * 10 ** rng.uniform(-3, 2, size)
        return (np.round(v).astype(np.int64) if dtype == "<i8" else v).astype(dtype)

    vals = (np.round(vals).astype(np.int64) if dtype == "<i8" else vals).astype(dtype)
    if m > m1:
        rng = np.random.default_rng([seed, 5])
        extra = m - m1
        more = rng.choice(n, size=int(extra * 1.1), replace=False)
        more = more[~np.isin(more, pos)][:extra]
        assert len(more) == extra
        pos = np.concatenate([pos, more])
        vals = np.concatenate([vals, draw(rng, extra)])
        # Rounded integers can repeat; redraw the later copy, which is always past the first 1%.
        while True:
            _, first = np.unique(vals, return_index=True)
            repeats = np.setdiff1d(np.arange(len(vals)), first)
            if not len(repeats):
                break
            assert repeats.min() >= m1
            vals[repeats] = draw(rng, len(repeats))
    return pos, vals


def fill_gap(s, r, dtype):
    """CLUSTER new keys squeezed in after sorted key s[r], or None if they don't fit.

    Doubles spread evenly across the gap to the next key. Integers fill the free values of that
    gap evenly, then carry on into the following gaps until the cluster is full. Returns the values
    and the index of the first gap not used."""
    if dtype == "<f8":
        a, b = s[r], s[r + 1]
        v = a + (b - a) * np.arange(1, CLUSTER + 1) / (CLUSTER + 1)
        if v[0] > a and v[-1] < b and (np.diff(v) > 0).all():
            return v, r + 1
        return None
    window = s[r:r + 4097].astype(np.int64)
    free = np.diff(window) - 1
    cum = np.cumsum(free)
    last = int(np.searchsorted(cum, CLUSTER))
    if last >= len(free):
        return None
    out, left = [], CLUSTER
    for j in range(last + 1):
        k = int(min(free[j], left))
        if k:
            out.append(window[j] + 1 + (np.arange(k) * free[j]) // k)
            left -= k
    return np.concatenate(out), r + last + 1


def in_range(keys, dtype, seed, m):
    """m outliers in clusters of CLUSTER keys, each squeezed in next to a random existing key, so
    the clusters follow the data's own density and sit among the normal keys."""
    n = len(keys)
    assert m % CLUSTER == 0
    rng = np.random.default_rng([seed, 1])
    pos = rng.choice(n, size=m, replace=False)
    s = np.sort(keys)
    used = np.zeros(n, dtype=bool)  # gaps that already hold a cluster
    clusters, rejected = [], 0
    while len(clusters) < m // CLUSTER:
        r = int(rng.integers(0, n - 1))
        got = fill_gap(s, r, dtype)
        if got is None or used[r:got[1]].any():
            rejected += 1
            continue
        used[r:got[1]] = True
        clusters.append(got[0])
    print(f"  {m // CLUSTER:,} clusters, {rejected:,} spots skipped as too full or taken", flush=True)
    return pos, np.concatenate(clusters).astype(dtype)


KINDS = {"o": above_max, "i": in_range}  # file suffix: _o<level> above max, _i<level> in range


def main():
    for name, (dtype, n, seed) in SETS.items():
        keys = None
        for kind, make in KINDS.items():
            paths = {tag: DATA / f"{name}_{kind}{tag}.bin" for _, tag in LEVELS}
            if all(p.exists() for p in paths.values()):
                print(f"{name}_{kind}: outlier files exist, skipping", flush=True)
                continue
            if keys is None:
                keys = np.fromfile(DATA / f"{name}.bin", dtype=dtype, count=n)
            hi = keys.max()
            # Draw once for the largest level; smaller levels use the first part of the same draw,
            # so each level's outliers are a subset of the next level's.
            print(f"{name}_{kind}: drawing outliers", flush=True)
            pos, vals = make(keys, dtype, seed, int(n * max(frac for frac, _ in LEVELS)))
            for frac, tag in LEVELS:
                path = paths[tag]
                if path.exists():
                    print(f"{path.name}: exists, skipping", flush=True)
                    continue
                m = int(n * frac)
                k = keys.copy()
                k[pos[:m]] = vals[:m]
                unique = len(np.unique(k))
                if unique != n:
                    raise SystemExit(f"{path.name}: {n - unique:,} duplicate keys, not written")
                tmp = path.with_suffix(".part")
                k.tofile(tmp)
                tmp.replace(path)
                print(f"{path.name}: {n:,} keys, {m:,} outliers, min {k.min()}, max {k.max()}, "
                      f"above old max {(k > hi).sum():,}", flush=True)
                del k


if __name__ == "__main__":
    main()

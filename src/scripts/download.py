import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DATASETS = {
    "longitudes": ("1zc90sD6Pze8UM_XYDmNjzPLqmKly8jKl", 200_000_000),
    "longlat": ("1mH-y_PcLQ6p8kgAz9SB7ME4KeYAfRfmR", 200_000_000),
    "lognormal": ("1y-UBf8CuuFgAZkUg_2b_G8zh4iF_N-mq", 190_000_000),
    "ycsb": ("1Q89-v4FJLEwIKL3YY3oCeOEs0VUuv5bD", 200_000_000),
}


def download(name):
    file_id, keys = DATASETS[name]
    out = ROOT / "data" / f"{name}.bin"
    expected = keys * 8
    if out.exists() and out.stat().st_size == expected:
        print(f"{name}: ok", flush=True)
        return
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".part")
    query = urllib.parse.urlencode({"id": file_id, "export": "download", "confirm": "t"})
    url = f"https://drive.usercontent.google.com/download?{query}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request) as response, open(tmp, "wb") as f:
        if "text/html" in response.headers.get("Content-Type", ""):
            raise RuntimeError(f"{name}: Google Drive returned a web page instead of the file")
        while chunk := response.read(1 << 22):
            f.write(chunk)
    size = tmp.stat().st_size
    if size != expected:
        raise RuntimeError(f"{name}: expected {expected} bytes, got {size}")
    tmp.replace(out)
    print(f"{name}: ok", flush=True)


if __name__ == "__main__":
    for name in sys.argv[1:] or DATASETS:
        download(name)

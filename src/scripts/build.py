import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"


def main():
    BUILD.mkdir(exist_ok=True)
    wrappers = {}
    for tool in ("c++", "ar", "ranlib"):
        name = "zig-" + tool.replace("+", "x")
        if os.name == "nt":
            path = BUILD / f"{name}.bat"
            path.write_text(f'@"{sys.executable}" -m ziglang {tool} %*\n')
        else:
            path = BUILD / name
            path.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m ziglang {tool} "$@"\n')
            path.chmod(0o755)
        wrappers[tool] = path.as_posix()
    cmake = [sys.executable, "-m", "cmake"]
    ninja = Path(sys.executable).with_name("ninja.exe" if os.name == "nt" else "ninja")
    subprocess.check_call(cmake + [
        "-S", str(ROOT), "-B", str(BUILD), "-G", "Ninja",
        f"-DCMAKE_MAKE_PROGRAM={ninja.as_posix()}",
        f"-DCMAKE_CXX_COMPILER={wrappers['c++']}",
        f"-DCMAKE_AR={wrappers['ar']}",
        f"-DCMAKE_RANLIB={wrappers['ranlib']}",
        "-DCMAKE_BUILD_TYPE=Release",
    ])
    subprocess.check_call(cmake + ["--build", str(BUILD)])


if __name__ == "__main__":
    main()

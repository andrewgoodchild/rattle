#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compiles some of our tests with the compiler that build.py builds, and runs them."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent / "tests"
# Each program's exit status, and what it prints.
PROGRAMS = {
    TESTS / "casts/src/rust.rs": (55, ""),
    TESTS / "trait_objects/src/main.rt": (42, ""),
    TESTS / "remainder/src/main.rt": (55, ""),
    TESTS / "cold_paths/src/main.rt": (77, ""),
    HERE / "strlen.rt": (0, "4 7\n"),
}


def compile_to(output, source):
    return sp.run([sys.executable, "-B", HERE / "compile.py", output, f"app={source},core,os,std", "-j", "3"],
                  capture_output=True, text=True)


def check(source, folder):
    output = folder / f"{source.parent.parent.name}-{source.stem}"
    compiled = compile_to(output, source)
    if compiled.returncode:
        return f"{source} doesn't compile:\n{compiled.stdout}{compiled.stderr}"
    run = sp.run([output], capture_output=True, text=True, timeout=120)
    wanted = PROGRAMS[source]
    if (run.returncode, run.stdout) != wanted:
        return f"{source}: exit {run.returncode}, {run.stdout!r}, not {wanted}. {run.stderr}"
    print(f"{source.relative_to(HERE.parent)} OK", flush=True)
    return None


def check_refused(folder):
    compiled = compile_to(folder / "callback", HERE / "callback.rt")
    if compiled.returncode == 0 or "can't be called from C yet" not in compiled.stderr:
        return f"callback.rt isn't refused: {compiled.stdout}{compiled.stderr}"
    print("callback.rt is refused OK", flush=True)
    return None


def main():
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(6) as pool:
        folder = Path(folder)
        checks = [pool.submit(check, source, folder) for source in PROGRAMS] + [pool.submit(check_refused, folder)]
        failures = [it.result() for it in checks]
    if any(failures):
        sys.exit("\n".join(it for it in failures if it))


if __name__ == "__main__":
    main()

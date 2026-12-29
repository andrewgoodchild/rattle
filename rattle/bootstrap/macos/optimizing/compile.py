#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compiles a program for macOS with roscopeco's compiler, which build.py builds: always unproved, and at -O3.

    compile.py OUTPUT NAME=ROOT[,CRATE...]... [--image DYLIB]

The last crate is the program. Each names the crates that it uses, among those before it and the standard library's.
Without --image, foreign functions are those of macOS's own library."""
from pathlib import Path
import argparse
import os
import re
import shutil
import subprocess as sp
import sys
import tempfile

from build import BUILD, build_with_theirs, listed_crates, LIBRARY


def with_target(root, to):
    """Copies a crate's folder, as links, with a root that says the crate is for macOS."""
    shutil.copytree(root.parent, to, copy_function=lambda a, b: os.symlink(os.path.realpath(a), b))
    text = root.read_text()
    new = re.sub(r'#!\[targets\((?![^)]*"aarch64-macos")([^)]*?),?\s*\)\]', r'#![targets(\1, "aarch64-macos")]', text)
    (to / root.name).unlink()
    (to / root.name).write_text(new)
    return to / root.name


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("crates", nargs="+")
    parser.add_argument("--image", type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    compiler = BUILD / "rattle"
    if not compiler.exists():
        sys.exit("Run build.py first.")
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)

        def image():
            if args.image is not None:
                return args.image.resolve()
            # The compiler wants a file, and macOS's library has none. What it reads there is the library's name, which
            # the linker gives to no other.
            system = folder / "libsystem.dylib"
            sp.run(["clang", "-dynamiclib", "-Wl,-reexport-lSystem", "-x", "c", "/dev/null", "-o", system], check=True)
            sp.run(["install_name_tool", "-id", "/usr/lib/libSystem.B.dylib", system], check=True, stderr=sp.DEVNULL)
            return system

        library = LIBRARY.split(",")
        crates = {name: it for name, it in listed_crates().items() if name in library}
        for crate in args.crates:
            name, rest = crate.split("=", 1)
            root, *below = rest.split(",")
            crates[name] = [with_target(Path(root).resolve(), folder / "crates" / name), *below]
        built = build_with_theirs(compiler, crates, name, folder / "out", args.jobs, image)
        new = args.output.with_name(args.output.name + ".new")
        shutil.copy2(built, new)
        new.replace(args.output)


if __name__ == "__main__":
    main()

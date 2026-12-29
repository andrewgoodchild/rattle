#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Builds roscopeco's ARM64 compiler for macOS beside ours, as build/optimizing/rattle. See README.md.

Our compiler builds it first. Then it builds itself twice, and is only installed if both builds are the same."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import filecmp
import os
import platform
import shutil
import subprocess as sp
import sys
import time

REPOSITORY = "https://github.com/roscopeco/rattle"
COMMIT = "91f9b1f196944b2a6e03cf01207ae0ad42806caa"
REPO = Path(__file__).resolve().parents[4]
BUILD = REPO / "build/optimizing"
SOURCE = BUILD / "source"
LIBRARY = "core,os,access,heap,global,alloc,std"
FACADE = "libantt_facade.dylib"
# Their optimizing generator is only for `build`, which can't call foreign code. The other steps take a much slower one,
# whose code is proved, since they could be part of a proof. Here they never are: `link` always says `--unproved`.
CONFIG = "rattle/compiler/cli/rattle/src/config.rt"
OLD_RULE = "if let Step::Build = arguments.step {"
NEW_RULE = "if matches!(arguments.step, Step::Build) || (matches!(arguments.step, Step::Object) && arguments.is_whole_program) {"
ALL_TARGETS, FIRST_TARGETS = '#![targets("x86_64-linux", "aarch64-macos")]', '#![targets("x86_64-linux")]'


def fetch():
    """Their sources, without the parts of AnTT and of the x86 model, which this build doesn't read."""
    def git(*args):
        sp.run(["git", "-C", SOURCE, *args], check=True)
    if not (SOURCE / ".git").exists():
        SOURCE.mkdir(parents=True, exist_ok=True)
        git("init", "-q")
        git("remote", "add", "origin", REPOSITORY)
        git("sparse-checkout", "set", "--no-cone", "/port-macos/", "/rattle/")
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", COMMIT)
    git("checkout", "-q", "--force", "--detach", COMMIT)
    config = SOURCE / "rattle/compiler/backend/arm64/over" / CONFIG.removeprefix("rattle/")
    text = config.read_text()
    if text.count(OLD_RULE) != 1:
        sys.exit(f"{config} isn't as expected.")
    config.write_text(text.replace(OLD_RULE, NEW_RULE))


def without_repeats(text):
    """Leaves out an `#[inline]` that a function has twice, which our compiler refuses."""
    lines, has_inline = [], False
    for line in text.split("\n"):
        it = line.strip()
        if it.startswith("#[inline"):
            if has_inline:
                continue
            has_inline = True
        elif not it.startswith(("#[", "//")):
            has_inline = False
        lines.append(line)
    return "\n".join(lines)


def first_tree(tree):
    """A copy of the links to their sources that our compiler can build: with our library, which runs on our runtime,
    and without the name of a target that our compiler doesn't know."""
    to = BUILD / "first-tree"
    shutil.rmtree(to, ignore_errors=True)
    shutil.copytree(tree, to, symlinks=True)
    shutil.rmtree(to / "library")
    (to / "library").symlink_to(REPO / "rattle/library")
    for folder in ("compiler", "build"):
        for path in (to / folder).rglob("*.rt"):
            old = path.read_text()
            new = without_repeats(old).replace(ALL_TARGETS, FIRST_TARGETS)
            if new != old:
                path.unlink()
                path.write_text(new)
    return to


def listed_crates():
    """Each crate of their compiler: its root and those that it uses."""
    return {line.split()[0]: line.split()[1:] for line in open(SOURCE / "port-macos/seed/crates.txt")}


def in_order(crates, main):
    """What a crate rests on, each after what it uses itself, and then the crate."""
    order = []

    def visit(name):
        if name not in order:
            for below in crates[name][1:]:
                visit(below)
            order.append(name)
    visit(main)
    return order


class Builder:
    def __init__(self, compiler, tree, crates, main, out, jobs):
        self.compiler, self.tree, self.crates, self.main, self.out = compiler, tree, crates, main, out
        self.jobs, self.order = jobs, in_order(crates, main)
        out.mkdir(parents=True)

    def run(self, step, name, output, *options):
        result = sp.run([self.compiler, step, "--library-crates", LIBRARY, "--crate-name", name,
                         "--output", self.out / output, *options], cwd=self.tree, capture_output=True, text=True)
        errors = "\n".join(line for line in result.stderr.splitlines() if not line.startswith("note: "))
        return result.returncode, errors

    def must_run(self, step, name, *rest):
        status, errors = self.run(step, name, *rest)
        if status:
            sys.exit(f"{step} of {name} failed:\n{errors[-3000:]}")

    def bodies(self, step, *options):
        """Compiles each crate's source to MIR, as soon as the interfaces of those below are there."""
        done = {}

        def of_crate(name, step, extension):
            root, *below = self.crates[name]
            for it in below:
                for before in done[it]:
                    before.result()
            self.must_run(step, name, f"{name}.{extension}", *options, *(word for it in below for word in (
                "--interface", self.out / f"{it}.interface", "--codegen-interface", self.out / f"{it}.rtc")), root)

        with ThreadPoolExecutor(self.jobs) as pool:
            # What a crate rests on is before it, so a step never waits for one that has no thread.
            bodies = []
            for name in self.order:
                done[name] = [pool.submit(of_crate, name, "interface", "interface"),
                              pool.submit(of_crate, name, "codegen-interface", "rtc")]
                bodies.append(pool.submit(of_crate, name, step, "mir"))
            for it in bodies:
                it.result()
        return [self.out / f"{name}.mir" for name in self.order]


def build_first(compiler, tree, out, jobs):
    """Builds their compiler with ours."""
    builder = Builder(compiler, tree, listed_crates(), "rattle", out, jobs)
    builder.must_run("arm64-link", "rattle", "rattle", "--unproved", "--target", "arm64-macos",
                     "--image", f"@loader_path/{FACADE}", *builder.bodies("mir"))
    return out / "rattle"


def build_with_theirs(compiler, crates, main, out, jobs, image):
    """Builds a program with their compiler, all of it optimized together. `image` gives the library that has the
    foreign functions, and is only called for a program that has some."""
    builder = Builder(compiler, SOURCE / "port-macos/build/arm64/rattle", crates, main, out, jobs)
    target = ["--target", "aarch64-macos"]
    *below, own = builder.bodies("bodies", *target)
    builder.must_run("object", main, f"{main}.object", *target, "-O3", "--whole-program", "--threads", str(jobs), own, *below)
    link = [*target, "--unproved", out / f"{main}.object"]
    status, errors = builder.run("link", main, main, *link)
    if status and "so it needs an `--image`" in errors:
        builder.must_run("link", main, main, *link, "--image", image())
    elif status:
        sys.exit(errors)
    (out / main).chmod(0o755)
    return out / main


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--compiler", type=Path, default=REPO / "build/rattle", help="ours, with its library beside it")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        sys.exit("This compiler only runs on Apple Silicon.")
    compiler = args.compiler.resolve()
    facade = compiler.parent / FACADE
    for it in (compiler, facade):
        if not it.exists():
            sys.exit(f"{it} is missing: build or unpack our compiler first.")
    began = time.monotonic()

    def say(what):
        print(f"[{time.monotonic() - began:4.0f} s] {what}", flush=True)

    say(f"fetching {REPOSITORY} at {COMMIT[:9]}")
    fetch()
    sp.run([sys.executable, "-B", SOURCE / "rattle/compiler/backend/arm64/layer.py"], check=True, stdout=sp.DEVNULL)
    stages = BUILD / "stages"
    shutil.rmtree(stages, ignore_errors=True)
    say("building it with our compiler")
    first = build_first(compiler, first_tree(SOURCE / "port-macos/build/arm64/rattle"), stages / "1", args.jobs)

    def again(compiler, stage):
        shutil.copy2(facade, compiler.parent / FACADE)
        return build_with_theirs(compiler, listed_crates(), "rattle", stages / stage, args.jobs, lambda: facade)
    say("building it with itself")
    second = again(first, "2")
    say("and again")
    third = again(second, "3")
    if not filecmp.cmp(second, third, shallow=False):
        sys.exit("The compiler doesn't build itself the same way twice, so it isn't installed.")
    for it in (third, facade):
        # A new file, since macOS remembers the signature of one that it has run.
        new = BUILD / f"{it.name}.new"
        shutil.copy2(it, new)
        new.replace(BUILD / it.name)
    shutil.rmtree(stages)
    shutil.rmtree(BUILD / "first-tree")
    say(f"installed {BUILD / 'rattle'}, which builds itself byte for byte")


if __name__ == "__main__":
    main()

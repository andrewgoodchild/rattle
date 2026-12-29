# A second, optional compiler for macOS

[`roscopeco/rattle`](https://github.com/roscopeco/rattle) ports Anthropic's whole optimizing generator to ARM64. Its programs are often faster than those of our compiler, and it compiles them in less time. But it can't build everything that ours can. This folder builds it as a program of its own, `build/optimizing/rattle`. Our compiler, `build/rattle`, stays as it is, and nothing else here uses the second one.

```sh
rattle/bootstrap/macos/optimizing/build.py
rattle/bootstrap/macos/optimizing/check.py
rattle/bootstrap/macos/optimizing/compile.py OUTPUT text=text/src/lib.rs,core,std app=app/src/main.rs,core,std,text
```

`build.py` needs our compiler in `build/`, and Xcode's command line tools. It fetches one commit of roscopeco's repository, which it names, and has our compiler build that. The result then builds itself twice, and is installed only if both builds are the same. The build changes one line of theirs, which gives programs with foreign functions the fast generator too: see `NEW_RULE` in [`build.py`](build.py).

`compile.py` always builds at `-O3`, and checks no proof.

## Why it isn't a `--target`

It isn't a part that a compiler can have beside ours. It is Anthropic's compiler with some files swapped, so that what encodes x86 instructions writes ARM64 ones, and with a standard library that calls macOS directly. To merge it, the root of nearly every crate of the compiler would have to name a target that our compiler and `xymoxy/rattle`'s releases refuse, so they couldn't build our compiler any more.

## What it can't do

- **C can't call its programs.** So it builds no libraries for C, and no program that gives C a callback. It says so when it compiles one.
- **It only writes for macOS,** and not for ARM64 Linux.
- **Its `-O3` code isn't proved,** and neither is ours. Its slower generator's code has a proof, which its [README](https://github.com/roscopeco/rattle/blob/91f9b1f196944b2a6e03cf01207ae0ad42806caa/rattle/compiler/backend/arm64/README.md) describes. `compile.py` doesn't use that.
- **It has no `std::os::linux`.**

In a `.rt` file, a cast with `as` that doesn't fit, such as `-5i32 as u64`, can give something else than with ours. Neither promises anything there: that it fits is for a proof to show. In a `.rs` file it wraps, as in Rust.

It has none of this fork's changes, since those are to the generator that it doesn't use.

It is under the Apache License 2.0, as Rattle is.

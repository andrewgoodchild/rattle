# What this fork changes

This is an unofficial fork. It is not affiliated with Anthropic or endorsed by them.

| Repository | What it is |
|---|---|
| [`anthropics/rattle`](https://github.com/anthropics/rattle) | The original: the Rattle language, AnTT and the x86 model, by Anthropic |
| [`xymoxy/rattle`](https://github.com/xymoxy/rattle) | A fork of that, which adds the ARM64 port for macOS, Linux and Android |
| This repository | A fork of `xymoxy/rattle`, which changes the ARM64 port as listed below |

## Changes to `xymoxy/rattle`

These are on top of its commit [`a841c50c1`](https://github.com/xymoxy/rattle/commit/a841c50c11ee0b7308b79d8dcfe4cc46de33b1bd) of 2026-12-22.

**Code generation, for macOS and ARM64 Linux at both levels**

- Locals get registers over a whole function, including parts of pairs, and in frames of up to 256 KiB ([`settle.rt`](rattle/compiler/backend/arm64/src/buf/tidy/settle.rt)).
- Copies, constants and stores that nothing needs are dropped. Dividing or multiplying by a power of two is a shift ([`tidy.rt`](rattle/compiler/backend/arm64/src/buf/tidy.rt)).
- Loops test at the bottom, and jumps past a test whose outcome is known go straight on ([`route.rt`](rattle/compiler/backend/arm64/src/buf/tidy/route.rt)).
- `rattle build` runs these passes on several threads. The output doesn't depend on how many.

Anthropic's [ray tracer](rattle/examples/ray_tracer/README.md) at `-O3` takes 8 to 10% less processor time with these changes, its executable is 1.6 MB and not 2.3 MB, and its images are the same byte for byte. This compares two scenes on one Apple Silicon Mac with a compiler from just before the changes.

**macOS**

- The stack of a thread is freed when the thread ends. Before, it stayed mapped.
- Programs and libraries have the names of their functions, for profilers and debuggers. `strip` removes them.

**C libraries**

- `--crate-type cdylib` gets the `-O3` MIR passes. `staticlib` still doesn't.
- `extern "C" fn` pointers work in both directions: Rattle code can call one that C gave it, and a pointer to one of C's own functions, such as `strlen`, can be called, kept or passed on. Before, neither compiled. An enum without fields goes to and from C as a number. The tests and the way C sees these enums are from [`disturbing/rattled`](https://github.com/disturbing/rattled) (commit `7ee74ad2d`).

**A second compiler**

- [`optimizing`](rattle/bootstrap/macos/optimizing/README.md) builds the ARM64 compiler of [`roscopeco/rattle`](https://github.com/roscopeco/rattle) beside ours, if you ask for it. Its programs are often faster, but C can't call them. Ours stays the default and doesn't depend on it.

**Tests**

- [`arm64_fuzz`](rattle/bootstrap/macos/tests/arm64_fuzz/run_tests.py) compares random programs with an interpreter, and runs in CI.
- [`c_pointers`](rattle/bootstrap/macos/tests/c_pointers/src/main.rt) checks function pointers against code from a C compiler.
- [`cold_paths`](rattle/bootstrap/macos/tests/cold_paths/src/main.rt) is a regression test for the new passes.

The language, its logic and library, AnTT, the x86-64 backend and the x86 model are as in `xymoxy/rattle`.

## What is proved and tested

Nothing that this fork adds is proved. AnTT's proofs cover a program down to its MIR, and all ARM64 code after that is only tested. On macOS, the compiler rebuilds itself byte for byte with these changes, and the tests pass. The ARM64 Linux tests pass too: in CI, and those for function pointers in Docker on a Mac. Nothing has been run on Android.

Two cases don't work when C calls a Rattle function. They didn't in `xymoxy/rattle` either:

- On any thread but the main one, the function uses the main thread's `thread_local!` values. The heap has some of these, so a function that allocates can crash the program there.
- The function needs a stack with well over 384 KiB left. On a smaller one it can crash.

## License

All of it is under the [Apache License 2.0](LICENSE), as the original is. The files that this fork modified say so at their top.

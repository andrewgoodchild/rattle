# Working with this repository

Rattle is a Rust-like language whose contracts and proofs are written in AnTT, a proof assistant. Neither is Rust, Lean or Agda, so read the matching skill before you write any.

| To write | Read |
|---|---|
| Rattle code, contracts or proofs (`.rt` files, `specs/`, `proofs/`) | [skills/rattle/SKILL.md](skills/rattle/SKILL.md), then the one below |
| AnTT definitions or proofs (`.antt` files) | [skills/antt/SKILL.md](skills/antt/SKILL.md) |

This is a fork, whose changes are in [CHANGES.md](CHANGES.md).

You need a compiler first. Don't start a build from source before you have looked for one, since that takes hours.

- **On Apple Silicon**, it is `build/rattle`, with `build/libantt_facade.dylib` beside it. If they are missing, unpack a [release of `xymoxy/rattle`](https://github.com/xymoxy/rattle/releases) into `build/`. That compiler doesn't have this fork's changes: [`rebuild_local.py`](rattle/bootstrap/macos/README.md#optimized-builds) builds one that does, in about 10 minutes.
- **On x86-64 Linux**, it is `rattle/build/rattle`, which has to be [built from source](rattle/README.md#building-from-source).

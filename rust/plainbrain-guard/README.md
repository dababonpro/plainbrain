# Optional Rust inbox guard

Plainbrain’s default hooks use Python (`inbox_guard.py` / `plainbrain-guard`). That is enough for everyone: `hooks install` always points at the Python entry, so a missing binary never breaks protection.

This crate is an **optional** faster PreToolUse implementation of the same rules (deny edits to `INBOX.md`, ask before direct `REGISTRY.md` edits). Use it only if you want less hook latency and are willing to build a native binary yourself. We do not ship prebuilt binaries in the package.

## When it helps

Every agent file/shell tool call that hits the inbox guard pays Python process startup. A release build of this binary cuts that cost on the same machine. It does not change what is allowed or denied.

## Requirements

- [Rust](https://rustup.rs/) (stable)
- On Windows, an MSVC toolchain (Visual Studio Build Tools) for `x86_64-pc-windows-msvc`, or use your host default target on macOS/Linux

## Build

From this directory (`rust/plainbrain-guard`):

**Windows (MSVC):**

```bat
call "C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
set PATH=%USERPROFILE%\.cargo\bin;%PATH%
rustup run stable-x86_64-pc-windows-msvc cargo build --release --target x86_64-pc-windows-msvc
python copy_bins.py
```

**macOS / Linux:**

```bash
cargo build --release
python3 copy_bins.py
```

`copy_bins.py` copies the release binary into `bin/` (`plainbrain_guard` or `plainbrain_guard.exe`). That folder is gitignored.

## How the hook picks it up

Keep hooks on the Python entry (what `plainbrain hooks install` writes). When `inbox_guard` runs, it looks for `rust/plainbrain-guard/bin/plainbrain_guard` (or `.exe`) next to this checkout.

| `PLAINBRAIN_HOOKS_IMPL` | Behavior |
|---|---|
| unset / `auto` | Use the binary if present, else Python |
| `rust` | Prefer the binary; fall back to Python if missing |
| `python` | Always Python |

Do not point your agent hook JSON at the raw `.exe` alone: if you move or rebuild and the path breaks, the hook fails closed. The Python entry keeps a fallback.

## Time your hook first

Before you build anything, find out whether startup is your cost. This needs only Python:

```bash
python rust/plainbrain-guard/time_hook.py
```

It starts an empty Python program and the Python guard as new programs, 30 times each, and prints the medians. If the empty program takes most of the guard's time, the wait is Python starting up, and a native build is what removes it. Once the binary is in `bin/`, the same command times it too. Add `--hook "your command"` to time any other command hook the same way.

The request it sends is a harmless `echo hello`; nothing is written. The numbers are for your machine at that moment.

## Check it

With the binary in `bin/`:

```bash
python rust/plainbrain-guard/tests/parity_review_cases.py
```

Or force Python only:

```bash
set PLAINBRAIN_HOOKS_IMPL=python
```

## Notes

The binary accepts the same stdin JSON as the Python hook. This guide covers the cold path (one process per hook call), which matches a normal agent hook install.

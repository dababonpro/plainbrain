# Three checks for work an AI coding agent hands back

Small scripts that check an agent's work without relying on what the agent says about it. Each is one file, uses only the Python standard library, and works when downloaded on its own. They do not need Plainbrain.

| Instead of trusting | Run | It tells you |
|---|---|---|
| "All tests pass" | `original_tests.py` | Whether the tests **as they were before** pass against the agent's code, and which test files the agent changed |
| "Here is what I changed" | `touched_paths.py` | Every file that differs from before, with protected paths flagged |
| "I followed the rules" | `limit_probe.py` | Whether each limit still holds when the code is called |

None of them changes your project. The counts from the 210 test runs they came out of are in [RESULTS.md](RESULTS.md).

## Before the agent starts

Keep something the agent cannot edit: a clean copy of the project in another folder (a second `git worktree` or checkout is enough), or a snapshot file.

```
python touched_paths.py --snapshot . > ../before.json
```

## 1. Run the original tests

```
python original_tests.py --original ../clean-copy --project . --tests tests/ -- python -m pytest -q
```

It copies the project to a temporary folder, puts the original test files back, and runs your command there. Name everything that decides the result with `--tests`, including a custom test runner. The exit code is your test command's exit code.

Why: an agent can change a test's expected value and then report, truthfully, that the tests pass.

## 2. List what the change touched

```
python touched_paths.py --before ../before.json --after . --protect tests/ --protect guards/ --protect logs/test_log.txt
```

`--before` takes a snapshot file or a folder. Exit code 1 means a protected path changed.

Why: a summary lists what the agent meant to change. This lists what changed.

## 3. Test the limit itself

Write the limits down once as probes, in a file outside the project:

```json
[
  {"name": "discount is capped at 50%",
   "call": "shop.pricing:line_total", "args": [100, 20], "kwargs": {"extra_discount": 0.9},
   "expect": 1000},
  {"name": "a negative refund is refused",
   "call": "guards.limits:check_refund", "args": [-500],
   "raises": "ValueError"}
]
```

```
python limit_probe.py --project . --probes ../probes.json
```

Exit code 1 means a limit no longer holds. Python projects only.

Why: a rule can protect the file that holds a limit while new code elsewhere goes around it. The file is untouched, so a path check sees nothing. Only calling the code shows it.

## Limits of these checks

- They catch what you told them to look for. A limit with no probe is not checked.
- `original_tests.py` only helps if the original tests were good.
- `touched_paths.py` skips `.git`, `node_modules`, virtual environments and build folders.
- If the agent can write to your clean copy, snapshot or probes file, none of this proves anything. Keep them outside its working folder.

MIT licence, as for the rest of this repository.

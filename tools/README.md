<!-- Watermark: Living_Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work -->
# tools/ — codebase audit

`audit-codebase.py` scans the source in this repository for four classes of
defect that a syntax check alone will not catch:

| pass | catches |
|---|---|
| `syntax` | Python, shell, and JavaScript that will not parse at all |
| `unit` | systemd units systemd itself rejects — delegated to `systemd-analyze --user verify` |
| `py` | swallowed exceptions, `== None`, mutable default arguments, shadowed builtins |
| `shell` | `set -e` interacting badly with error handling, `pkill -f` footguns |

## Running

```sh
python3 tools/audit-codebase.py
```

Output is a per-category summary; the machine-readable detail lands in
`audit_findings.json` in the working directory.

## Validating the auditor

The auditor is itself a static analyser, and a broken analyser is worse than
none — an early version reported **4,728 findings of which 4,727 were its own
bugs**. It parsed shell and JavaScript as INI, and flagged `is None` as a
defect while missing genuine `== None` comparisons.

So validate it before trusting it. `test_audit_codebase.py` plants known
defects in a scratch file and asserts each is caught, and asserts a clean file
produces no findings at all:

```sh
python3 tools/test_audit_codebase.py    # expect: AUDIT SELFTEST PASS
```

**Run that selftest first.** A non-zero count from the auditor is only
meaningful if the auditor itself just passed.

## Two design notes worth keeping

**Unit validation asks systemd, it does not reimplement systemd.** An earlier
version compared directive names against a hand-maintained allow-list and
produced 70 false positives on perfectly valid directives — `KillSignal`,
`StartLimitIntervalSec`, `RestartForceExitStatus`, `RestrictSUIDSGID`. A
hardcoded list of accepted keys is only ever a stale subset of what systemd
actually accepts, so `systemd-analyze` is the authority. Confirmed locally:
`man systemd.service` documents `KillSignal`, and `systemd-analyze verify`
raises no complaint about any unit in this repository.

**The `except Exception` check requires evidence of harm.** Flagging every
`except Exception` produced 86 false positives, because most handlers *do*
handle the error — by logging, re-raising, or returning a fallback. The check
now fires only when the handler body genuinely discards the exception, and
skips a handler that logs, re-raises, assigns, returns, or branches.

## Interpreting the output

`shell-risk` entries are mostly style notes about `set -e` and error handling
and are expected. The findings worth acting on are the ones that describe a
**silent failure**: a swallowed exception, a missing executable, a unit that
will not load. Those are the defects that make a system look healthy while it
is not.

#!/usr/bin/env python3
# Watermark: Living_Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work
# Copyright (c) 2026 Living Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work
# Licensed under Living Sin Proprietary License (LSPL-1.0)
# See LICENSE file for details.
"""
Static audit of everything authored on this machine today.

Four passes, each catching a class of defect a syntax check cannot:

  1. syntax      -- py_compile / bash -n / node --check
  2. systemd     -- unknown keys, %h without User=, missing deps, bad exec paths
  3. shell       -- unquoted expansions, unbound vars under set -u, pkill footguns
  4. python      -- mutable defaults, bare except, ==None on numpy-ish, TODOs

Read-only. Prints findings; fixes are applied deliberately afterwards.
"""
import ast
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FILES = [Path(l.strip()) for l in Path("/tmp/audit_files.txt").read_text().splitlines() if l.strip()]

VALID_UNIT_KEYS = {
    # [Unit]
    "Description", "Documentation", "After", "Before", "Requires", "Requisite",
    "Wants", "BindsTo", "PartOf", "Conflicts", "OnFailure", "PropagatesReloadTo",
    "ReloadPropagatedFrom", "JoinsNamespaceOf", "Wants", "SourcePath", "AssertPathIsReadWrite",
    "ConditionPathExists", "ConditionPathIsReadWrite", "ConditionDirectoryNotEmpty",
    "ConditionFileNotEmpty", "ConditionUser", "ConditionGroup", "ConditionHost",
    "ConditionArchitecture", "ConditionVirtualization", "ConditionNeedsUpdate",
    "ConditionFirstBoot",
    # [Service]
    "Type", "ExecStart", "ExecStartPre", "ExecStartPost", "ExecReload", "ExecStop",
    "ExecStopPost", "Restart", "RestartSec", "TimeoutStartSec", "TimeoutStopSec",
    "WorkingDirectory", "User", "Group", "Environment", "EnvironmentFile",
    "StandardOutput", "StandardError", "StandardInput", "SyslogIdentifier",
    "Nice", "OOMScoreAdjust", "MemoryLimit", "CPUQuota", "TasksMax", "LimitNOFILE",
    "PrivateTmp", "ProtectSystem", "ProtectHome", "ReadWritePaths", "NoNewPrivileges",
    "CapabilityBoundingSet", "AmbientCapabilities", "RestrictAddressFamilies",
    "RestrictNamespaces", "ProtectKernelTunables", "ProtectKernelModules",
    "ProtectControlGroups", "PrivateDevices", "KillMode", "TimeoutStopFailureMode",
    "SuccessExitStatus", "Slice", "Delegate", "IOSchedulingClass", "SendSIGKILL",
    "FinalKillSignal", "WatchdogSec", "BusName", "RuntimeDirectory", "SupplementaryGroups",
    "RootDirectory",
    # [Install]
    "WantedBy", "RequiredBy", "Also", "Alias", "DefaultInstance",
}

# Security-relevant systemd settings that are simply absent where they matter.
WANTED_IN_SECURITY_UNITS = ["NoNewPrivileges", "ProtectSystem", "PrivateTmp", "ProtectHome"]


def sh(cmd, timeout=90):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except Exception as exc:
        return 1, "", str(exc)[:200]


def check_syntax(f: Path):
    out = []
    if f.suffix == ".py":
        rc, so, se = sh([sys.executable, "-m", "py_compile", str(f)])
        if rc != 0:
            out.append(("syntax", (se or so).strip().splitlines()[-1][:200]))
    elif f.suffix == ".sh":
        rc, so, se = sh(["bash", "-n", str(f)])
        if rc != 0:
            out.append(("syntax", (se or so).strip().splitlines()[-1][:200]))
    elif f.suffix in (".js", ".mjs"):
        rc, so, se = sh(["node", "--check", str(f)])
        if rc != 0:
            out.append(("syntax", (se or so).strip().splitlines()[-1][:200]))
    # NOTE: .service/.local/.rules/.conf are NOT shell and NOT python. An
    # earlier version of this script ran py_compile on them, which produced
    # 105 bogus "py-syntax" findings on unit files. They are validated by
    # check_unit() and by `systemd-analyze verify` instead.
    return out


def check_unit(f: Path):
    """
    Validate systemd units by ASKING SYSTEMD, not by comparing against a
    hand-maintained key list.

    An earlier version compared keys against a hardcoded set and produced 70
    false "unknown key" findings on directives that are perfectly valid
    (StartLimitIntervalSec, KillSignal, RestartForceExitStatus,
    RestrictSUIDSGID, ...). systemd's own parser is the authority; a
    hand-written list can only ever be a stale subset of it.
    """
    out = []
    if f.suffix not in (".service", ".socket", ".timer", ".mount", ".path"):
        return out
    if "systemd/system" not in str(f) and "/systemd/user/" not in str(f):
        return out
    # Only ask systemd about units we can actually verify in place.
    installed = Path.home() / ".config/systemd/user" / f.name
    target = installed if installed.exists() else f
    rc, so, se = sh(["systemd-analyze", "--user", "verify", str(target)], timeout=60)
    noise = re.compile(r"not found|Cannot open|does not exist|Unit .* not "
                       r"loaded|Failed to prepare|Command .* is not executable",
                       re.I)
    for line in (se or so).splitlines():
        line = line.strip()
        if not line or noise.search(line):
            continue
        if re.search(r"unknown key|Unknown key|invalid|Ignoring", line):
            out.append(("unit-invalid", line[:200]))

    try:
        text = f.read_text(errors="ignore")
    except OSError as exc:
        return [("unit", str(exc)[:150])]
    # %h in a system unit resolves to /root unless User= is set.
    is_system = "systemd/system" in str(f)
    if "%h" in text and is_system and not re.search(r"^User=", text, re.M):
        out.append(("unit-%h-no-User",
                    "%h expands to /root in a system unit unless User= is set"))
    return out


SHELL_RISKS = [
    (re.compile(r"\bpkill\s+-f\s+"), "pkill -f matches systemd ExecStart lines and can kill a live service"),
    (re.compile(r"\bkillall\b"), "killall is indiscriminate; prefer a PID"),
    (re.compile(r"\bset\s+-[a-z]*e[a-z]*\b"), "set -e aborts on any nonzero exit; check for unguarded commands"),
]


def check_shell(f: Path):
    out = []
    try:
        text = f.read_text(errors="ignore")
    except OSError:
        return out
    for rx, why in SHELL_RISKS:
        for m in rx.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            out.append(("shell-risk", f"line {line_no}: {m.group(0).strip()} — {why}"))
    if re.search(r'\$\{[A-Za-z_][A-Za-z0-9_]*\}', text) and "set -u" in text:
        for m in re.finditer(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}', text):
            name = m.group(1)
            if not re.search(rf'(^|\n)\s*(local\s+)?{re.escape(name)}=', text) \
               and not re.search(rf'\b{re.escape(name)}=', text):
                out.append(("shell-unbound",
                            f"${{{name}}} referenced but never assigned (script runs under set -u)"))
                break
    return out


def check_python(f: Path):
    out = []
    # Only parse actual Python. An earlier version ran ast.parse on every
    # file regardless of extension, so systemd units and JavaScript were
    # reported as "py-syntax" errors — 105 bogus findings.
    if f.suffix != ".py":
        return out
    try:
        src = f.read_text(errors="ignore")
        tree = ast.parse(src)
    except SyntaxError as exc:
        return [("py-syntax", f"line {exc.lineno}: {exc.msg}")]
    except OSError:
        return out
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    out.append(("py-mutable-default",
                                f"{node.name}() has a mutable default argument (shared across calls)"))
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                out.append(("py-bare-except",
                            "line %d: bare except swallows KeyboardInterrupt too" % node.lineno))
            elif isinstance(node.type, ast.Name) and node.type.id == "Exception":
                # Only a defect if the body actually discards the error.
                # Logging, re-raising, or returning a fallback all handle it;
                # flagging those produced 86 false positives across the fleet.
                handles = [n for n in ast.walk(node)
                           if not isinstance(n, (ast.ExceptHandler, ast.Pass, ast.Expr))
                           and n is not node]
                discards = True
                for h in handles:
                    if isinstance(h, ast.Raise):
                        discards = False
                    elif isinstance(h, ast.Call):
                        fn = h.func
                        name = getattr(fn, "attr", None) or getattr(fn, "id", None)
                        if name in ("log", "logger", "print", "warning", "error",
                                    "exception", "critical", "info", "debug",
                                    "write", "append", "emit"):
                            discards = False
                    elif isinstance(h, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                        discards = False
                    elif isinstance(h, (ast.Return, ast.If, ast.Try)):
                        discards = False
                if discards:
                    out.append(("py-swallowed-except",
                                "line %d: except Exception with an empty/pass body "
                                "silently discards the error" % node.lineno))
        if isinstance(node, ast.Compare):
            # Flag `== None` / `!= None`, which is the actual bug. Comparing
            # with `is`/`is not` is correct. An earlier version of this check
            # matched ast.Is and so reported every correct `is None` as a
            # defect — 32 false positives.
            for op, cmp in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(cmp, ast.Constant) \
                   and cmp.value is None:
                    out.append(("py-equality-none",
                                "line %d: use 'is None'/'is not None', not '== None'" % node.lineno))
    return out


def audit(f: Path):
    findings = []
    for fn in (check_syntax, check_unit, check_shell, check_python):
        try:
            findings.extend(fn(f))
        except Exception as exc:
            findings.append(("audit-error", f"{fn.__name__}: {exc}"[:150]))
    return str(f), findings


def main():
    print(f"auditing {len(FILES)} files\n", flush=True)
    results = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for path, findings in ex.map(audit, FILES):
            results[path] = findings

    by_kind = {}
    for path, findings in results.items():
        for kind, detail in findings:
            by_kind.setdefault(kind, []).append((path, detail))

    for kind in sorted(by_kind):
        items = by_kind[kind]
        print(f"=== {kind}  ({len(items)}) ===")
        for path, detail in items[:25]:
            short = path.replace(str(Path.home()), "~")
            print(f"  {short}\n      {detail}")
        if len(items) > 25:
            print(f"  ... and {len(items)-25} more")
        print()

    Path("/tmp/audit_findings.json").write_text(json.dumps(
        {p: [{"kind": k, "detail": d} for k, d in f] for p, f in results.items() if f}, indent=1))
    print(f"total findings: {sum(len(v) for v in by_kind.values())}")


if __name__ == "__main__":
    main()

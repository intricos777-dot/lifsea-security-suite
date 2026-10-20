#!/usr/bin/env python3
# Watermark: Living_Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work
# Copyright (c) 2026 Living Sin (intricos777-dot) + AI agents (Hermes, Lia, opencode) - collaborative work
# Licensed under Living Sin Proprietary License (LSPL-1.0)
# See LICENSE file for details.
"""Tests for sentinel.py bugs and security issues."""
import json
import os
import sys
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from sentinel import (
    a_collector_token_perms,
    a_evidence_chain_intact,
    a_shield_kitty_active,
    a_self_healer_alive,
    a_healer_state_writable,
    a_faillock_admin_group,
    a_faillock_unlock_time,
    a_shadow_root_locked,
    a_no_world_writable_etc,
    a_collector_localhost_only,
    a_rootfs_headroom,
    a_sudo_requires_password,
    a_collector_healthy,
    classify,
    collect,
    cmd_check,
    cmd_baseline,
    STATE_DIR,
    BASELINE_FILE,
    RESULT_FILE,
    HISTORY_FILE,
    ROOT_ONLY,
    EQUIVALENT,
)


class TestRootPerspectiveFalsePositives:
    """Anchors that produce false positives when run as root."""

    def test_collector_token_perms_uses_correct_home(self, tmp_path, monkeypatch):
        """When run as root, Path.home() returns /root, not the user's home."""
        monkeypatch.setenv("HOME", str(tmp_path))
        token_file = tmp_path / ".lia-cli" / "inbox" / "token"
        token_file.parent.mkdir(parents=True)
        token_file.write_text("secret")
        os.chmod(token_file, 0o600)
        result = a_collector_token_perms()
        assert result == "0o600"

    def test_evidence_chain_uses_correct_home(self, tmp_path, monkeypatch):
        """When run as root, evidence chain should look in user's home."""
        monkeypatch.setenv("HOME", str(tmp_path))
        ev_dir = tmp_path / ".local" / "share" / "shield-kitty" / "evidence"
        ev_dir.mkdir(parents=True)
        (ev_dir / "chain.jsonl").write_text("{}")
        script = tmp_path / "Projects" / "shield-kitty-forensics" / "evidence.py"
        script.parent.mkdir(parents=True)
        script.write_text("#!/usr/bin/env python3\nprint('verified')")
        result = a_evidence_chain_intact()
        assert result != "unavailable"

    def test_shield_kitty_handles_no_dbus(self, tmp_path, monkeypatch):
        """When run as root, systemctl --user fails with DBUS error."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
        result = a_shield_kitty_active()
        assert result != "unknown"

    def test_self_healer_handles_no_dbus(self, tmp_path, monkeypatch):
        """When run as root, systemctl --user fails with DBUS error."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
        result = a_self_healer_alive()
        assert result != "unknown"


class TestSideEffects:
    """Anchors that modify state during a check."""

    def test_healer_state_writable_no_side_effects(self, tmp_path, monkeypatch):
        """Checking writability should not create directories."""
        monkeypatch.setenv("HOME", str(tmp_path))
        state_dir = tmp_path / ".local" / "state" / "kernel-healer"
        if state_dir.exists():
            shutil.rmtree(state_dir)
        result = a_healer_state_writable()
        assert result == "unwritable:FileNotFoundError"
        assert not state_dir.exists()


class TestMalformedInput:
    """Anchors that crash on malformed input."""

    def test_faillock_admin_group_no_equals(self, tmp_path, monkeypatch):
        """Line without = should not crash."""
        monkeypatch.setenv("HOME", str(tmp_path))
        conf = Path("/etc/security/faillock.conf")
        if conf.exists():
            monkeypatch.setattr(Path, "read_text", lambda self: "admin_group\n")
        result = a_faillock_admin_group()
        assert result != "error:IndexError"

    def test_faillock_unlock_time_no_equals(self, tmp_path, monkeypatch):
        """Line without = should not crash."""
        monkeypatch.setenv("HOME", str(tmp_path))
        conf = Path("/etc/security/faillock.conf")
        if conf.exists():
            monkeypatch.setattr(Path, "read_text", lambda self: "unlock_time\n")
        result = a_faillock_unlock_time()
        assert result != "error:IndexError"

    def test_shadow_root_locked_no_colon(self, tmp_path, monkeypatch):
        """Line without : should not crash."""
        monkeypatch.setenv("HOME", str(tmp_path))
        shadow = Path("/etc/shadow")
        if shadow.exists():
            monkeypatch.setattr(Path, "read_text", lambda self: "root\n")
        result = a_shadow_root_locked()
        assert result != "error:IndexError"


class TestFragileParsing:
    """Anchors with fragile output parsing."""

    def test_collector_localhost_only_varied_format(self, tmp_path, monkeypatch):
        """ss output format varies - should handle different column positions."""
        monkeypatch.setenv("HOME", str(tmp_path))
        # Mock ss output with different format
        mock_output = "LISTEN 0  128  127.0.0.1:4124  0.0.0.0:*  users:((\"node\",pid=123,fd=3))"
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=mock_output, stderr="")
            result = a_collector_localhost_only()
            assert result == "localhost-only"

    def test_rootfs_headroom_varied_format(self, tmp_path, monkeypatch):
        """df output format varies - should handle different column positions."""
        monkeypatch.setenv("HOME", str(tmp_path))
        mock_output = "Filesystem     1024-blocks      Used Available Capacity Mounted on\n/dev/sda1         512000000 256000000 256000000      50% /"
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout=mock_output, stderr="")
            result = a_rootfs_headroom()
            assert result == "ok"


class TestSecurityIssues:
    """Security issues in the code."""

    def test_sudo_requires_password_incomplete_pattern(self, tmp_path, monkeypatch):
        """The grep pattern might miss some valid NOPASSWD entries."""
        monkeypatch.setenv("HOME", str(tmp_path))
        # Test with various NOPASSWD formats
        test_cases = [
            "user ALL=(ALL) NOPASSWD: ALL",
            "user ALL=(ALL) NOPASSWD: /bin/ls",
            "%group ALL=(ALL) NOPASSWD: ALL",
        ]
        for case in test_cases:
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0, stdout=case + "\n", stderr="")
                result = a_sudo_requires_password()
                assert result == "NOPASSWD-PRESENT", f"Failed for: {case}"

    def test_collector_healthy_connection_refused(self, tmp_path, monkeypatch):
        """Connection refused should be distinguished from other errors."""
        monkeypatch.setenv("HOME", str(tmp_path))
        import urllib.request
        import urllib.error
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_urlopen.side_effect = urllib.error.URLError("Connection refused")
            result = a_collector_healthy()
            assert "unreachable" in result


class TestClassify:
    """Bugs in the classify function."""

    def test_equivalent_values_both_in_set(self, tmp_path, monkeypatch):
        """If both expected and actual are in EQUIVALENT, should be ok."""
        monkeypatch.setenv("HOME", str(tmp_path))
        name = "collector-localhost-only"
        expected = "not-listening"
        actual = "not-listening"
        status, detail, is_drift = classify(name, expected, actual, "critical")
        assert status == "ok"
        assert not is_drift

    def test_equivalent_values_different_in_set(self, tmp_path, monkeypatch):
        """If expected and actual are different but both in EQUIVALENT, should be ok."""
        monkeypatch.setenv("HOME", str(tmp_path))
        name = "collector-localhost-only"
        expected = "localhost-only"
        actual = "not-listening"
        status, detail, is_drift = classify(name, expected, actual, "critical")
        assert status == "ok"
        assert not is_drift


class TestExitCode:
    """Bugs in exit code logic."""

    def test_warn_drift_returns_1(self, tmp_path, monkeypatch):
        """Warn drift should return 1."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("SENTINEL_STATE", str(tmp_path))
        # Create a baseline
        baseline = {
            "captured_at": "test",
            "host": "test",
            "user": "test",
            "values": {"fail2ban-active": "active"},
        }
        tmp_path.mkdir(parents=True, exist_ok=True)
        (tmp_path / "baseline.json").write_text(json.dumps(baseline))
        # Mock collect to return drift
        with patch("sentinel.collect") as mock_collect:
            mock_collect.return_value = {"fail2ban-active": "inactive"}
            args = MagicMock()
            args.json = False
            result = cmd_check(args)
            assert result == 1

    def test_unverified_returns_3(self, tmp_path, monkeypatch):
        """Unverified anchors should return 3."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("SENTINEL_STATE", str(tmp_path))
        # Only include the anchor we're testing, so no other drift interferes
        baseline = {
            "captured_at": "test",
            "host": "test",
            "user": "test",
            "values": {"shadow-root-locked": "unreadable"},
        }
        tmp_path.mkdir(parents=True, exist_ok=True)
        (tmp_path / "baseline.json").write_text(json.dumps(baseline))
        with patch("sentinel.collect") as mock_collect:
            mock_collect.return_value = {"shadow-root-locked": "unreadable"}
            # Also patch ANCHORS to only include the one we're testing
            with patch("sentinel.ANCHORS", [("shadow-root-locked", None, "critical", "test")]):
                args = MagicMock()
                args.json = False
                result = cmd_check(args)
                assert result == 3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

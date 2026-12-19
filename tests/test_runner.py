"""runner.py için izole birim testleri (subprocess ve shutil.which mock'lu)."""

from __future__ import annotations

import subprocess
import unittest
from unittest import mock

from syspulse_gitguard.models import AnalysisStatus
from syspulse_gitguard.runner import (
    apt_package_for,
    check_tool_readiness,
    install_hint_for,
    looks_like_permission_error,
    run_command,
)


class RunnerTests(unittest.TestCase):
    """Komut çalıştırıcı, eksik araç, yetki hatası, timeout ve sudo davranış testleri."""

    def test_empty_command_returns_error_without_crashing(self) -> None:
        res = run_command([])
        self.assertEqual(res.status, AnalysisStatus.ERROR)
        self.assertIn("boş", res.warning_tr.lower())

    @mock.patch("syspulse_gitguard.runner.shutil.which", return_value=None)
    def test_missing_tool_via_which_returns_apt_hint(self, _mock_which: mock.MagicMock) -> None:
        res = run_command(["vmstat", "1", "3"])
        self.assertEqual(res.status, AnalysisStatus.MISSING_TOOL)
        self.assertIn("bulunamadı", res.warning_tr)
        self.assertIn("sudo apt", res.hint_tr)
        self.assertIn("procps", res.hint_tr)

    @mock.patch("syspulse_gitguard.runner.shutil.which", return_value="/usr/bin/iotop")
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=FileNotFoundError("iotop not found"))
    def test_file_not_found_exception_does_not_crash(
        self,
        _mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        res = run_command(["iotop", "-b", "-n", "1"])
        self.assertEqual(res.status, AnalysisStatus.MISSING_TOOL)
        self.assertIn("bulunamadı", res.warning_tr)
        self.assertIn("sudo apt", res.hint_tr)
        self.assertIn("iotop", res.hint_tr)

    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("syspulse_gitguard.runner.shutil.which", side_effect=lambda name: "/usr/bin/dmesg" if name == "dmesg" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=PermissionError("Operation not permitted"))
    def test_permission_error_exception_does_not_crash(
        self,
        _mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
    ) -> None:
        res = run_command(["dmesg"], allow_noninteractive_sudo=True)
        self.assertEqual(res.status, AnalysisStatus.PERMISSION_DENIED)
        self.assertIn("yetki", res.warning_tr.lower())
        self.assertIn("sudo python3 main.py", res.hint_tr)

    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("syspulse_gitguard.runner.shutil.which", return_value="/usr/bin/dmesg")
    @mock.patch("syspulse_gitguard.runner.subprocess.run")
    def test_permission_error_from_stderr_triggers_noninteractive_sudo_fallback_success(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
    ) -> None:
        mock_run.side_effect = [
            subprocess.CompletedProcess(
                args=["dmesg"],
                returncode=1,
                stdout="",
                stderr="dmesg: read kernel buffer failed: Operation not permitted",
            ),
            subprocess.CompletedProcess(
                args=["sudo", "-n", "dmesg"],
                returncode=0,
                stdout="[0.000000] Linux version 6.8.0",
                stderr="",
            ),
        ]
        res = run_command(["dmesg"], allow_noninteractive_sudo=True)
        self.assertEqual(res.status, AnalysisStatus.OK)
        self.assertTrue(res.used_sudo)
        self.assertIn("Linux version", res.stdout)

    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("syspulse_gitguard.runner.shutil.which", return_value="/usr/sbin/iotop")
    @mock.patch("syspulse_gitguard.runner.subprocess.run")
    def test_permission_error_when_sudo_requires_password_returns_clear_warning(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
    ) -> None:
        mock_run.side_effect = [
            subprocess.CompletedProcess(
                args=["iotop", "-b", "-n", "1"],
                returncode=1,
                stdout="",
                stderr="Netlink error: Operation not permitted",
            ),
            subprocess.CompletedProcess(
                args=["sudo", "-n", "iotop", "-b", "-n", "1"],
                returncode=1,
                stdout="",
                stderr="sudo: a password is required",
            ),
        ]
        res = run_command(["iotop", "-b", "-n", "1"], allow_noninteractive_sudo=True)
        self.assertEqual(res.status, AnalysisStatus.PERMISSION_DENIED)
        self.assertIn("yetki", res.warning_tr.lower())
        self.assertIn("sudo python3 main.py", res.hint_tr)

    @mock.patch("syspulse_gitguard.runner.shutil.which", return_value="/usr/bin/vmstat")
    @mock.patch(
        "syspulse_gitguard.runner.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd=["vmstat", "1", "3"], timeout=5),
    )
    def test_timeout_expired_does_not_crash(
        self,
        _mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        res = run_command(["vmstat", "1", "3"], timeout=5)
        self.assertEqual(res.status, AnalysisStatus.ERROR)
        self.assertIn("zaman aşımı", res.warning_tr.lower())

    @mock.patch("syspulse_gitguard.runner.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.runner.subprocess.run")
    def test_subprocess_uses_utf8_replace_and_extra_env(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        mock_run.return_value = subprocess.CompletedProcess(
            args=["git", "status", "-s"],
            returncode=0,
            stdout=" M main.py\n",
            stderr="",
        )
        res = run_command(
            ["git", "status", "-s"],
            timeout=12,
            extra_env={"GIT_TERMINAL_PROMPT": "0"},
        )
        self.assertTrue(res.ok)
        _, kwargs = mock_run.call_args
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")
        self.assertEqual(kwargs["timeout"], 12)
        self.assertFalse(kwargs["shell"])
        self.assertEqual(kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")

    def test_permission_pattern_and_apt_package_helpers(self) -> None:
        self.assertTrue(looks_like_permission_error("dmesg: read kernel buffer failed: Operation not permitted"))
        self.assertTrue(looks_like_permission_error("Netlink error: Permission denied"))
        self.assertFalse(looks_like_permission_error("clean output"))
        self.assertEqual(apt_package_for("vmstat"), "procps")
        self.assertEqual(apt_package_for("dmesg"), "util-linux")
        self.assertIn("sudo apt install -y iotop", install_hint_for("iotop"))

    @mock.patch(
        "syspulse_gitguard.runner.shutil.which",
        side_effect=lambda name: f"/usr/bin/{name}" if name in ("git", "vmstat") else None,
    )
    def test_check_tool_readiness_reports_installed_and_missing_tools(
        self,
        _mock_which: mock.MagicMock,
    ) -> None:
        rows = check_tool_readiness()
        by_tool = {row["tool"]: row for row in rows}
        self.assertEqual(by_tool["git"]["installed"], "Kurulu")
        self.assertEqual(by_tool["vmstat"]["installed"], "Kurulu")
        self.assertEqual(by_tool["iotop"]["installed"], "Eksik")
        self.assertEqual(by_tool["iotop"]["package"], "iotop")
        self.assertIn("sudo apt", by_tool["iotop"]["install_hint"])


if __name__ == "__main__":
    unittest.main()

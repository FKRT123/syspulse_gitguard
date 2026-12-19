"""SysPulse (dmesg, journalctl, htop, vmstat, iotop) izole birim testleri.

Hiçbir test gerçek Linux sistem komutlarına veya canlı /proc dosyalarına bağımlı değildir;
tüm dış çağrılar unittest.mock.patch ile izole edilir.
"""

from __future__ import annotations

import unittest
from unittest import mock

from syspulse_gitguard.models import AnalysisStatus, CommandResult, SectionTable
from syspulse_gitguard.syspulse import (
    analyze_dmesg,
    analyze_htop,
    analyze_iotop,
    analyze_journalctl,
    analyze_vmstat,
    launch_interactive_htop,
    parse_iotop_output,
    parse_vmstat_output,
    run_all_syspulse,
)


class DmesgTests(unittest.TestCase):
    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/dmesg")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_dmesg_success_detects_oom_io_and_vbox(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.return_value = CommandResult(
            command=["dmesg", "-T", "--level=emerg,alert,crit,err,warn"],
            returncode=0,
            stdout=(
                "[Sat Dec 19 12:00:01 2026] vboxguest: VirtualBox Guest Additions loaded\n"
                "[Sat Dec 19 12:01:10 2026] kernel: Out of memory: Killed process 2024 (python3)\n"
                "[Sat Dec 19 12:02:00 2026] blk_update_request: I/O error, dev sda, sector 1024\n"
            ),
            stderr="",
            status=AnalysisStatus.OK,
            duration_sec=0.04,
        )
        sec = analyze_dmesg()
        self.assertEqual(sec.status, AnalysisStatus.WARNING)
        self.assertEqual(sec.metrics["Hata / Kritik Kayıt"], "2")
        self.assertEqual(sec.metrics["VirtualBox / Sanallaştırma İzi"], "1")
        self.assertTrue(any("OOM" in r for r in sec.recommendations))
        self.assertTrue(any("Disk I/O" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/dmesg")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_dmesg_success_clean(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.return_value = CommandResult(
            command=["dmesg", "-T", "--level=emerg,alert,crit,err,warn"],
            returncode=0,
            stdout="",
            stderr="",
            status=AnalysisStatus.OK,
        )
        sec = analyze_dmesg()
        self.assertEqual(sec.status, AnalysisStatus.OK)
        self.assertIn("tespit edilmedi", sec.summary)

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value=None)
    @mock.patch("syspulse_gitguard.syspulse._collect_dmesg_fallback", return_value=({}, [], [], []))
    def test_dmesg_missing_tool_returns_apt_hint(
        self,
        _mock_fb: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_dmesg()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("dmesg" in w for w in sec.warnings))
        self.assertTrue(any("sudo apt" in r and "util-linux" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/dmesg" if n == "dmesg" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=FileNotFoundError("dmesg missing"))
    @mock.patch("syspulse_gitguard.syspulse._collect_dmesg_fallback", return_value=({}, [], [], []))
    def test_dmesg_file_not_found_exception_handled(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_dmesg()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("bulunamadı" in w for w in sec.warnings))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/dmesg" if n == "dmesg" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=PermissionError("dmesg denied"))
    @mock.patch(
        "syspulse_gitguard.syspulse._collect_dmesg_fallback",
        return_value=(
            {"kernel.dmesg_restrict": "1 (Root dışı erişim kısıtlı)"},
            [SectionTable(title="Kısıtlı Çekirdek Bilgisi", headers=["Özellik", "Değer"], rows=[["Model", "VirtualBox"]])],
            [],
            ["Alternatif kısıtlı çekirdek bilgisi okundu."],
        ),
    )
    def test_dmesg_permission_error_returns_warning_and_fallback(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_dmesg()
        self.assertEqual(sec.status, AnalysisStatus.PERMISSION_DENIED)
        self.assertTrue(sec.tables)
        self.assertIn("kernel.dmesg_restrict", sec.metrics)
        self.assertTrue(any("yetki" in w.lower() for w in sec.warnings))
        self.assertTrue(any("dmesg_restrict" in r for r in sec.recommendations))


class JournalctlTests(unittest.TestCase):
    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.is_root", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/journalctl")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_journalctl_success_counts_units_and_failed_services(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.side_effect = [
            CommandResult(
                command=["journalctl", "-b", "-p", "err..emerg", "--no-pager", "-n", "50"],
                returncode=0,
                stdout=(
                    "Dec 19 13:01:02 vbox sshd[410]: error: PAM authentication failure\n"
                    "Dec 19 13:02:10 vbox sshd[411]: error: Connection closed\n"
                    "Dec 19 13:03:00 vbox nginx[800]: bind() failed\n"
                ),
                stderr="",
                status=AnalysisStatus.OK,
            ),
            CommandResult(
                command=["journalctl", "-b", "-p", "warning", "--no-pager", "-n", "30"],
                returncode=0,
                stdout="Dec 19 13:00:00 vbox kernel: low entropy warning\n",
                stderr="",
                status=AnalysisStatus.OK,
            ),
            CommandResult(
                command=["systemctl", "--failed", "--no-legend", "--no-pager"],
                returncode=0,
                stdout="nginx.service loaded failed failed A high performance web server\n",
                stderr="",
                status=AnalysisStatus.OK,
            ),
        ]
        sec = analyze_journalctl()
        self.assertEqual(sec.status, AnalysisStatus.WARNING)
        self.assertEqual(sec.metrics["Hata/Kritik Kayıt (err..emerg)"], "3")
        self.assertEqual(sec.metrics["Başarısız Systemd Servisi"], "1")
        self.assertEqual(sec.tables[0].rows[0], ["sshd", "2"])

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.is_root", return_value=False)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/journalctl")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_journalctl_limited_visibility_warns_user(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.side_effect = [
            CommandResult(
                command=["journalctl"],
                returncode=0,
                stdout="",
                stderr="Hint: You are currently not seeing messages from other users and the system.",
                status=AnalysisStatus.OK,
            ),
            CommandResult(command=["journalctl"], returncode=0, stdout="", stderr="", status=AnalysisStatus.OK),
            CommandResult(command=["systemctl"], returncode=0, stdout="", stderr="", status=AnalysisStatus.OK),
        ]
        sec = analyze_journalctl()
        self.assertEqual(sec.status, AnalysisStatus.WARNING)
        self.assertTrue(any("Kısıtlı yetki" in w for w in sec.warnings))
        self.assertTrue(any("systemd-journal" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value=None)
    @mock.patch("syspulse_gitguard.syspulse._collect_journalctl_fallback", return_value=([], [], []))
    def test_journalctl_missing_tool_returns_apt_hint(
        self,
        _mock_fb: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_journalctl()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("sudo apt" in r and "systemd" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/journalctl" if n == "journalctl" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=PermissionError("journal denied"))
    @mock.patch(
        "syspulse_gitguard.syspulse._collect_journalctl_fallback",
        return_value=(
            [SectionTable(title="Kısıtlı Oturum Günlükleri", headers=["#", "Günlük Satırı"], rows=[["1", "user log"]])],
            [],
            ["Kısıtlı kullanıcı günlükleri alındı."],
        ),
    )
    def test_journalctl_permission_error_returns_fallback(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_journalctl()
        self.assertEqual(sec.status, AnalysisStatus.PERMISSION_DENIED)
        self.assertTrue(sec.tables)
        self.assertTrue(any("systemd-journal" in r for r in sec.recommendations))


class HtopTests(unittest.TestCase):
    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.os.cpu_count", return_value=2)
    @mock.patch(
        "syspulse_gitguard.syspulse._read_proc_meminfo",
        return_value={"MemTotal": 4096000, "MemAvailable": 2048000, "SwapTotal": 1024000, "SwapFree": 1024000},
    )
    @mock.patch(
        "syspulse_gitguard.syspulse._read_proc_load_and_uptime",
        return_value=("0.35, 0.28, 0.20 (1dk, 5dk, 15dk)", "2 saat 15 dk"),
    )
    @mock.patch(
        "syspulse_gitguard.syspulse.shutil.which",
        side_effect=lambda n: f"/usr/bin/{n}" if n in ("htop", "ps") else None,
    )
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_htop_success(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_load: mock.MagicMock,
        _mock_mem: mock.MagicMock,
        _mock_cpu: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        ps_out = "PID USER %CPU %MEM STAT COMMAND\n101 root 4.2 1.8 S python3\n"
        mock_run.side_effect = [
            CommandResult(command=["htop", "--version"], returncode=0, stdout="htop 3.3.0\n", stderr="", status=AnalysisStatus.OK),
            CommandResult(command=["ps"], returncode=0, stdout=ps_out, stderr="", status=AnalysisStatus.OK),
            CommandResult(command=["ps"], returncode=0, stdout=ps_out, stderr="", status=AnalysisStatus.OK),
        ]
        sec = analyze_htop()
        self.assertEqual(sec.status, AnalysisStatus.OK)
        self.assertEqual(sec.metrics["htop Durumu"], "htop 3.3.0")
        self.assertEqual(len(sec.tables[0].rows), 1)

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.os.cpu_count", return_value=2)
    @mock.patch("syspulse_gitguard.syspulse._read_proc_meminfo", return_value={"MemTotal": 2048000, "MemAvailable": 1024000})
    @mock.patch("syspulse_gitguard.syspulse._read_proc_load_and_uptime", return_value=("0.10, 0.10, 0.10", "1 saat 0 dk"))
    @mock.patch(
        "syspulse_gitguard.syspulse.shutil.which",
        side_effect=lambda name: "/usr/bin/ps" if name == "ps" else None,
    )
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_htop_missing_falls_back_to_ps(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_load: mock.MagicMock,
        _mock_mem: mock.MagicMock,
        _mock_cpu: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        ps_stdout = "PID USER %CPU %MEM STAT COMMAND\n101 root 12.5 3.1 R python3\n"
        mock_run.return_value = CommandResult(
            command=["ps"],
            returncode=0,
            stdout=ps_stdout,
            stderr="",
            status=AnalysisStatus.OK,
        )
        sec = analyze_htop()
        self.assertEqual(sec.status, AnalysisStatus.WARNING)
        self.assertTrue(any("htop" in w and "kurulu değil" in w for w in sec.warnings))
        self.assertTrue(any("sudo apt" in r and "htop" in r for r in sec.recommendations))
        self.assertEqual(len(sec.tables[0].rows), 1)

    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/htop")
    @mock.patch("syspulse_gitguard.syspulse.subprocess.run", side_effect=FileNotFoundError("no htop"))
    def test_launch_interactive_htop_file_not_found(
        self,
        _mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        ok, msg = launch_interactive_htop()
        self.assertFalse(ok)
        self.assertIn("sudo apt", msg)

    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/htop")
    @mock.patch("syspulse_gitguard.syspulse.subprocess.run", side_effect=PermissionError("denied"))
    def test_launch_interactive_htop_permission_error(
        self,
        _mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        ok, msg = launch_interactive_htop()
        self.assertFalse(ok)
        self.assertIn("yetki", msg.lower())


class VmstatTests(unittest.TestCase):
    def test_parse_vmstat_output(self) -> None:
        sample = """
procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----
 r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st
 1  0      0 1524000 112000 845000  0    0     5    12  120  310  4  2 94  0  0
 3  2  24000  512000  80000 600000 10   20    50    80  300  950 55 15  5 25  0
"""
        headers, rows = parse_vmstat_output(sample)
        self.assertIn("wa", headers)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["wa"], "25")
        self.assertEqual(rows[1]["si"], "10")

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.os.cpu_count", return_value=2)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/vmstat")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_vmstat_success_healthy(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_cpu: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.return_value = CommandResult(
            command=["vmstat", "1", "3"],
            returncode=0,
            stdout=(
                " r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st\n"
                " 1  0      0 900000 100000 500000    0    0     1     2  100  200 10  5 85  0  0\n"
                " 0  0      0 895000 100000 505000    0    0     0     4   90  180  8  4 88  0  0\n"
            ),
            stderr="",
            status=AnalysisStatus.OK,
        )
        sec = analyze_vmstat()
        self.assertEqual(sec.status, AnalysisStatus.OK)
        self.assertEqual(len(sec.warnings), 0)
        self.assertEqual(len(sec.tables[0].rows), 2)

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.os.cpu_count", return_value=2)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/bin/vmstat")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_vmstat_detects_cpu_swap_io_and_steal_bottlenecks(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_cpu: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.return_value = CommandResult(
            command=["vmstat", "1", "3"],
            returncode=0,
            stdout=(
                " r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st\n"
                " 1  0      0 900000 100000 500000    0    0     1     2  100  200 10  5 85  0  0\n"
                " 6  3  50000 200000  50000 300000   15   25   100   200  500 1200 60 10  5 25  8\n"
            ),
            stderr="",
            status=AnalysisStatus.OK,
        )
        sec = analyze_vmstat()
        self.assertEqual(sec.status, AnalysisStatus.WARNING)
        self.assertTrue(any("cpu kuyruğu" in w.lower() for w in sec.warnings))
        self.assertTrue(any("swap" in w.lower() for w in sec.warnings))
        self.assertTrue(any("i/o" in w.lower() for w in sec.warnings))
        self.assertTrue(any("steal" in w.lower() for w in sec.warnings))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value=None)
    @mock.patch(
        "syspulse_gitguard.syspulse._collect_vmstat_fallback",
        return_value=({"Load Average": "0.1, 0.1, 0.1"}, [], ["Alternatif /proc özeti."]),
    )
    def test_vmstat_missing_tool_returns_procps_hint(
        self,
        _mock_fb: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_vmstat()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("sudo apt" in r and "procps" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/vmstat" if n == "vmstat" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=PermissionError("vmstat denied"))
    @mock.patch("syspulse_gitguard.syspulse._collect_vmstat_fallback", return_value=({}, [], []))
    def test_vmstat_permission_error_handled(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_vmstat()
        self.assertEqual(sec.status, AnalysisStatus.PERMISSION_DENIED)
        self.assertTrue(any("yetki" in w.lower() for w in sec.warnings))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/vmstat" if n == "vmstat" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=FileNotFoundError("vmstat gone"))
    @mock.patch("syspulse_gitguard.syspulse._collect_vmstat_fallback", return_value=({}, [], []))
    def test_vmstat_file_not_found_exception_handled(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_vmstat()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("bulunamadı" in w.lower() for w in sec.warnings))


class IotopTests(unittest.TestCase):
    def test_parse_iotop_output(self) -> None:
        sample = """Total DISK READ:       0.00 B/s | Total DISK WRITE:      45.12 K/s
Current DISK READ:     0.00 B/s | Current DISK WRITE:    45.12 K/s
  TID  PRIO  USER     DISK READ  DISK WRITE  SWAPIN     IO>    COMMAND
  412 be/3 root        0.00 B/s   45.12 K/s  0.00 %  1.45 % [jbd2/sda1-8]
"""
        totals, rows = parse_iotop_output(sample)
        self.assertIn("Toplam Disk Okuma / Yazma", totals)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "412")
        self.assertEqual(rows[0][5], "[jbd2/sda1-8]")

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value="/usr/sbin/iotop")
    @mock.patch("syspulse_gitguard.syspulse.run_command")
    def test_iotop_success(
        self,
        mock_run: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        mock_run.return_value = CommandResult(
            command=["iotop", "-b", "-n", "2", "-o", "-qqq"],
            returncode=0,
            stdout=(
                "Total DISK READ:       1.20 K/s | Total DISK WRITE:      12.40 K/s\n"
                "  TID  PRIO  USER     DISK READ  DISK WRITE  SWAPIN     IO>    COMMAND\n"
                "  501 be/4 root        1.20 K/s   12.40 K/s  0.00 %  0.80 % ext4lazyinit\n"
            ),
            stderr="",
            status=AnalysisStatus.OK,
        )
        sec = analyze_iotop()
        self.assertEqual(sec.status, AnalysisStatus.OK)
        self.assertEqual(sec.metrics["Aktif G/Ç Süreci Sayısı"], "1")
        self.assertEqual(sec.tables[0].rows[0][0], "501")

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.syspulse.shutil.which", return_value=None)
    @mock.patch("syspulse_gitguard.syspulse._collect_iotop_fallback", return_value=({}, [], [], []))
    def test_iotop_missing_tool_returns_apt_hint(
        self,
        _mock_fb: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_iotop()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("sudo apt" in r and "iotop" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("syspulse_gitguard.runner.is_root", return_value=False)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/sbin/iotop" if n == "iotop" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=PermissionError("Netlink denied"))
    @mock.patch(
        "syspulse_gitguard.syspulse._collect_iotop_fallback",
        return_value=(
            {"İzlenen Blok Disk Sayısı (/proc/diskstats)": "1"},
            [SectionTable(title="Alternatif Disk Sayaçları", headers=["Disk", "Okuma"], rows=[["sda", "120"]])],
            [],
            ["Alternatif /proc/diskstats eklendi."],
        ),
    )
    def test_iotop_permission_error_returns_warning_and_diskstats_fallback(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_root: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_iotop()
        self.assertEqual(sec.status, AnalysisStatus.PERMISSION_DENIED)
        self.assertTrue(sec.tables)
        self.assertTrue(any("yetki" in w.lower() for w in sec.warnings))
        self.assertTrue(any("sudo python3 main.py" in r for r in sec.recommendations))

    @mock.patch("syspulse_gitguard.syspulse.is_linux", return_value=True)
    @mock.patch("shutil.which", side_effect=lambda n: "/usr/sbin/iotop" if n == "iotop" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=FileNotFoundError("iotop binary missing"))
    @mock.patch("syspulse_gitguard.syspulse._collect_iotop_fallback", return_value=({}, [], [], []))
    def test_iotop_file_not_found_exception_handled(
        self,
        _mock_fb: mock.MagicMock,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
        _mock_linux: mock.MagicMock,
    ) -> None:
        sec = analyze_iotop()
        self.assertEqual(sec.status, AnalysisStatus.MISSING_TOOL)
        self.assertTrue(any("bulunamadı" in w.lower() for w in sec.warnings))


class SysPulseSuiteTests(unittest.TestCase):
    @mock.patch("syspulse_gitguard.syspulse.analyze_iotop")
    @mock.patch("syspulse_gitguard.syspulse.analyze_vmstat")
    @mock.patch("syspulse_gitguard.syspulse.analyze_htop")
    @mock.patch("syspulse_gitguard.syspulse.analyze_journalctl")
    @mock.patch("syspulse_gitguard.syspulse.analyze_dmesg")
    def test_run_all_syspulse_invokes_all_five_and_progress(
        self,
        mock_dmesg: mock.MagicMock,
        mock_journal: mock.MagicMock,
        mock_htop: mock.MagicMock,
        mock_vmstat: mock.MagicMock,
        mock_iotop: mock.MagicMock,
    ) -> None:
        progress_messages: list[str] = []
        results = run_all_syspulse(on_progress=progress_messages.append)
        self.assertEqual(len(results), 5)
        self.assertEqual(len(progress_messages), 5)
        mock_dmesg.assert_called_once()
        mock_journal.assert_called_once()
        mock_htop.assert_called_once()
        mock_vmstat.assert_called_once()
        mock_iotop.assert_called_once()


if __name__ == "__main__":
    unittest.main()

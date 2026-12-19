"""Markdown raporlama (reports/), terminal tablo sunumu ve logs/ kayıt birim testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from syspulse_gitguard.models import AnalysisSection, AnalysisStatus, SectionTable
from syspulse_gitguard.reporter import (
    list_logs,
    list_reports,
    render_markdown_report,
    render_terminal_report,
    render_terminal_table,
    save_log_file,
    save_markdown_report,
)


def _sample_section() -> AnalysisSection:
    return AnalysisSection(
        key="sample",
        title="Örnek Analiz",
        category="SysPulse",
        status=AnalysisStatus.WARNING,
        summary="Test özeti | güvenli pipe",
        metrics={"CPU": "2", "RAM": "4 GiB"},
        warnings=["Örnek Türkçe uyarı"],
        recommendations=["sudo apt install -y htop"],
        tables=[
            SectionTable(
                title="Test Tablosu",
                headers=["Sütun 1", "Sütun 2"],
                rows=[["değer|1", "değer 2"]],
            )
        ],
        raw_outputs=[("Ham Çıktı", "satir 1\nsatir 2")],
        command_used="vmstat 1 3",
    )


class ReporterTests(unittest.TestCase):
    def test_markdown_report_escapes_pipes_and_renders_sections(self) -> None:
        md = render_markdown_report([_sample_section()], title="Test Raporu")
        self.assertIn("# Test Raporu", md)
        self.assertIn("değer\\|1", md)
        self.assertIn("Örnek Türkçe uyarı", md)
        self.assertIn("sudo apt install -y htop", md)

    def test_terminal_table_and_report_formatting(self) -> None:
        table_txt = render_terminal_table(
            ["Sütun 1", "Sütun 2"],
            [["değer 1", "değer 2"]],
            title="Örnek Tablo",
            max_total_width=80,
        )
        self.assertIn("+--", table_txt)
        self.assertIn("Örnek Tablo", table_txt)
        self.assertIn("değer 1", table_txt)

        empty_txt = render_terminal_table(["A"], [], empty_message="Veri yok")
        self.assertIn("Veri yok", empty_txt)

        term_txt = render_terminal_report([_sample_section()], title="Terminal Raporu", include_raw=True)
        self.assertIn("Terminal Raporu", term_txt)
        self.assertIn("Örnek Türkçe uyarı", term_txt)
        self.assertIn("satir 1", term_txt)

    def test_save_markdown_and_log_files_and_list(self) -> None:
        sec = _sample_section()
        with tempfile.TemporaryDirectory() as tmpdir:
            reports_dir = Path(tmpdir) / "reports"
            logs_dir = Path(tmpdir) / "logs"

            rep_path, rep_err = save_markdown_report(
                [sec],
                title="Test Raporu",
                filename_prefix="test_rapor",
                reports_dir=reports_dir,
            )
            self.assertIsNone(rep_err)
            self.assertIsNotNone(rep_path)
            assert rep_path is not None
            self.assertTrue(rep_path.exists())
            self.assertTrue(rep_path.name.endswith(".md"))
            self.assertEqual(len(list_reports(reports_dir)), 1)

            log_path, log_err = save_log_file(
                [sec],
                title="Test Logu",
                filename_prefix="test_log",
                logs_dir=logs_dir,
            )
            self.assertIsNone(log_err)
            self.assertIsNotNone(log_path)
            assert log_path is not None
            self.assertTrue(log_path.exists())
            self.assertTrue(log_path.name.endswith(".log"))
            self.assertEqual(len(list_logs(logs_dir)), 1)

    @mock.patch("syspulse_gitguard.reporter.Path.write_text", side_effect=PermissionError("read-only"))
    def test_save_report_and_log_handle_permission_error_gracefully(
        self,
        _mock_write: mock.MagicMock,
    ) -> None:
        sec = _sample_section()
        with tempfile.TemporaryDirectory() as tmpdir:
            rep_path, rep_err = save_markdown_report([sec], title="T", reports_dir=Path(tmpdir))
            self.assertIsNone(rep_path)
            self.assertIsNotNone(rep_err)
            assert rep_err is not None
            self.assertIn("yetkisi yok", rep_err.lower())

            log_path, log_err = save_log_file([sec], title="T", logs_dir=Path(tmpdir))
            self.assertIsNone(log_path)
            self.assertIsNotNone(log_err)
            assert log_err is not None
            self.assertIn("yetkisi yok", log_err.lower())


if __name__ == "__main__":
    unittest.main()

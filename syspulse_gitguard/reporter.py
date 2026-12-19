"""Markdown rapor oluşturma, düzenli terminal tablo sunumu ve logs/ kayıt modülü."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import __app_name__, __version__
from .models import AnalysisSection, SectionTable
from .runner import get_system_context

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "reports"
DEFAULT_LOGS_DIR = PROJECT_ROOT / "logs"


def _escape_md_cell(value: str) -> str:
    """Markdown tablo hücresini bozabilecek pipe ve satır sonu karakterlerini temizler."""
    text = str(value).replace("\r\n", " ").replace("\n", " ").replace("|", "\\|")
    return text.strip() or "-"


def _clean_cell(value: str) -> str:
    """Terminal/log tablo hücresindeki satır sonu ve kontrol karakterlerini temizler."""
    return str(value).replace("\r\n", " ").replace("\n", " ").replace("\t", " ").strip() or "-"


def _truncate_cell(value: str, width: int) -> str:
    """Metni verilen sütun genişliğine sığacak şekilde zarifçe kısaltır."""
    if width <= 0:
        return ""
    if len(value) <= width:
        return value
    if width <= 3:
        return value[:width]
    return value[: width - 3] + "..."


def _sanitize_prefix(prefix: str, default: str) -> str:
    """Dosya adı öneki için güvenli karakter filtresi uygular."""
    cleaned = "".join(
        ch if (ch.isalnum() or ch in ("-", "_")) else "_"
        for ch in prefix.strip().lower()
    ).strip("_")
    return cleaned or default


# ---------------------------------------------------------------------------
# MARKDOWN RAPORLAMA (reports/)
# ---------------------------------------------------------------------------
def _render_md_table(table: SectionTable) -> List[str]:
    """Bir SectionTable nesnesini GitHub Flavored Markdown tablosuna dönüştürür."""
    lines: List[str] = [f"#### {table.title}", ""]
    if not table.rows:
        lines.append(f"_{table.empty_message}_")
        lines.append("")
        return lines

    header_row = "| " + " | ".join(_escape_md_cell(h) for h in table.headers) + " |"
    sep_row = "| " + " | ".join("---" for _ in table.headers) + " |"
    lines.append(header_row)
    lines.append(sep_row)

    col_count = len(table.headers)
    for row in table.rows:
        padded = list(row[:col_count]) + ["-"] * max(0, col_count - len(row))
        lines.append("| " + " | ".join(_escape_md_cell(cell) for cell in padded) + " |")

    lines.append("")
    return lines


def render_markdown_report(
    sections: Sequence[AnalysisSection],
    *,
    title: str,
    system_context: Optional[Dict[str, str]] = None,
) -> str:
    """Verilen analiz bölümlerini yapılandırılmış Türkçe Markdown rapora dönüştürür."""
    ctx = system_context or get_system_context()
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines: List[str] = [
        f"# {title}",
        "",
        f"> **Oluşturan:** {__app_name__} v{__version__}  ",
        f"> **Oluşturulma Zamanı:** {generated_at}",
        "",
        "## Sistem Bağlamı",
        "",
        "| Alan | Değer |",
        "| --- | --- |",
        f"| Sunucu (Hostname) | {_escape_md_cell(ctx.get('hostname', 'bilinmiyor'))} |",
        f"| İşletim Sistemi | {_escape_md_cell(ctx.get('os', 'bilinmiyor'))} |",
        f"| Çekirdek (Kernel) | {_escape_md_cell(ctx.get('kernel', 'bilinmiyor'))} |",
        f"| Mimari | {_escape_md_cell(ctx.get('arch', 'bilinmiyor'))} |",
        f"| Kullanıcı / Yetki | {_escape_md_cell(ctx.get('user', 'bilinmiyor'))} |",
        f"| Python Sürümü | {_escape_md_cell(ctx.get('python', 'bilinmiyor'))} |",
        "",
        "## Genel Durum Özeti",
        "",
        "| Kategori | Modül | Durum | Özet |",
        "| --- | --- | --- | --- |",
    ]

    for sec in sections:
        lines.append(
            f"| {_escape_md_cell(sec.category)} | {_escape_md_cell(sec.title)} | "
            f"{_escape_md_cell(sec.status.badge)} | {_escape_md_cell(sec.summary)} |"
        )
    lines.append("")

    for idx, sec in enumerate(sections, start=1):
        lines.extend(
            [
                "---",
                "",
                f"## {idx}. {sec.category} — {sec.title}",
                "",
                f"- **Durum:** `{sec.status.badge}` ({sec.status.value})",
                f"- **Özet:** {sec.summary}",
                f"- **Zaman:** {sec.timestamp}",
            ]
        )
        if sec.command_used:
            lines.append(f"- **Kullanılan Komut:** `{sec.command_used}`")
        lines.append("")

        if sec.metrics:
            lines.extend(
                [
                    "### Temel Metrikler",
                    "",
                    "| Metrik | Değer |",
                    "| --- | --- |",
                ]
            )
            for key, value in sec.metrics.items():
                lines.append(f"| {_escape_md_cell(key)} | {_escape_md_cell(value)} |")
            lines.append("")

        if sec.warnings:
            lines.append("### Uyarılar")
            lines.append("")
            for warn in sec.warnings:
                lines.append(f"- {warn}")
            lines.append("")

        if sec.recommendations:
            lines.append("### Öneriler")
            lines.append("")
            for rec in sec.recommendations:
                lines.append(f"- {rec}")
            lines.append("")

        for table in sec.tables:
            lines.extend(_render_md_table(table))

        if sec.raw_outputs:
            lines.append("### Ham Çıktı Özetleri")
            lines.append("")
            for raw_title, raw_text in sec.raw_outputs:
                safe_block = (raw_text or "(Çıktı boş)").replace("```", "'''")
                lines.extend(
                    [
                        "<details>",
                        f"<summary>{_escape_md_cell(raw_title)}</summary>",
                        "",
                        "```text",
                        safe_block,
                        "```",
                        "",
                        "</details>",
                        "",
                    ]
                )

    return "\n".join(lines).rstrip() + "\n"


def save_markdown_report(
    sections: Sequence[AnalysisSection],
    *,
    title: str,
    filename_prefix: str = "rapor",
    reports_dir: Optional[Path] = None,
    system_context: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[Path], Optional[str]]:
    """Markdown raporunu `reports/` dizinine zaman damgalı dosya adıyla kaydeder."""
    target_dir = Path(reports_dir) if reports_dir is not None else DEFAULT_REPORTS_DIR
    safe_prefix = _sanitize_prefix(filename_prefix, "rapor")
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    file_path = target_dir / f"{safe_prefix}_{stamp}.md"

    content = render_markdown_report(sections, title=title, system_context=system_context)

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8", errors="replace")
        return file_path, None
    except PermissionError:
        return (
            None,
            f"Rapor dizinine yazma yetkisi yok: {target_dir}. "
            "Dizin izinlerini kontrol edin veya uygun kullanıcıyla çalıştırın.",
        )
    except OSError as exc:
        return None, f"Rapor dosyası kaydedilemedi ({file_path}): {exc}"


def list_reports(reports_dir: Optional[Path] = None) -> List[Path]:
    """`reports/` dizinindeki Markdown raporlarını en yeniden en eskiye sıralı döndürür."""
    target_dir = Path(reports_dir) if reports_dir is not None else DEFAULT_REPORTS_DIR
    if not target_dir.exists() or not target_dir.is_dir():
        return []
    try:
        files = [p for p in target_dir.glob("*.md") if p.is_file()]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return files
    except OSError:
        return []


# ---------------------------------------------------------------------------
# DÜZENLİ TERMİNAL TABLO / BÖLÜM FORMATI VE LOG KAYDI (logs/)
# ---------------------------------------------------------------------------
def render_terminal_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    title: Optional[str] = None,
    empty_message: str = "Kayıt bulunamadı.",
    max_total_width: int = 104,
) -> str:
    """Terminal ve düz metin log dosyaları için hizalanmış ASCII tablo üretir."""
    lines: List[str] = []
    if title:
        lines.append(f"  [{title}]")

    if not headers:
        return "\n".join(lines)

    if not rows:
        lines.append(f"  ({empty_message})")
        return "\n".join(lines)

    col_count = len(headers)
    clean_headers = [_clean_cell(h) for h in headers]
    clean_rows: List[List[str]] = []
    for row in rows:
        padded = list(row[:col_count]) + ["-"] * max(0, col_count - len(row))
        clean_rows.append([_clean_cell(cell) for cell in padded])

    widths = [len(h) for h in clean_headers]
    for r in clean_rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))

    # Toplam genişlik sınırını aşarsa en geniş sütunları kademeli olarak daralt.
    overhead = 3 * col_count + 1 + 2  # "  +-" + "-+-" + "-+"
    available = max(col_count * 6, max_total_width - overhead)
    while sum(widths) > available:
        widest_idx = max(range(col_count), key=lambda idx: widths[idx])
        if widths[widest_idx] <= 8:
            break
        widths[widest_idx] -= 1

    border = "  +" + "+".join("-" * (w + 2) for w in widths) + "+"
    header_line = (
        "  | "
        + " | ".join(_truncate_cell(clean_headers[i], widths[i]).ljust(widths[i]) for i in range(col_count))
        + " |"
    )

    lines.append(border)
    lines.append(header_line)
    lines.append(border.replace("-", "="))
    for r in clean_rows:
        row_line = (
            "  | "
            + " | ".join(_truncate_cell(r[i], widths[i]).ljust(widths[i]) for i in range(col_count))
            + " |"
        )
        lines.append(row_line)
    lines.append(border)
    return "\n".join(lines)


def render_terminal_report(
    sections: Sequence[AnalysisSection],
    *,
    title: str,
    system_context: Optional[Dict[str, str]] = None,
    include_raw: bool = False,
    max_width: int = 104,
) -> str:
    """Analiz sonuçlarını terminal ve .log dosyaları için düzenli bölüm/tablo formatında üretir."""
    ctx = system_context or get_system_context()
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sep_double = "=" * min(max_width, 96)
    sep_single = "-" * min(max_width, 96)

    lines: List[str] = [
        sep_double,
        f"  {title}",
        f"  {__app_name__} v{__version__}  |  Zaman: {generated_at}",
        sep_double,
        render_terminal_table(
            ["Sistem Özelliği", "Değer"],
            [
                ["Sunucu (Hostname)", ctx.get("hostname", "bilinmiyor")],
                ["İşletim Sistemi", ctx.get("os", "bilinmiyor")],
                ["Çekirdek (Kernel)", ctx.get("kernel", "bilinmiyor")],
                ["Kullanıcı / Yetki", ctx.get("user", "bilinmiyor")],
            ],
            title="Sistem Bağlamı",
            max_total_width=max_width,
        ),
        "",
        render_terminal_table(
            ["Kategori", "Modül", "Durum", "Özet"],
            [[s.category, s.title, s.status.badge, s.summary] for s in sections],
            title="Genel Durum Özeti",
            max_total_width=max_width,
        ),
        "",
    ]

    for idx, sec in enumerate(sections, start=1):
        lines.append(sep_single)
        lines.append(f"  {idx}. {sec.category} — {sec.title}  {sec.status.badge}")
        lines.append(sep_single)
        lines.append(f"  Özet  : {sec.summary}")
        if sec.command_used:
            lines.append(f"  Komut : {sec.command_used}")
        lines.append("")

        if sec.metrics:
            metric_rows = [[k, v] for k, v in sec.metrics.items()]
            lines.append(
                render_terminal_table(
                    ["Metrik", "Değer"],
                    metric_rows,
                    title="Temel Metrikler",
                    max_total_width=max_width,
                )
            )
            lines.append("")

        if sec.warnings:
            lines.append("  [Uyarılar]")
            for warn in sec.warnings:
                lines.append(f"    ! {warn}")
            lines.append("")

        if sec.recommendations:
            lines.append("  [Öneriler / Çözüm]")
            for rec in sec.recommendations:
                lines.append(f"    * {rec}")
            lines.append("")

        for table in sec.tables:
            lines.append(
                render_terminal_table(
                    table.headers,
                    table.rows,
                    title=table.title,
                    empty_message=table.empty_message,
                    max_total_width=max_width,
                )
            )
            lines.append("")

        if include_raw and sec.raw_outputs:
            lines.append("  [Ham Çıktı Özetleri]")
            for raw_title, raw_text in sec.raw_outputs:
                lines.append(f"  --- {raw_title} ---")
                for raw_line in (raw_text or "(Çıktı boş)").splitlines():
                    lines.append(f"    {raw_line}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def save_log_file(
    sections: Sequence[AnalysisSection],
    *,
    title: str,
    filename_prefix: str = "syspulse_log",
    logs_dir: Optional[Path] = None,
    system_context: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[Path], Optional[str]]:
    """Analiz çıktısını timestamp'li düz metin .log dosyası olarak `logs/` dizinine kaydeder."""
    target_dir = Path(logs_dir) if logs_dir is not None else DEFAULT_LOGS_DIR
    safe_prefix = _sanitize_prefix(filename_prefix, "syspulse_log")
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    file_path = target_dir / f"{safe_prefix}_{stamp}.log"

    content = render_terminal_report(
        sections,
        title=title,
        system_context=system_context,
        include_raw=True,
        max_width=112,
    )

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8", errors="replace")
        return file_path, None
    except PermissionError:
        return (
            None,
            f"Log dizinine yazma yetkisi yok: {target_dir}. "
            "Dizin izinlerini kontrol edin veya uygun kullanıcıyla çalıştırın.",
        )
    except OSError as exc:
        return None, f"Log dosyası kaydedilemedi ({file_path}): {exc}"


def list_logs(logs_dir: Optional[Path] = None) -> List[Path]:
    """`logs/` dizinindeki timestamp'li log dosyalarını en yeniden en eskiye sıralı döndürür."""
    target_dir = Path(logs_dir) if logs_dir is not None else DEFAULT_LOGS_DIR
    if not target_dir.exists() or not target_dir.is_dir():
        return []
    try:
        files = [p for p in target_dir.glob("*.log") if p.is_file()]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return files
    except OSError:
        return []

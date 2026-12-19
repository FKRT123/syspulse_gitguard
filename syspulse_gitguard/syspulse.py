"""SysPulse: Linux performans ve sistem analizi modülü.

Kapsam:
- dmesg       : Çekirdek hata/uyarı mesajları + yetkisiz ortamda kısıtlı çekirdek/günlük fallback
- journalctl  : Systemd servis günlükleri + yetkisiz ortamda kullanıcı günlüğü/syslog fallback
- htop        : shutil.which kontrolü, canlı izleme ve /proc + ps/top CPU/RAM/süreç analizi
- vmstat      : Sanal bellek, swap, paging ve CPU darboğaz analizi + /proc/vmstat fallback
- iotop       : Disk G/Ç analizi + yetkisiz/eksik ortamda /proc/diskstats, /proc/vmstat, iostat fallback
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections import Counter
from typing import Callable, Dict, List, Optional, Tuple

from .models import AnalysisSection, AnalysisStatus, SectionTable
from .runner import (
    install_hint_for,
    is_linux,
    is_root,
    run_command,
)

ProgressCallback = Optional[Callable[[str], None]]


def _truncate_lines(text: str, max_lines: int = 30, from_end: bool = True) -> str:
    """Ham çıktıyı rapor ve terminal okunabilirliği için güvenli satır sayısına kırpar."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    if not lines:
        return "(Çıktı boş)"
    if len(lines) <= max_lines:
        return "\n".join(lines)
    if from_end:
        omitted = len(lines) - max_lines
        return f"... ({omitted} satır kısaltıldı)\n" + "\n".join(lines[-max_lines:])
    omitted = len(lines) - max_lines
    return "\n".join(lines[:max_lines]) + f"\n... ({omitted} satır kısaltıldı)"


def _format_kb_to_mb_gb(kb_value: float) -> str:
    """KiB değerini okunaklı MiB / GiB metnine çevirir."""
    mb = kb_value / 1024.0
    if mb >= 1024.0:
        return f"{mb / 1024.0:.2f} GiB"
    return f"{mb:.1f} MiB"


def _read_text_file(path: str, max_bytes: int = 16384) -> Optional[str]:
    """Bir Linux /proc, /sys veya /var/log dosyasını yetki/IO hatasında çökmeden okur."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(max_bytes)
    except (OSError, PermissionError):
        return None


def _read_tail_lines(path: str, max_lines: int = 20) -> List[str]:
    """Okunabilir bir günlük dosyasının son satırlarını güvenli biçimde okur."""
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            lines = [line.strip() for line in handle if line.strip()]
        return lines[-max_lines:]
    except (OSError, PermissionError):
        return []


def _read_proc_vmstat() -> Dict[str, int]:
    """Linux /proc/vmstat içinden temel paging/swap sayaçlarını okur."""
    content = _read_text_file("/proc/vmstat", max_bytes=65536)
    if not content:
        return {}
    wanted = {
        "pgpgin",
        "pgpgout",
        "pswpin",
        "pswpout",
        "pgfault",
        "pgmajfault",
        "oom_kill",
    }
    stats: Dict[str, int] = {}
    for line in content.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in wanted:
            try:
                stats[parts[0]] = int(parts[1])
            except ValueError:
                pass
    return stats


# ---------------------------------------------------------------------------
# 1. DMESG ANALİZİ
# ---------------------------------------------------------------------------
def _collect_dmesg_fallback() -> Tuple[Dict[str, str], List[SectionTable], List[Tuple[str, str]], List[str]]:
    """dmesg yetkisiz veya eksik olduğunda alternatif/kısıtlı çekirdek bilgilerini toplar."""
    metrics: Dict[str, str] = {}
    tables: List[SectionTable] = []
    raw_outputs: List[Tuple[str, str]] = []
    notes: List[str] = []

    # 1) Herkese açık temel çekirdek / sanallaştırma dosyaları (/proc, /sys)
    kernel_info_rows: List[List[str]] = []
    proc_ver = _read_text_file("/proc/version", 512)
    if proc_ver:
        ver_line = proc_ver.strip().splitlines()[0]
        metrics["Çekirdek Sürümü (/proc/version)"] = ver_line[:110]
        kernel_info_rows.append(["Çekirdek Sürümü", ver_line[:140]])

    dmesg_restrict = _read_text_file("/proc/sys/kernel/dmesg_restrict", 64)
    if dmesg_restrict is not None:
        restrict_val = dmesg_restrict.strip()
        metrics["kernel.dmesg_restrict"] = (
            f"{restrict_val} (Root dışı erişim kısıtlı)" if restrict_val == "1" else restrict_val
        )
        kernel_info_rows.append(["kernel.dmesg_restrict", metrics["kernel.dmesg_restrict"]])

    product_name = _read_text_file("/sys/class/dmi/id/product_name", 256)
    if product_name:
        prod = product_name.strip()
        metrics["Donanım / Sanallaştırma"] = prod
        kernel_info_rows.append(["Sistem Modeli (DMI)", prod])

    cmdline = _read_text_file("/proc/cmdline", 512)
    if cmdline:
        kernel_info_rows.append(["Çekirdek Önyükleme Parametreleri", cmdline.strip()[:140]])

    if kernel_info_rows:
        tables.append(
            SectionTable(
                title="Kısıtlı Çekirdek Bilgisi (/proc & /sys - Root Gerektirmez)",
                headers=["Özellik", "Değer"],
                rows=kernel_info_rows,
            )
        )

    # 2) Alternatif olarak journalctl -k denenebilir (adm / systemd-journal grubu varsa çalışır)
    if shutil.which("journalctl"):
        jk_res = run_command(
            ["journalctl", "-k", "-b", "--no-pager", "-n", "20"],
            timeout=10,
            allow_noninteractive_sudo=False,
        )
        jk_lines = [
            line.strip()
            for line in (jk_res.stdout.splitlines() if jk_res.ok else [])
            if line.strip() and not line.strip().startswith("--")
        ]
        if jk_lines:
            notes.append(
                f"Alternatif kaynak olarak 'journalctl -k -b' üzerinden {len(jk_lines)} kısıtlı çekirdek kaydı okundu."
            )
            tables.append(
                SectionTable(
                    title="Alternatif Çekirdek Günlüğü (journalctl -k -b, son 12 kayıt)",
                    headers=["#", "Kayıt"],
                    rows=[[str(i), ln[:150]] for i, ln in enumerate(jk_lines[-12:], start=1)],
                )
            )
            raw_outputs.append(("Alternatif çıktı: journalctl -k -b", _truncate_lines(jk_res.stdout, 15)))
            return metrics, tables, raw_outputs, notes

    # 3) Okunabilen /var/log/kern.log veya /var/log/dmesg dosyası
    for log_path in ("/var/log/kern.log", "/var/log/dmesg"):
        tail_lines = _read_tail_lines(log_path, max_lines=12)
        if tail_lines:
            notes.append(
                f"Alternatif kaynak olarak '{log_path}' dosyasından son {len(tail_lines)} satır okundu."
            )
            tables.append(
                SectionTable(
                    title=f"Alternatif Çekirdek Günlüğü ({log_path})",
                    headers=["#", "Kayıt"],
                    rows=[[str(i), ln[:150]] for i, ln in enumerate(tail_lines, start=1)],
                )
            )
            raw_outputs.append((f"Alternatif çıktı: {log_path}", "\n".join(tail_lines)))
            break

    return metrics, tables, raw_outputs, notes


def analyze_dmesg() -> AnalysisSection:
    """Çekirdek (kernel) mesajlarını hata, uyarı ve sanallaştırma izleri için analiz eder."""
    dmesg_path = shutil.which("dmesg")
    if not dmesg_path:
        fb_metrics, fb_tables, fb_raw, fb_notes = _collect_dmesg_fallback() if is_linux() else ({}, [], [], [])
        warnings = ["'dmesg' komutu sistemde bulunamadı (shutil.which)."] + fb_notes
        recs = [install_hint_for("dmesg")]
        if not is_linux():
            recs.append("Bu analizi VirtualBox üzerindeki Ubuntu/Debian terminalinde çalıştırın.")
        return AnalysisSection(
            key="dmesg",
            title="Çekirdek Günlük Analizi (dmesg)",
            category="SysPulse",
            status=AnalysisStatus.MISSING_TOOL if is_linux() else AnalysisStatus.NOT_APPLICABLE,
            summary="'dmesg' kurulu değil; varsa kısıtlı sistem çekirdek bilgileri derlendi.",
            metrics=fb_metrics,
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            raw_outputs=fb_raw,
            command_used="dmesg (bulunamadı)",
        )

    cmd = ["dmesg", "-T", "--level=emerg,alert,crit,err,warn"]
    res = run_command(cmd, timeout=15, allow_noninteractive_sudo=True)

    # Eski dmesg sürümleri -T veya --level desteklemeyebilir; güvenli geri dönüş yap.
    if res.status == AnalysisStatus.ERROR and (
        "invalid option" in res.stderr.lower() or "unrecognized option" in res.stderr.lower()
    ):
        cmd = ["dmesg"]
        res = run_command(cmd, timeout=15, allow_noninteractive_sudo=True)

    if res.status in (AnalysisStatus.MISSING_TOOL, AnalysisStatus.PERMISSION_DENIED, AnalysisStatus.ERROR):
        fb_metrics, fb_tables, fb_raw, fb_notes = _collect_dmesg_fallback()
        warnings = [res.warning_tr or "dmesg çalıştırılamadı."] + fb_notes
        recs = [res.hint_tr] if res.hint_tr else []
        if res.status == AnalysisStatus.PERMISSION_DENIED:
            recs.append(
                "Ubuntu/Debian sistemlerinde 'kernel.dmesg_restrict=1' varsayılan olarak etkindir. "
                "Tam dmesg çıktısı için 'sudo python3 main.py' kullanın."
            )
        raw_outputs: List[Tuple[str, str]] = []
        if res.stderr.strip():
            raw_outputs.append(("dmesg hata çıktısı", _truncate_lines(res.stderr, 10)))
        raw_outputs.extend(fb_raw)

        summary = (
            "Root (sudo) yetkisi olmadığı için tam dmesg okunamadı; alternatif/kısıtlı çekirdek bilgileri gösteriliyor."
            if res.status == AnalysisStatus.PERMISSION_DENIED and (fb_tables or fb_metrics)
            else (res.warning_tr or "dmesg çıktısı alınamadı.")
        )
        return AnalysisSection(
            key="dmesg",
            title="Çekirdek Günlük Analizi (dmesg)",
            category="SysPulse",
            status=res.status,
            summary=summary,
            metrics=fb_metrics,
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            raw_outputs=raw_outputs,
            command_used=res.command_str,
        )

    lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    error_kw = re.compile(
        r"\b(err|error|fail|failed|crit|critical|panic|oom|out of memory|segfault|i/o error|call trace|bug)\b",
        re.IGNORECASE,
    )
    warn_kw = re.compile(r"\b(warn|warning|timeout|throttl|deprecated|corrupt|reset)\b", re.IGNORECASE)
    vbox_kw = re.compile(r"\b(vbox|virtualbox|vboxguest|vboxsf|hypervisor|kvm)\b", re.IGNORECASE)

    error_lines: List[str] = []
    warn_lines: List[str] = []
    vbox_lines: List[str] = []

    for line in lines:
        if error_kw.search(line):
            error_lines.append(line)
        elif warn_kw.search(line):
            warn_lines.append(line)
        if vbox_kw.search(line):
            vbox_lines.append(line)

    warnings = []
    recommendations = []
    status = AnalysisStatus.OK

    if error_lines:
        status = AnalysisStatus.WARNING
        warnings.append(
            f"Çekirdek günlüğünde {len(error_lines)} adet hata/kritik düzeyinde kayıt tespit edildi."
        )
        if any("oom" in l.lower() or "out of memory" in l.lower() for l in error_lines):
            recommendations.append(
                "OOM (Bellek Yetersizliği) kaydı saptandı: VirtualBox sanal makinesine daha fazla RAM veya swap alanı ayırın."
            )
        if any("i/o error" in l.lower() for l in error_lines):
            recommendations.append(
                "Disk I/O hatası tespit edildi: Sanal disk (.vdi/.vmdk) bütünlüğünü ve dosya sistemini kontrol edin."
            )
    elif warn_lines:
        status = AnalysisStatus.WARNING
        warnings.append(f"Çekirdek günlüğünde {len(warn_lines)} adet uyarı kaydı bulundu.")

    if not warnings:
        summary = "Çekirdek günlüğünde kritik bir hata veya uyarı tespit edilmedi."
    else:
        summary = (
            f"Toplam {len(lines)} çekirdek uyarı/hata satırı incelendi; "
            f"{len(error_lines)} hata ve {len(warn_lines)} uyarı bulundu."
        )

    highlighted = (error_lines[-10:] + warn_lines[-5:]) if (error_lines or warn_lines) else lines[-10:]
    rows = [[str(idx), entry[:160]] for idx, entry in enumerate(highlighted, start=1)]

    tables = [
        SectionTable(
            title="Öne Çıkan Çekirdek Kayıtları (Son Kayıtlar)",
            headers=["#", "Çekirdek Mesajı"],
            rows=rows,
            empty_message="Hata veya uyarı düzeyinde çekirdek kaydı bulunamadı.",
        )
    ]

    metrics = {
        "İncelenen Satır": str(len(lines)),
        "Hata / Kritik Kayıt": str(len(error_lines)),
        "Uyarı Kaydı": str(len(warn_lines)),
        "VirtualBox / Sanallaştırma İzi": str(len(vbox_lines)),
        "Çalışma Süresi": f"{res.duration_sec} sn",
    }

    return AnalysisSection(
        key="dmesg",
        title="Çekirdek Günlük Analizi (dmesg)",
        category="SysPulse",
        status=status,
        summary=summary,
        metrics=metrics,
        warnings=warnings,
        recommendations=recommendations,
        tables=tables,
        raw_outputs=[("dmesg çıktısı (son 25 satır)", _truncate_lines(res.stdout, 25))],
        command_used=res.command_str,
    )


# ---------------------------------------------------------------------------
# 2. JOURNALCTL ANALİZİ
# ---------------------------------------------------------------------------
def _collect_journalctl_fallback() -> Tuple[List[SectionTable], List[Tuple[str, str]], List[str]]:
    """journalctl yetkisiz/eksik olduğunda kullanıcı günlükleri veya /var/log/syslog yedeğini okur."""
    tables: List[SectionTable] = []
    raw_outputs: List[Tuple[str, str]] = []
    notes: List[str] = []

    if shutil.which("journalctl"):
        user_res = run_command(
            ["journalctl", "--user", "-b", "--no-pager", "-n", "20"],
            timeout=10,
            allow_noninteractive_sudo=False,
        )
        user_lines = [
            ln.strip()
            for ln in (user_res.stdout.splitlines() if user_res.ok else [])
            if ln.strip() and not ln.strip().startswith("--")
        ]
        if user_lines:
            notes.append(
                f"Kısıtlı çıktı: 'journalctl --user -b' üzerinden kendi oturumunuza ait {len(user_lines)} kayıt alındı."
            )
            tables.append(
                SectionTable(
                    title="Kısıtlı Oturum Günlükleri (journalctl --user -b)",
                    headers=["#", "Günlük Satırı"],
                    rows=[[str(i), ln[:150]] for i, ln in enumerate(user_lines[-12:], start=1)],
                )
            )
            raw_outputs.append(("Alternatif çıktı: journalctl --user -b", _truncate_lines(user_res.stdout, 15)))
            return tables, raw_outputs, notes

    for log_path in ("/var/log/syslog", "/var/log/messages"):
        tail_lines = _read_tail_lines(log_path, max_lines=12)
        if tail_lines:
            notes.append(f"Alternatif kaynak olarak '{log_path}' son {len(tail_lines)} satırı okundu.")
            tables.append(
                SectionTable(
                    title=f"Alternatif Sistem Günlüğü ({log_path})",
                    headers=["#", "Günlük Satırı"],
                    rows=[[str(i), ln[:150]] for i, ln in enumerate(tail_lines, start=1)],
                )
            )
            raw_outputs.append((f"Alternatif çıktı: {log_path}", "\n".join(tail_lines)))
            break

    return tables, raw_outputs, notes


def analyze_journalctl() -> AnalysisSection:
    """Systemd günlüklerinden mevcut açılıştaki hata, uyarı ve sorunlu servisleri analiz eder."""
    journal_path = shutil.which("journalctl")
    if not journal_path:
        fb_tables, fb_raw, fb_notes = _collect_journalctl_fallback() if is_linux() else ([], [], [])
        warnings = ["'journalctl' komutu sistemde bulunamadı (shutil.which)."] + fb_notes
        recs = [install_hint_for("journalctl")]
        if not is_linux():
            recs.append("Bu analizi VirtualBox üzerindeki Ubuntu/Debian terminalinde çalıştırın.")
        return AnalysisSection(
            key="journalctl",
            title="Systemd Günlük Analizi (journalctl)",
            category="SysPulse",
            status=AnalysisStatus.MISSING_TOOL if is_linux() else AnalysisStatus.NOT_APPLICABLE,
            summary="'journalctl' kurulu değil veya bu sistemde systemd bulunmuyor.",
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            raw_outputs=fb_raw,
            command_used="journalctl (bulunamadı)",
        )

    err_cmd = ["journalctl", "-b", "-p", "err..emerg", "--no-pager", "-n", "50"]
    err_res = run_command(err_cmd, timeout=15, allow_noninteractive_sudo=True)

    if err_res.status in (AnalysisStatus.MISSING_TOOL, AnalysisStatus.PERMISSION_DENIED, AnalysisStatus.ERROR):
        fb_tables, fb_raw, fb_notes = _collect_journalctl_fallback()
        warnings = [err_res.warning_tr or "journalctl başarısız oldu."] + fb_notes
        recs = [err_res.hint_tr] if err_res.hint_tr else []
        if err_res.status == AnalysisStatus.PERMISSION_DENIED:
            recs.append(
                "Kullanıcınızı 'systemd-journal' veya 'adm' grubuna ekleyebilirsiniz: "
                "sudo usermod -aG systemd-journal,adm $USER"
            )
        raw_outputs: List[Tuple[str, str]] = []
        if err_res.stderr.strip():
            raw_outputs.append(("journalctl hata çıktısı", _truncate_lines(err_res.stderr, 10)))
        raw_outputs.extend(fb_raw)

        summary = (
            "Sistem günlükleri için yetki yetersiz; mevcutsa kullanıcı oturum günlükleri (kısıtlı çıktı) gösteriliyor."
            if err_res.status == AnalysisStatus.PERMISSION_DENIED and fb_tables
            else (err_res.warning_tr or "journalctl çalıştırılamadı.")
        )
        return AnalysisSection(
            key="journalctl",
            title="Systemd Günlük Analizi (journalctl)",
            category="SysPulse",
            status=err_res.status,
            summary=summary,
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            raw_outputs=raw_outputs,
            command_used=err_res.command_str,
        )

    warn_res = run_command(
        ["journalctl", "-b", "-p", "warning", "--no-pager", "-n", "30"],
        timeout=15,
        allow_noninteractive_sudo=True,
    )

    err_lines = [
        line.strip()
        for line in err_res.stdout.splitlines()
        if line.strip() and not line.strip().startswith("--")
    ]
    warn_lines = [
        line.strip()
        for line in (warn_res.stdout.splitlines() if warn_res.ok else [])
        if line.strip() and not line.strip().startswith("--")
    ]

    # Sınırlı kullanıcı uyarısı kontrolü (journalctl exit 0 olsa bile stderr'de hint verir)
    limited_visibility = (
        "not seeing messages from other users" in err_res.stderr.lower()
        or "no journal files were opened due to insufficient permissions" in err_res.stderr.lower()
    )

    # En çok hata üreten servis/birimleri çıkar: "Dec 19 13:05:10 host sshd[123]: msg"
    unit_counter: Counter[str] = Counter()
    unit_pattern = re.compile(r"^\S+\s+\d+\s+\d{2}:\d{2}:\d{2}\s+\S+\s+([^\s:\[]+)")
    for line in err_lines:
        match = unit_pattern.match(line)
        if match:
            unit_counter[match.group(1)] += 1

    # Opsiyonel: başarısız systemd servislerini kontrol et
    failed_units: List[str] = []
    if shutil.which("systemctl"):
        sc_res = run_command(
            ["systemctl", "--failed", "--no-legend", "--no-pager"],
            timeout=10,
            allow_noninteractive_sudo=False,
        )
        if sc_res.ok:
            for line in sc_res.stdout.splitlines():
                stripped = line.strip()
                if stripped:
                    failed_units.append(stripped.split()[0])

    warnings = []
    recommendations = []
    status = AnalysisStatus.OK

    if limited_visibility and not is_root():
        status = AnalysisStatus.WARNING
        warnings.append(
            "Kısıtlı yetki: Standart kullanıcı yalnızca kendi oturum günlüklerini görebiliyor; "
            "sistem geneli günlükler eksik olabilir."
        )
        recommendations.append(
            "Tüm sistem günlüklerini görmek için 'sudo python3 main.py' kullanın veya "
            "'sudo usermod -aG systemd-journal,adm $USER' ile yetki verin."
        )

    if err_lines:
        status = AnalysisStatus.WARNING
        warnings.append(f"Mevcut açılışta {len(err_lines)} adet hata/kritik (err..emerg) kaydı bulundu.")
        recommendations.append("Hata üreten servisleri incelemek için: journalctl -u <servis_adı> -b")

    if failed_units:
        status = AnalysisStatus.WARNING
        warnings.append(
            f"Başarısız (failed) durumda {len(failed_units)} systemd servisi var: {', '.join(failed_units[:5])}"
        )
        recommendations.append("Başarısız servis detayları için: systemctl status <servis_adı>")

    if not warnings:
        summary = "Mevcut açılışta kritik systemd hatası veya başarısız servis tespit edilmedi."
    else:
        summary = (
            f"Mevcut açılışta {len(err_lines)} hata kaydı, {len(warn_lines)} uyarı kaydı ve "
            f"{len(failed_units)} başarısız servis tespit edildi."
        )

    top_units_rows = [[unit, str(count)] for unit, count in unit_counter.most_common(8)]
    recent_err_rows = [[str(i), line[:160]] for i, line in enumerate(err_lines[-12:], start=1)]

    tables = [
        SectionTable(
            title="En Çok Hata Üreten Servisler / Bileşenler",
            headers=["Servis / Bileşen", "Hata Sayısı"],
            rows=top_units_rows,
            empty_message="Hata üreten servis kaydı bulunamadı.",
        ),
        SectionTable(
            title="Son Hata Kayıtları (err..emerg)",
            headers=["#", "Günlük Satırı"],
            rows=recent_err_rows,
            empty_message="Bu açılışta err..emerg düzeyinde kayıt yok.",
        ),
    ]

    metrics = {
        "Hata/Kritik Kayıt (err..emerg)": str(len(err_lines)),
        "Uyarı Kaydı (warning)": str(len(warn_lines)),
        "Başarısız Systemd Servisi": str(len(failed_units)),
        "Görünürlük": "Kısıtlı (standart kullanıcı)" if limited_visibility else "Tam",
    }

    return AnalysisSection(
        key="journalctl",
        title="Systemd Günlük Analizi (journalctl)",
        category="SysPulse",
        status=status,
        summary=summary,
        metrics=metrics,
        warnings=warnings,
        recommendations=recommendations,
        tables=tables,
        raw_outputs=[("journalctl -b -p err..emerg (son 20 satır)", _truncate_lines(err_res.stdout, 20))],
        command_used=err_res.command_str,
    )


# ---------------------------------------------------------------------------
# 3. HTOP & SÜREÇ / KAYNAK ANALİZİ
# ---------------------------------------------------------------------------
def _read_proc_meminfo() -> Dict[str, int]:
    """Linux /proc/meminfo dosyasından temel bellek metriklerini (KiB) okur."""
    content = _read_text_file("/proc/meminfo", max_bytes=32768)
    if not content:
        return {}
    info: Dict[str, int] = {}
    for line in content.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            key = parts[0][:-1]
            try:
                info[key] = int(parts[1])
            except ValueError:
                pass
    return info


def _read_proc_load_and_uptime() -> Tuple[str, str]:
    """Linux /proc/loadavg ve /proc/uptime dosyalarından yük ve çalışma süresini okur."""
    load_str = "bilinmiyor"
    uptime_str = "bilinmiyor"

    load_raw = _read_text_file("/proc/loadavg", 256)
    if load_raw:
        parts = load_raw.split()
        if len(parts) >= 3:
            load_str = f"{parts[0]}, {parts[1]}, {parts[2]} (1dk, 5dk, 15dk)"

    uptime_raw = _read_text_file("/proc/uptime", 256)
    if uptime_raw:
        try:
            seconds = float(uptime_raw.split()[0])
            days = int(seconds // 86400)
            hours = int((seconds % 86400) // 3600)
            minutes = int((seconds % 3600) // 60)
            if days > 0:
                uptime_str = f"{days} gün {hours} saat {minutes} dk"
            else:
                uptime_str = f"{hours} saat {minutes} dk"
        except (ValueError, IndexError):
            pass

    return load_str, uptime_str


def _parse_ps_output(stdout: str) -> List[List[str]]:
    """`ps -eo pid,user,%cpu,%mem,stat,comm` çıktısını tablo satırlarına çevirir."""
    rows: List[List[str]] = []
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if len(lines) <= 1:
        return rows
    for line in lines[1:]:
        parts = line.split(None, 5)
        if len(parts) == 6:
            rows.append(parts)
    return rows


def analyze_htop() -> AnalysisSection:
    """htop kurulumunu shutil.which() ile kontrol eder ve CPU/RAM/süreç anlık analizini üretir.

    `htop` etkileşimli (ncurses/TUI) bir araç olduğu için tablo ve log çıktıları
    `/proc` ve `ps` (ve varsa `top -b -n 1`) üzerinden güvenli biçimde derlenir;
    canlı `htop` ise menüden ayrıca başlatılabilir.
    """
    htop_path = shutil.which("htop")
    ps_path = shutil.which("ps")
    htop_version = "Kurulu değil"
    warnings: List[str] = []
    recommendations: List[str] = []

    if htop_path:
        ver_res = run_command(["htop", "--version"], timeout=5)
        if ver_res.ok and ver_res.stdout.strip():
            htop_version = ver_res.stdout.strip().splitlines()[0]
        else:
            htop_version = f"Kurulu ({htop_path})"
    else:
        warnings.append(
            "'htop' komutu sistemde kurulu değil (shutil.which). "
            "Alternatif olarak Linux /proc ve ps üzerinden süreç/kaynak analizi derlendi."
        )
        recommendations.append(install_hint_for("htop"))

    if not is_linux() and not ps_path:
        return AnalysisSection(
            key="htop",
            title="Süreç ve Kaynak Analizi (htop / ps)",
            category="SysPulse",
            status=AnalysisStatus.NOT_APPLICABLE if not htop_path else AnalysisStatus.WARNING,
            summary="Bu ortam Linux olmadığı için htop/süreç analizi çalıştırılamadı.",
            warnings=warnings + ["Linux süreç araçları (htop, ps, /proc) bu ortamda mevcut değil."],
            recommendations=recommendations + ["Analizi VirtualBox Ubuntu/Debian terminalinde çalıştırın."],
            command_used="htop (bulunamadı)",
        )

    mem = _read_proc_meminfo()
    load_str, uptime_str = _read_proc_load_and_uptime()
    cpu_count = os.cpu_count() or 1

    metrics: Dict[str, str] = {
        "htop Durumu": htop_version,
        "CPU Çekirdek Sayısı": str(cpu_count),
        "Load Average": load_str,
        "Çalışma Süresi (Uptime)": uptime_str,
    }

    mem_usage_pct: Optional[float] = None
    if mem.get("MemTotal", 0) > 0:
        mem_total = mem["MemTotal"]
        mem_avail = mem.get("MemAvailable", mem.get("MemFree", 0))
        mem_used = max(0, mem_total - mem_avail)
        mem_usage_pct = (mem_used / mem_total) * 100.0
        metrics["Bellek (RAM)"] = (
            f"{_format_kb_to_mb_gb(mem_used)} / {_format_kb_to_mb_gb(mem_total)} "
            f"(%{mem_usage_pct:.1f} kullanımda)"
        )

        swap_total = mem.get("SwapTotal", 0)
        swap_free = mem.get("SwapFree", 0)
        if swap_total > 0:
            swap_used = max(0, swap_total - swap_free)
            swap_pct = (swap_used / swap_total) * 100.0
            metrics["Swap Kullanımı"] = (
                f"{_format_kb_to_mb_gb(swap_used)} / {_format_kb_to_mb_gb(swap_total)} "
                f"(%{swap_pct:.1f})"
            )
            if swap_pct >= 50.0:
                warnings.append(f"Swap kullanımı yüksek (%{swap_pct:.1f}). Bellek baskısı yaşanıyor olabilir.")
        else:
            metrics["Swap Kullanımı"] = "Tanımlı değil (0 MiB)"

    if mem_usage_pct is not None and mem_usage_pct >= 85.0:
        warnings.append(f"RAM kullanımı kritik seviyeye yakın (%{mem_usage_pct:.1f}).")
        recommendations.append(
            "En çok bellek tüketen süreçleri inceleyin veya VirtualBox RAM tahsisini artırın."
        )

    # Load average uyarısı
    try:
        load_1m = float(load_str.split(",")[0])
        if load_1m > cpu_count * 1.25:
            warnings.append(
                f"1 dakikalık sistem yükü ({load_1m:.2f}), CPU çekirdek sayısının ({cpu_count}) üzerinde."
            )
            recommendations.append("CPU darboğazı için en çok işlemci tüketen süreçleri kontrol edin.")
    except (ValueError, IndexError):
        pass

    cpu_rows: List[List[str]] = []
    mem_rows: List[List[str]] = []
    raw_outputs: List[Tuple[str, str]] = []
    ps_ok = False

    if ps_path:
        ps_cpu = run_command(
            ["ps", "-eo", "pid,user,%cpu,%mem,stat,comm", "--sort=-%cpu"],
            timeout=10,
        )
        ps_mem = run_command(
            ["ps", "-eo", "pid,user,%cpu,%mem,stat,comm", "--sort=-%mem"],
            timeout=10,
        )
        ps_ok = ps_cpu.ok
        if ps_cpu.ok:
            cpu_rows = _parse_ps_output(ps_cpu.stdout)[:10]
            raw_outputs.append(("En yoğun süreçler (ps --sort=-%cpu)", _truncate_lines(ps_cpu.stdout, 16, from_end=False)))
        elif ps_cpu.warning_tr:
            warnings.append(ps_cpu.warning_tr)
        if ps_mem.ok:
            mem_rows = _parse_ps_output(ps_mem.stdout)[:10]
    else:
        warnings.append("'ps' komutu bulunamadı; süreç tablosu oluşturulamadı.")
        recommendations.append(install_hint_for("ps"))

    if shutil.which("top"):
        top_res = run_command(["top", "-b", "-n", "1"], timeout=10)
        if top_res.ok:
            raw_outputs.append(("top -b -n 1 sistem özeti (ilk 15 satır)", _truncate_lines(top_res.stdout, 15, from_end=False)))

    if not htop_path and not ps_ok:
        status = AnalysisStatus.MISSING_TOOL
    elif warnings:
        status = AnalysisStatus.WARNING
    else:
        status = AnalysisStatus.OK

    summary = (
        f"htop: {'kurulu' if htop_path else 'eksik'} | "
        f"CPU çekirdeği: {cpu_count} | Yük: {load_str} | "
        f"RAM: {metrics.get('Bellek (RAM)', 'okunamadı')}."
    )

    tables = [
        SectionTable(
            title="En Çok CPU Tüketen İlk 10 Süreç",
            headers=["PID", "Kullanıcı", "%CPU", "%MEM", "Durum", "Komut"],
            rows=cpu_rows,
            empty_message="Süreç listesi alınamadı.",
        ),
        SectionTable(
            title="En Çok Bellek (RAM) Tüketen İlk 10 Süreç",
            headers=["PID", "Kullanıcı", "%CPU", "%MEM", "Durum", "Komut"],
            rows=mem_rows,
            empty_message="Süreç listesi alınamadı.",
        ),
    ]

    return AnalysisSection(
        key="htop",
        title="Süreç ve Kaynak Analizi (htop / ps)",
        category="SysPulse",
        status=status,
        summary=summary,
        metrics=metrics,
        warnings=warnings,
        recommendations=recommendations,
        tables=tables,
        raw_outputs=raw_outputs,
        command_used="htop --version + ps -eo pid,user,%cpu,%mem,stat,comm",
    )


def launch_interactive_htop() -> Tuple[bool, str]:
    """Kullanıcı isterse canlı etkileşimli htop arayüzünü terminalde başlatır."""
    if not shutil.which("htop"):
        return False, f"'htop' kurulu değil. {install_hint_for('htop')}"
    try:
        subprocess.run(["htop"], check=False, shell=False)
        return True, "htop oturumu sonlandırıldı, menüye dönüldü."
    except FileNotFoundError:
        return False, f"'htop' komutu bulunamadı. {install_hint_for('htop')}"
    except PermissionError:
        return False, "htop çalıştırılırken yetki hatası oluştu."
    except subprocess.TimeoutExpired:
        return False, "htop oturumu zaman aşımına uğradı."
    except OSError as exc:
        return False, f"htop başlatılamadı: {exc}"


# ---------------------------------------------------------------------------
# 4. VMSTAT ANALİZİ
# ---------------------------------------------------------------------------
def parse_vmstat_output(stdout: str) -> Tuple[List[str], List[Dict[str, str]]]:
    """`vmstat 1 3` çıktısındaki sütun başlıklarını ve sayısal örnek satırlarını ayrıştırır."""
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    headers: List[str] = []
    samples: List[Dict[str, str]] = []

    for line in lines:
        tokens = line.split()
        if not tokens:
            continue
        if tokens[0] == "r" and "b" in tokens and "free" in tokens:
            headers = tokens
            continue
        if headers and len(tokens) == len(headers) and all(
            re.fullmatch(r"-?\d+", tok) for tok in tokens
        ):
            samples.append(dict(zip(headers, tokens)))

    return headers, samples


def _collect_vmstat_fallback() -> Tuple[Dict[str, str], List[SectionTable], List[str]]:
    """vmstat eksik/hatalı olduğunda /proc/meminfo, /proc/vmstat ve /proc/loadavg üzerinden kısıtlı özet üretir."""
    metrics: Dict[str, str] = {}
    tables: List[SectionTable] = []
    notes: List[str] = []

    mem = _read_proc_meminfo()
    pvm = _read_proc_vmstat()
    load_str, _uptime = _read_proc_load_and_uptime()

    rows: List[List[str]] = []
    if mem.get("MemTotal", 0) > 0:
        rows.append(["Toplam Bellek (MemTotal)", _format_kb_to_mb_gb(mem["MemTotal"])])
        rows.append(["Kullanılabilir Bellek (MemAvailable)", _format_kb_to_mb_gb(mem.get("MemAvailable", mem.get("MemFree", 0)))])
        rows.append(["Önbellek (Cached)", _format_kb_to_mb_gb(mem.get("Cached", 0))])
        rows.append(["Toplam / Boş Swap", f"{_format_kb_to_mb_gb(mem.get('SwapTotal', 0))} / {_format_kb_to_mb_gb(mem.get('SwapFree', 0))}"])
        metrics["Kullanılabilir Bellek"] = _format_kb_to_mb_gb(mem.get("MemAvailable", mem.get("MemFree", 0)))

    if pvm:
        rows.append(["Sayfa Okuma / Yazma (pgpgin/pgpgout)", f"{pvm.get('pgpgin', 0)} / {pvm.get('pgpgout', 0)}"])
        rows.append(["Swap Giriş / Çıkış (pswpin/pswpout)", f"{pvm.get('pswpin', 0)} / {pvm.get('pswpout', 0)}"])
        rows.append(["Büyük Sayfa Hatası (pgmajfault)", str(pvm.get("pgmajfault", 0))])
        metrics["Swap Giriş/Çıkış (Kümülatif)"] = f"{pvm.get('pswpin', 0)} / {pvm.get('pswpout', 0)}"

    if load_str != "bilinmiyor":
        rows.append(["Sistem Yükü (Load Average)", load_str])
        metrics["Load Average"] = load_str

    if rows:
        notes.append("Alternatif olarak /proc/meminfo ve /proc/vmstat üzerinden kısıtlı bellek/paging özeti derlendi.")
        tables.append(
            SectionTable(
                title="Alternatif Bellek ve Paging Özeti (/proc/meminfo & /proc/vmstat)",
                headers=["Metrik", "Değer"],
                rows=rows,
            )
        )

    return metrics, tables, notes


def analyze_vmstat() -> AnalysisSection:
    """vmstat ile bellek, swap, paging, context switch ve CPU darboğazlarını analiz eder."""
    vmstat_path = shutil.which("vmstat")
    if not vmstat_path:
        fb_metrics, fb_tables, fb_notes = _collect_vmstat_fallback() if is_linux() else ({}, [], [])
        warnings = ["'vmstat' komutu sistemde bulunamadı (shutil.which)."] + fb_notes
        recs = [install_hint_for("vmstat")]
        if not is_linux():
            recs.append("Bu analizi VirtualBox Ubuntu/Debian terminalinde çalıştırın.")
        return AnalysisSection(
            key="vmstat",
            title="Sanal Bellek ve CPU Analizi (vmstat)",
            category="SysPulse",
            status=AnalysisStatus.MISSING_TOOL if is_linux() else AnalysisStatus.NOT_APPLICABLE,
            summary="'vmstat' kurulu değil; varsa /proc üzerinden kısıtlı bellek özeti gösteriliyor.",
            metrics=fb_metrics,
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            command_used="vmstat (bulunamadı)",
        )

    res = run_command(["vmstat", "1", "3"], timeout=15)
    if not res.ok:
        fb_metrics, fb_tables, fb_notes = _collect_vmstat_fallback()
        recs = [res.hint_tr] if res.hint_tr else []
        return AnalysisSection(
            key="vmstat",
            title="Sanal Bellek ve CPU Analizi (vmstat)",
            category="SysPulse",
            status=res.status,
            summary=res.warning_tr or "vmstat çalıştırılamadı.",
            metrics=fb_metrics,
            warnings=[res.warning_tr or "vmstat başarısız oldu."] + fb_notes,
            recommendations=recs,
            tables=fb_tables,
            command_used=res.command_str,
            raw_outputs=[("vmstat hata çıktısı", _truncate_lines(res.stderr, 15))] if res.stderr.strip() else [],
        )

    headers, samples = parse_vmstat_output(res.stdout)
    warnings: List[str] = []
    recommendations: List[str] = []
    metrics: Dict[str, str] = {}

    if not samples:
        return AnalysisSection(
            key="vmstat",
            title="Sanal Bellek ve CPU Analizi (vmstat)",
            category="SysPulse",
            status=AnalysisStatus.WARNING,
            summary="vmstat çalıştı ancak beklenen sayısal örnek satırları ayrıştırılamadı.",
            warnings=["vmstat çıktı biçimi beklenenden farklı."],
            command_used=res.command_str,
            raw_outputs=[("vmstat ham çıktısı", _truncate_lines(res.stdout, 20))],
        )

    # İlk satır boot ortalamasıdır; anlık analiz için son satırları (örnek 2..N) kullan.
    live_samples = samples[1:] if len(samples) > 1 else samples
    latest = live_samples[-1]

    def _avg_int(key: str) -> float:
        vals = [int(s[key]) for s in live_samples if key in s]
        return sum(vals) / len(vals) if vals else 0.0

    cpu_count = os.cpu_count() or 1
    avg_r = _avg_int("r")
    avg_b = _avg_int("b")
    avg_si = _avg_int("si")
    avg_so = _avg_int("so")
    avg_us = _avg_int("us")
    avg_sy = _avg_int("sy")
    avg_id = _avg_int("id")
    avg_wa = _avg_int("wa")
    avg_st = _avg_int("st")

    metrics = {
        "Çalışabilir Süreç (r)": f"{avg_r:.1f} (CPU çekirdeği: {cpu_count})",
        "I/O Bekleyen Süreç (b)": f"{avg_b:.1f}",
        "Boş Bellek (free)": _format_kb_to_mb_gb(float(latest.get("free", "0"))),
        "Önbellek (cache)": _format_kb_to_mb_gb(float(latest.get("cache", "0"))),
        "Swap Giriş/Çıkış (si/so)": f"{avg_si:.1f} / {avg_so:.1f} KB/sn",
        "CPU Dağılımı (us / sy / id / wa)": f"%{avg_us:.0f} / %{avg_sy:.0f} / %{avg_id:.0f} / %{avg_wa:.0f}",
        "Context Switch (cs)": f"{_avg_int('cs'):.0f} /sn",
    }
    if "st" in latest:
        metrics["Host Çalınan CPU (st)"] = f"%{avg_st:.0f}"

    if avg_r > cpu_count:
        warnings.append(
            f"CPU kuyruğu yüksek (r={avg_r:.1f} > {cpu_count} çekirdek). İşlemci darboğazı oluşabilir."
        )
        recommendations.append("CPU tüketen süreçleri htop/ps bölümünden kontrol edin veya VM vCPU sayısını artırın.")
    if avg_b >= 2:
        warnings.append(f"Kesintisiz I/O bekleyen süreçler var (b={avg_b:.1f}). Disk gecikmesi yaşanıyor olabilir.")
    if avg_si > 0 or avg_so > 0:
        warnings.append(
            f"Aktif swap trafiği tespit edildi (si={avg_si:.1f}, so={avg_so:.1f} KB/sn). Fiziksel RAM yetersiz kalabilir."
        )
        recommendations.append("Bellek kullanımını azaltın veya VirtualBox VM RAM miktarını yükseltin.")
    if avg_wa >= 20:
        warnings.append(f"Yüksek CPU I/O beklemesi tespit edildi (wa=%{avg_wa:.0f}).")
        recommendations.append("Disk yoğunluğunu görmek için iotop analizini çalıştırın.")
    if avg_id < 15:
        warnings.append(f"CPU boşta kalma oranı çok düşük (id=%{avg_id:.0f}). Sistem yoğun yük altında.")
    if avg_st >= 5:
        warnings.append(
            f"Sanallaştırma CPU steal oranı yüksek (st=%{avg_st:.0f}). Ana makine (host) CPU kaynağı yetersiz olabilir."
        )

    status = AnalysisStatus.WARNING if warnings else AnalysisStatus.OK
    summary = (
        f"Anlık ortalama CPU boşta: %{avg_id:.0f}, I/O bekleme: %{avg_wa:.0f}, "
        f"swap trafiği: {avg_si:.0f}/{avg_so:.0f} KB/sn."
    )

    selected_cols = [
        c
        for c in ("r", "b", "swpd", "free", "cache", "si", "so", "bi", "bo", "cs", "us", "sy", "id", "wa")
        if c in headers
    ]
    table_rows = [
        [f"Örnek {idx}" + (" (Açılış Ort.)" if idx == 1 and len(samples) > 1 else "")]
        + [sample.get(col, "-") for col in selected_cols]
        for idx, sample in enumerate(samples, start=1)
    ]

    tables = [
        SectionTable(
            title="vmstat Ölçüm Örnekleri (1 sn aralıklı)",
            headers=["Örnek"] + selected_cols,
            rows=table_rows,
        )
    ]

    return AnalysisSection(
        key="vmstat",
        title="Sanal Bellek ve CPU Analizi (vmstat)",
        category="SysPulse",
        status=status,
        summary=summary,
        metrics=metrics,
        warnings=warnings,
        recommendations=recommendations,
        tables=tables,
        raw_outputs=[("vmstat 1 3 çıktısı", _truncate_lines(res.stdout, 15))],
        command_used=res.command_str,
    )


# ---------------------------------------------------------------------------
# 5. IOTOP ANALİZİ
# ---------------------------------------------------------------------------
def _read_proc_diskstats_fallback() -> List[List[str]]:
    """iotop eksik veya yetkisiz olduğunda /proc/diskstats üzerinden temel disk özetini okur."""
    rows: List[List[str]] = []
    content = _read_text_file("/proc/diskstats", max_bytes=65536)
    if not content:
        return rows
    # Ana blok aygıtları (sda, vda, nvme0n1 vb.) filtrele
    device_pattern = re.compile(r"^(sd[a-z]+|vd[a-z]+|hd[a-z]+|xvd[a-z]+|nvme\d+n\d+)$")
    try:
        for line in content.splitlines():
            parts = line.split()
            if len(parts) >= 14:
                dev_name = parts[2]
                if device_pattern.match(dev_name):
                    reads_completed = parts[3]
                    sectors_read = int(parts[5])
                    writes_completed = parts[7]
                    sectors_written = int(parts[9])
                    read_mb = (sectors_read * 512) / (1024 * 1024)
                    write_mb = (sectors_written * 512) / (1024 * 1024)
                    rows.append(
                        [
                            dev_name,
                            reads_completed,
                            f"{read_mb:.1f} MiB",
                            writes_completed,
                            f"{write_mb:.1f} MiB",
                        ]
                    )
    except ValueError:
        return []
    return rows


def _collect_iotop_fallback() -> Tuple[Dict[str, str], List[SectionTable], List[Tuple[str, str]], List[str]]:
    """iotop yetkisiz veya eksik olduğunda root gerektirmeyen alternatif disk G/Ç çıktısını toplar."""
    metrics: Dict[str, str] = {}
    tables: List[SectionTable] = []
    raw_outputs: List[Tuple[str, str]] = []
    notes: List[str] = []

    disk_rows = _read_proc_diskstats_fallback()
    if disk_rows:
        notes.append(
            "Alternatif/kısıtlı çıktı: Root gerektirmeyen /proc/diskstats kümülatif disk sayaçları eklendi."
        )
        metrics["İzlenen Blok Disk Sayısı (/proc/diskstats)"] = str(len(disk_rows))
        tables.append(
            SectionTable(
                title="Alternatif Disk Sayaçları (/proc/diskstats - Açılıştan İtibaren)",
                headers=["Disk", "Okuma İşlemi", "Toplam Okuma", "Yazma İşlemi", "Toplam Yazma"],
                rows=disk_rows,
            )
        )

    pvm = _read_proc_vmstat()
    if pvm:
        metrics["Toplam Disk Sayfa Okuma (pgpgin)"] = f"{pvm.get('pgpgin', 0)} KB"
        metrics["Toplam Disk Sayfa Yazma (pgpgout)"] = f"{pvm.get('pgpgout', 0)} KB"

    # Varsa iostat -dx 1 1 (root gerektirmez!)
    if shutil.which("iostat"):
        io_res = run_command(["iostat", "-dx", "1", "1"], timeout=10, allow_noninteractive_sudo=False)
        if io_res.ok and io_res.stdout.strip():
            notes.append("Alternatif araç olarak 'iostat -dx 1 1' çıktısı eklendi.")
            raw_outputs.append(("Alternatif çıktı: iostat -dx 1 1", _truncate_lines(io_res.stdout, 18)))

    # D (uninterruptible sleep / disk I/O bekleyen) durumundaki süreçleri kontrol et
    if shutil.which("ps"):
        ps_d = run_command(["ps", "-eo", "pid,user,stat,comm"], timeout=8, allow_noninteractive_sudo=False)
        if ps_d.ok:
            d_rows: List[List[str]] = []
            for line in ps_d.stdout.splitlines()[1:]:
                parts = line.split(None, 3)
                if len(parts) == 4 and "D" in parts[2]:
                    d_rows.append(parts)
            metrics["Disk I/O Bekleyen Süreç (D Durumu)"] = str(len(d_rows))
            if d_rows:
                tables.append(
                    SectionTable(
                        title="Disk I/O Bekleyen Süreçler (ps - D Durumu)",
                        headers=["PID", "Kullanıcı", "Durum", "Komut"],
                        rows=d_rows[:10],
                    )
                )

    return metrics, tables, raw_outputs, notes


def parse_iotop_output(stdout: str) -> Tuple[Dict[str, str], List[List[str]]]:
    """`iotop -b -n 2 -o` çıktısından toplam I/O özetini ve süreç satırlarını ayrıştırır."""
    totals: Dict[str, str] = {}
    proc_rows: List[List[str]] = []

    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("Total DISK READ"):
            totals["Toplam Disk Okuma / Yazma"] = line
            continue
        if line.startswith("Current DISK READ") or line.startswith("Actual DISK READ"):
            totals["Anlık Disk Okuma / Yazma"] = line
            continue
        if line.startswith("TID ") or line.startswith("PID "):
            continue
        # Örnek satır: "1234 be/4 root 0.00 B/s 12.34 K/s 0.00 % 1.20 % jbd2/sda1"
        match = re.match(
            r"^(\d+)\s+(\S+)\s+(\S+)\s+([\d.]+\s+\S+/s)\s+([\d.]+\s+\S+/s)\s+([\d.]+\s*%)\s+([\d.]+\s*%)\s+(.+)$",
            line,
        )
        if match:
            tid, _prio, user, disk_read, disk_write, _swapin, io_pct, command = match.groups()
            proc_rows.append([tid, user, disk_read, disk_write, io_pct, command[:60]])

    return totals, proc_rows


def analyze_iotop() -> AnalysisSection:
    """iotop ile disk G/Ç yapan süreçleri analiz eder; yetki/eksiklikte çökmeden uyarı ve yedek özet sunar."""
    iotop_path = shutil.which("iotop")
    if not iotop_path:
        fb_metrics, fb_tables, fb_raw, fb_notes = _collect_iotop_fallback() if is_linux() else ({}, [], [], [])
        warnings = ["'iotop' komutu sistemde bulunamadı (shutil.which)."] + fb_notes
        recs = [install_hint_for("iotop")]
        if not is_linux():
            recs.append("Bu analizi VirtualBox Ubuntu/Debian terminalinde sudo ile çalıştırın.")
        return AnalysisSection(
            key="iotop",
            title="Disk G/Ç Analizi (iotop)",
            category="SysPulse",
            status=AnalysisStatus.MISSING_TOOL if is_linux() else AnalysisStatus.NOT_APPLICABLE,
            summary="'iotop' kurulu değil; varsa root gerektirmeyen alternatif disk sayaçları gösteriliyor.",
            metrics=fb_metrics,
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            raw_outputs=fb_raw,
            command_used="iotop (bulunamadı)",
        )

    cmd = ["iotop", "-b", "-n", "2", "-o", "-qqq"]
    res = run_command(cmd, timeout=15, allow_noninteractive_sudo=True)

    # Bazı iotop-c sürümlerinde seçenek farklılığı olursa sade batch modunu dene
    if res.status == AnalysisStatus.ERROR and (
        "invalid option" in res.stderr.lower() or "unrecognized" in res.stderr.lower()
    ):
        cmd = ["iotop", "-b", "-n", "1"]
        res = run_command(cmd, timeout=15, allow_noninteractive_sudo=True)

    if not res.ok:
        fb_metrics, fb_tables, fb_raw, fb_notes = _collect_iotop_fallback()
        warnings = [res.warning_tr or "iotop çalıştırılamadı."] + fb_notes
        recs = [res.hint_tr] if res.hint_tr else []
        if res.status == AnalysisStatus.PERMISSION_DENIED:
            recs.append(
                "iotop, süreç bazlı disk G/Ç verisini çekirdek taskstats/netlink arayüzünden okuduğu için "
                "root yetkisi gerektirir: sudo python3 main.py"
            )

        raw_outputs: List[Tuple[str, str]] = []
        if res.stderr.strip():
            raw_outputs.append(("iotop hata çıktısı", _truncate_lines(res.stderr, 10)))
        raw_outputs.extend(fb_raw)

        summary = (
            "Root (sudo) yetkisi olmadığı için iotop çalıştırılamadı; alternatif disk sayaçları gösteriliyor."
            if res.status == AnalysisStatus.PERMISSION_DENIED and (fb_tables or fb_metrics)
            else (res.warning_tr or "iotop analizi tamamlanamadı.")
        )
        return AnalysisSection(
            key="iotop",
            title="Disk G/Ç Analizi (iotop)",
            category="SysPulse",
            status=res.status,
            summary=summary,
            metrics=fb_metrics,
            warnings=warnings,
            recommendations=recs,
            tables=fb_tables,
            command_used=res.command_str,
            raw_outputs=raw_outputs,
        )

    totals, proc_rows = parse_iotop_output(res.stdout)
    metrics: Dict[str, str] = {
        "Aktif G/Ç Süreci Sayısı": str(len(proc_rows)),
        **totals,
        "Çalışma Süresi": f"{res.duration_sec} sn",
    }

    summary = (
        f"iotop analizi tamamlandı; ölçüm penceresinde {len(proc_rows)} aktif disk G/Ç satırı yakalandı."
        if proc_rows
        else "iotop analizi tamamlandı; ölçüm anında yoğun aktif disk G/Ç yapan süreç gözlenmedi."
    )

    tables = [
        SectionTable(
            title="Aktif Disk G/Ç Yapan Süreçler (iotop)",
            headers=["TID/PID", "Kullanıcı", "Okuma", "Yazma", "IO%", "Komut"],
            rows=proc_rows[:15],
            empty_message="Ölçüm anında aktif disk G/Ç yapan süreç kaydedilmedi.",
        )
    ]

    return AnalysisSection(
        key="iotop",
        title="Disk G/Ç Analizi (iotop)",
        category="SysPulse",
        status=AnalysisStatus.OK,
        summary=summary,
        metrics=metrics,
        tables=tables,
        raw_outputs=[("iotop çıktısı (son 20 satır)", _truncate_lines(res.stdout, 20))],
        command_used=res.command_str,
    )


def run_all_syspulse(on_progress: ProgressCallback = None) -> List[AnalysisSection]:
    """Tüm SysPulse sistem analizlerini sırayla çalıştırır."""
    tasks = [
        ("dmesg çekirdek günlükleri analiz ediliyor...", analyze_dmesg),
        ("journalctl systemd günlükleri analiz ediliyor...", analyze_journalctl),
        ("htop / süreç ve bellek kaynakları analiz ediliyor...", analyze_htop),
        ("vmstat sanal bellek ve CPU metrikleri toplanıyor (~3 sn)...", analyze_vmstat),
        ("iotop disk G/Ç analizi yapılıyor...", analyze_iotop),
    ]
    results: List[AnalysisSection] = []
    for label, func in tasks:
        if on_progress:
            on_progress(label)
        results.append(func())
    return results

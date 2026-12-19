"""Güvenli komut yürütme, yetki ve eksik araç kontrol modülü.

Komut eksikliği, sudo/yetki hatası, zaman aşımı veya işletim sistemi
uyumsuzluğu durumlarında programın çökmesini engeller ve anlaşılır
Türkçe uyarılar üretir.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from typing import Dict, List, Optional, Sequence

from .models import AnalysisStatus, CommandResult

APT_PACKAGE_HINTS: Dict[str, str] = {
    "dmesg": "util-linux",
    "journalctl": "systemd",
    "htop": "htop",
    "vmstat": "procps",
    "top": "procps",
    "ps": "procps",
    "free": "procps",
    "iotop": "iotop",
    "iostat": "sysstat",
    "git": "git",
}

PERMISSION_ERROR_PATTERNS: tuple[str, ...] = (
    "operation not permitted",
    "permission denied",
    "read kernel buffer failed",
    "dmesg_restrict",
    "you must be root",
    "must be run as root",
    "need to be root",
    "requires root",
    "superuser",
    "insufficient permissions",
    "access denied",
    "netlink",
    "cap_net_admin",
    "eperm",
    "eacces",
    "sudo: a password is required",
    "sudo: a terminal is required",
    "cannot open /proc",
    "not authorized",
)


def is_linux() -> bool:
    """Çalışılan işletim sisteminin Linux olup olmadığını döndürür."""
    return platform.system().lower() == "linux"


def is_root() -> bool:
    """Mevcut kullanıcının root (UID 0) olup olmadığını döndürür."""
    geteuid = getattr(os, "geteuid", None)
    if callable(geteuid):
        try:
            return int(geteuid()) == 0
        except OSError:
            return False
    return False


def command_exists(tool_name: str) -> Optional[str]:
    """Verilen komutun PATH üzerinde kurulu yolunu döndürür."""
    return shutil.which(tool_name)


def apt_package_for(tool_name: str) -> str:
    """Verilen Linux komutu için Ubuntu/Debian apt paket adını döndürür."""
    return APT_PACKAGE_HINTS.get(tool_name, tool_name)


def install_hint_for(tool_name: str) -> str:
    """Ubuntu/Debian için net kurulum komutu önerisi üretir."""
    pkg = apt_package_for(tool_name)
    return f"Kurulum komutu (Ubuntu/Debian): sudo apt update && sudo apt install -y {pkg}"


def looks_like_permission_error(stderr: str, stdout: str = "") -> bool:
    """Komut çıktısında yetki/sudo hatası izi olup olmadığını kontrol eder."""
    combined = f"{stderr}\n{stdout}".lower()
    return any(pattern in combined for pattern in PERMISSION_ERROR_PATTERNS)


def _build_command_env(extra_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Çıktı ayrıştırmasının tutarlı olması için C locale ortamı hazırlar."""
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    if extra_env:
        env.update(extra_env)
    return env


def run_command(
    command: Sequence[str],
    *,
    timeout: int = 15,
    cwd: Optional[str] = None,
    allow_noninteractive_sudo: bool = False,
    extra_env: Optional[Dict[str, str]] = None,
) -> CommandResult:
    """Bir sistem komutunu güvenli biçimde çalıştırır.

    Asla `shell=True` kullanmaz ve yakalanmamış istisna fırlatmaz.
    Komut eksikse, yetki reddedilirse veya zaman aşımına uğrarsa
    anlaşılır Türkçe uyarı ve çözüm önerisi döndürür.
    """
    cmd_list = [str(part) for part in command]
    if not cmd_list:
        return CommandResult(
            command=[],
            returncode=None,
            stdout="",
            stderr="",
            status=AnalysisStatus.ERROR,
            warning_tr="Çalıştırılacak komut boş olamaz.",
        )

    tool_name = cmd_list[0]
    if not command_exists(tool_name):
        return CommandResult(
            command=cmd_list,
            returncode=None,
            stdout="",
            stderr="",
            status=AnalysisStatus.MISSING_TOOL,
            warning_tr=(
                f"'{tool_name}' komutu sistemde bulunamadı. "
                "Bu araç kurulu değil veya PATH içinde yer almıyor."
            ),
            hint_tr=install_hint_for(tool_name),
        )

    result = _execute_once(
        cmd_list,
        timeout=timeout,
        cwd=cwd,
        used_sudo=False,
        extra_env=extra_env,
    )

    # Yetki hatası alındıysa ve parolasız sudo izni varsa bir kez 'sudo -n' dene.
    if (
        result.status == AnalysisStatus.PERMISSION_DENIED
        and allow_noninteractive_sudo
        and not is_root()
        and command_exists("sudo")
    ):
        sudo_cmd = ["sudo", "-n", *cmd_list]
        sudo_result = _execute_once(
            sudo_cmd,
            timeout=timeout,
            cwd=cwd,
            used_sudo=True,
            extra_env=extra_env,
        )
        if sudo_result.ok:
            sudo_result.command = cmd_list
            return sudo_result
        # sudo -n de yetki/parola nedeniyle başarısız olursa orijinal net Türkçe mesajı koru.
        result.hint_tr = (
            f"Yönetici (root/sudo) yetkisi gerekiyor. "
            f"Programı 'sudo python3 main.py' ile çalıştırabilir veya "
            f"komutu manuel olarak 'sudo {' '.join(cmd_list)}' şeklinde deneyebilirsiniz."
        )

    return result


def _execute_once(
    cmd_list: List[str],
    *,
    timeout: int,
    cwd: Optional[str],
    used_sudo: bool,
    extra_env: Optional[Dict[str, str]] = None,
) -> CommandResult:
    """Tek bir subprocess.run çağrısını tüm istisnaları yakalayarak yürütür."""
    start = time.monotonic()
    tool_name = cmd_list[2] if used_sudo and len(cmd_list) > 2 else cmd_list[0]

    try:
        completed = subprocess.run(
            cmd_list,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
            env=_build_command_env(extra_env),
            shell=False,
        )
    except FileNotFoundError:
        return CommandResult(
            command=cmd_list,
            returncode=None,
            stdout="",
            stderr="",
            status=AnalysisStatus.MISSING_TOOL,
            duration_sec=round(time.monotonic() - start, 3),
            warning_tr=f"'{tool_name}' komutu bulunamadı.",
            hint_tr=install_hint_for(tool_name),
            used_sudo=used_sudo,
        )
    except PermissionError as exc:
        return CommandResult(
            command=cmd_list,
            returncode=None,
            stdout="",
            stderr=str(exc),
            status=AnalysisStatus.PERMISSION_DENIED,
            duration_sec=round(time.monotonic() - start, 3),
            warning_tr=f"'{tool_name}' komutunu çalıştırmak için yeterli yetki yok.",
            hint_tr="Programı 'sudo python3 main.py' ile yeniden çalıştırmayı deneyin.",
            used_sudo=used_sudo,
        )
    except subprocess.TimeoutExpired as exc:
        partial_out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        partial_err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return CommandResult(
            command=cmd_list,
            returncode=None,
            stdout=partial_out,
            stderr=partial_err,
            status=AnalysisStatus.ERROR,
            duration_sec=round(time.monotonic() - start, 3),
            warning_tr=(
                f"'{tool_name}' komutu {timeout} saniye içinde tamamlanamadı "
                "(zaman aşımı)."
            ),
            hint_tr="Sistem yoğun olabilir; komutu daha sonra tekrar çalıştırmayı deneyin.",
            used_sudo=used_sudo,
        )
    except subprocess.SubprocessError as exc:
        return CommandResult(
            command=cmd_list,
            returncode=None,
            stdout="",
            stderr=str(exc),
            status=AnalysisStatus.ERROR,
            duration_sec=round(time.monotonic() - start, 3),
            warning_tr=f"'{tool_name}' çalıştırılırken alt süreç hatası oluştu: {exc}",
            used_sudo=used_sudo,
        )
    except OSError as exc:
        return CommandResult(
            command=cmd_list,
            returncode=None,
            stdout="",
            stderr=str(exc),
            status=AnalysisStatus.ERROR,
            duration_sec=round(time.monotonic() - start, 3),
            warning_tr=f"'{tool_name}' çalıştırılırken işletim sistemi hatası oluştu: {exc}",
            used_sudo=used_sudo,
        )

    duration = round(time.monotonic() - start, 3)
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""

    if completed.returncode == 0:
        return CommandResult(
            command=cmd_list,
            returncode=0,
            stdout=stdout,
            stderr=stderr,
            status=AnalysisStatus.OK,
            duration_sec=duration,
            used_sudo=used_sudo,
        )

    if looks_like_permission_error(stderr, stdout):
        return CommandResult(
            command=cmd_list,
            returncode=completed.returncode,
            stdout=stdout,
            stderr=stderr,
            status=AnalysisStatus.PERMISSION_DENIED,
            duration_sec=duration,
            warning_tr=(
                f"'{tool_name}' komutu yetki/sudo hatası nedeniyle çalıştırılamadı."
            ),
            hint_tr=(
                "Yönetici yetkisi gerekiyor. Programı 'sudo python3 main.py' "
                "ile çalıştırabilir veya ilgili Linux grup yetkilerini tanımlayabilirsiniz."
            ),
            used_sudo=used_sudo,
        )

    short_err = (stderr.strip() or stdout.strip() or "Bilinmeyen hata").splitlines()[0][:220]
    return CommandResult(
        command=cmd_list,
        returncode=completed.returncode,
        stdout=stdout,
        stderr=stderr,
        status=AnalysisStatus.ERROR,
        duration_sec=duration,
        warning_tr=(
            f"'{tool_name}' komutu hata kodu {completed.returncode} ile sonlandı: {short_err}"
        ),
        used_sudo=used_sudo,
    )


def check_tool_readiness() -> List[Dict[str, str]]:
    """SysPulse & GitGuard için gerekli tüm araçların sistemdeki durumunu listeler."""
    tools = [
        ("dmesg", "Çekirdek mesajları (Ubuntu'da çoğu zaman sudo gerekir)"),
        ("journalctl", "Systemd günlükleri (adm / systemd-journal grubu veya sudo)"),
        ("htop", "Etkileşimli süreç/CPU/RAM izleyicisi"),
        ("vmstat", "Sanal bellek, swap ve CPU istatistikleri"),
        ("iotop", "Disk G/Ç analizi (root / sudo gerektirir)"),
        ("git", "Git depo, branch, commit ve merge analizi"),
    ]
    rows: List[Dict[str, str]] = []
    for tool, purpose in tools:
        path = shutil.which(tool)
        rows.append(
            {
                "tool": tool,
                "package": apt_package_for(tool),
                "installed": "Kurulu" if path else "Eksik",
                "path": path or "-",
                "purpose": purpose,
                "install_hint": "-" if path else install_hint_for(tool),
            }
        )
    return rows


def get_system_context() -> Dict[str, str]:
    """Rapor üst bilgisi için temel işletim sistemi ve kullanıcı bağlamını toplar."""
    user = "bilinmiyor"
    try:
        user = os.environ.get("SUDO_USER") or os.environ.get("USER") or os.getlogin()
    except OSError:
        user = os.environ.get("USERNAME", "bilinmiyor")

    effective_user = "root (sudo)" if is_root() else f"{user} (standart kullanıcı)"
    distro = _read_linux_distro() if is_linux() else platform.platform()

    return {
        "hostname": platform.node() or "bilinmiyor",
        "os": distro,
        "kernel": platform.release() or "bilinmiyor",
        "arch": platform.machine() or "bilinmiyor",
        "python": platform.python_version(),
        "user": effective_user,
    }


def _read_linux_distro() -> str:
    """/etc/os-release üzerinden Ubuntu/Debian dağıtım adını okur."""
    os_release = "/etc/os-release"
    if os.path.isfile(os_release):
        try:
            with open(os_release, "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return f"{platform.system()} {platform.release()}"

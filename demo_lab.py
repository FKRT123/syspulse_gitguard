#!/usr/bin/env python3
"""SysPulse & GitGuard — 12. Hafta Grup 10 Canlı İşletim Sistemleri Demo Laboratuvarı.

Bağımsız, tek dosyalık etkileşimli demo aracı (yalnızca Python 3 standart kütüphanesi).
Özellikler:
  [1] Canlı CPU Yük Testi (Stress Demo — htop / vmstat eş zamanlı gösterim)
  [2] Süreç Önceliği ve Planlama Gösterimi (nice 0 vs nice 19)
  [3] Rapor / Log Fark Karşılaştırıcısı (reports/ ve logs/ için renkli diff)
  [0] Çıkış
"""

from __future__ import annotations

import difflib
import glob
import multiprocessing
import os
import platform
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# TERMINAL RENK YARDIMCISI
# ---------------------------------------------------------------------------
class _Style:
    """TTY destekli ANSI renk yardımcısı (NO_COLOR veya boru hattında devre dışı kalır)."""

    def __init__(self) -> None:
        self.enabled = (
            hasattr(sys.stdout, "isatty")
            and sys.stdout.isatty()
            and "NO_COLOR" not in os.environ
        )

    def _wrap(self, code: str, text: str) -> str:
        if not self.enabled:
            return text
        return f"\033[{code}m{text}\033[0m"

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def yellow(self, text: str) -> str:
        return self._wrap("33", text)

    def red(self, text: str) -> str:
        return self._wrap("31", text)

    def magenta(self, text: str) -> str:
        return self._wrap("35", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)


STYLE = _Style()
BASE_DIR = Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# ORTAK YARDIMCILAR
# ---------------------------------------------------------------------------
def _safe_input(prompt: str) -> Optional[str]:
    """Kullanıcı girdisini Ctrl+C ve EOF durumlarında güvenli okur."""
    try:
        return input(prompt)
    except (KeyboardInterrupt, EOFError):
        print()
        return None


def _pause() -> None:
    _safe_input(STYLE.dim("\nDevam etmek için Enter tuşuna basın..."))


def _read_loadavg() -> Optional[str]:
    """Linux /proc/loadavg üzerinden 1, 5 ve 15 dakikalık sistem yükünü okur."""
    path = "/proc/loadavg"
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            parts = handle.read().split()
            if len(parts) >= 3:
                return f"{parts[0]} / {parts[1]} / {parts[2]}"
    except OSError:
        return None
    return None


def _ask_int(prompt: str, *, default: int, min_val: int, max_val: int) -> Optional[int]:
    """Belirli aralıkta güvenli tam sayı girdisi alır."""
    while True:
        raw = _safe_input(f"{prompt} [{default}]: ")
        if raw is None:
            return None
        text = raw.strip()
        if not text:
            return default
        try:
            val = int(text)
            if min_val <= val <= max_val:
                return val
            print(STYLE.yellow(f"  Lütfen {min_val} ile {max_val} arasında bir sayı girin."))
        except ValueError:
            print(STYLE.yellow("  Geçersiz giriş. Lütfen sadece tam sayı yazın."))


def _terminate_processes(processes: List[multiprocessing.Process]) -> None:
    """Tüm alt süreçlerin temizce sonlandırılmasını garanti eder (zombi süreç bırakmaz)."""
    for proc in processes:
        try:
            proc.join(timeout=1.5)
        except Exception:
            pass
    for proc in processes:
        if proc.is_alive():
            try:
                proc.terminate()
                proc.join(timeout=1.5)
            except Exception:
                pass
        if proc.is_alive():
            try:
                proc.kill()
                proc.join(timeout=1.0)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# MULTIPROCESSING İŞÇİ FONKSİYONLARI (Python 3.14 forkserver için top-level!)
# ---------------------------------------------------------------------------
def _cpu_burn_worker(stop_event: object) -> None:
    """Durdurma sinyali gelene kadar tek bir CPU çekirdeğinde kontrollü yük üretir."""
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except (ValueError, OSError, AttributeError):
        pass

    acc = 0
    while not stop_event.is_set():  # type: ignore[attr-defined]
        # Saf tam sayı/kayan nokta aritmetiği ile CPU döngüsü
        for i in range(50_000):
            acc = (acc + (i * i)) & 0xFFFFFFFF


def _nice_competition_worker(
    label: str,
    target_nice: int,
    duration_sec: float,
    pin_single_cpu: bool,
    start_barrier: object,
    result_queue: object,
) -> None:
    """Belirtilen nice önceliği ile sabit süre boyunca kaç iş birimi tamamlandığını ölçer."""
    try:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    except (ValueError, OSError, AttributeError):
        pass

    actual_nice: Optional[int] = None
    pinned = False

    # Linux'ta iki süreci aynı çekirdeğe (CPU 0) sabitleyerek gerçek zamanlayıcı rekabeti oluştur.
    if pin_single_cpu and hasattr(os, "sched_setaffinity"):
        try:
            os.sched_setaffinity(0, {0})
            pinned = True
        except (OSError, PermissionError):
            pinned = False

    if hasattr(os, "nice"):
        try:
            if target_nice > 0:
                actual_nice = os.nice(target_nice)
            else:
                actual_nice = os.nice(0)
        except (OSError, PermissionError):
            actual_nice = None

    # İki sürecin tam aynı anda yarışa başlamasını sağla.
    try:
        start_barrier.wait(timeout=5.0)  # type: ignore[attr-defined]
    except Exception:
        pass

    deadline = time.monotonic() + duration_sec
    work_units = 0
    acc = 1
    while time.monotonic() < deadline:
        # Her iş birimi sabit miktarda CPU hesaplaması yapar
        for i in range(1, 4000):
            acc = (acc * 3 + i) % 1_000_003
        work_units += 1

    try:
        result_queue.put(  # type: ignore[attr-defined]
            {
                "label": label,
                "pid": os.getpid(),
                "target_nice": target_nice,
                "actual_nice": actual_nice,
                "pinned": pinned,
                "work_units": work_units,
            }
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 1. CANLI CPU YÜK TESTİ (STRESS DEMO)
# ---------------------------------------------------------------------------
def run_cpu_stress_demo() -> None:
    """Seçilen çekirdeklerde kontrollü CPU yükü üretir ve geri sayım gösterir."""
    cpu_total = os.cpu_count() or 1
    default_cores = min(2, cpu_total)

    print(f"\n{STYLE.cyan('=' * 72)}")
    print(STYLE.bold("  [1] Canlı CPU Yük Testi (Stress Demo)"))
    print(STYLE.cyan("=" * 72))
    print(f"  Algılanan CPU Çekirdeği : {STYLE.bold(str(cpu_total))}")
    print(
        STYLE.yellow(
            "  İpucu: Yan terminalde 'htop' veya 'vmstat 1' açık tutarak "
            "CPU %, 'r' kuyruğu ve load average artışını canlı izleyin!"
        )
    )
    print()

    duration = _ask_int("Yük süresi (saniye, 1-120)", default=15, min_val=1, max_val=120)
    if duration is None:
        print(STYLE.yellow("İşlem iptal edildi."))
        return

    cores = _ask_int(
        f"Kullanılacak CPU çekirdek sayısı (1-{cpu_total})",
        default=default_cores,
        min_val=1,
        max_val=cpu_total,
    )
    if cores is None:
        print(STYLE.yellow("İşlem iptal edildi."))
        return

    load_before = _read_loadavg()
    stop_event = multiprocessing.Event()
    processes: List[multiprocessing.Process] = []

    print(
        STYLE.green(
            f"\n  -> {cores} çekirdek üzerinde {duration} saniyelik kontrollü CPU yükü başlatılıyor..."
        )
    )
    print(STYLE.dim("  (İstediğiniz anda güvenli durdurmak için Ctrl+C tuşlarına basın)\n"))

    started_at = time.monotonic()
    aborted = False

    try:
        for idx in range(cores):
            proc = multiprocessing.Process(
                target=_cpu_burn_worker,
                args=(stop_event,),
                name=f"demo-cpu-{idx + 1}",
            )
            proc.start()
            processes.append(proc)

        pids = ", ".join(str(p.pid) for p in processes if p.pid is not None)
        print(f"  Başlatılan İşçi PID'leri: {STYLE.cyan(pids)}")
        if load_before:
            print(f"  Başlangıç Load Average  : {load_before}")
        print()

        end_time = started_at + duration
        while True:
            remaining = end_time - time.monotonic()
            if remaining <= 0:
                break
            elapsed = duration - remaining
            ratio = min(1.0, max(0.0, elapsed / duration))
            filled = int(ratio * 28)
            bar = "#" * filled + "-" * (28 - filled)
            live_load = _read_loadavg()
            load_suffix = f" | Load: {live_load}" if live_load else ""
            line = (
                f"\r  [{STYLE.cyan(bar)}] Kalan: {STYLE.bold(f'{int(remaining) + 1:3d} sn')} "
                f"| Aktif Çekirdek: {cores}/{cpu_total}{load_suffix}   "
            )
            sys.stdout.write(line)
            sys.stdout.flush()
            time.sleep(min(0.5, remaining))

        sys.stdout.write(
            f"\r  [{STYLE.green('#' * 28)}] Kalan: {STYLE.bold('  0 sn')} "
            f"| Tamamlandı!{' ' * 35}\n"
        )
        sys.stdout.flush()

    except KeyboardInterrupt:
        aborted = True
        print(STYLE.yellow("\n\n  [Ctrl+C] Yük testi kullanıcı tarafından güvenle durduruldu."))
    except Exception as exc:
        aborted = True
        print(STYLE.red(f"\n  [HATA] CPU yük testi sırasında beklenmeyen hata: {exc}"))
    finally:
        stop_event.set()
        _terminate_processes(processes)

    elapsed_real = time.monotonic() - started_at
    load_after = _read_loadavg()
    print(f"\n{STYLE.bold('  Test Özeti:')}")
    print(f"    Durum             : {'Kullanıcı durdurdu' if aborted else 'Başarıyla tamamlandı'}")
    print(f"    Gerçekleşen Süre  : {elapsed_real:.1f} sn ({cores} çekirdek)")
    if load_before and load_after:
        print(f"    Load (Önce -> Son): {load_before}  ->  {STYLE.cyan(load_after)}")
    print(STYLE.dim("    Tüm yük işçileri temiz biçimde sonlandırıldı."))


# ---------------------------------------------------------------------------
# 2. SÜREÇ ÖNCELİĞİ VE PLANLAMA GÖSTERİMİ (NICE)
# ---------------------------------------------------------------------------
def _inspect_ps_nice(pids: List[int]) -> str:
    """Linux 'ps' komutuyla süreçlerin canlı NI (nice) sütununu güvenli okur."""
    if not pids or platform.system().lower() != "linux":
        return ""
    pid_arg = ",".join(str(p) for p in pids)
    try:
        completed = subprocess.run(
            ["ps", "-o", "pid,ni,pri,pcpu,comm", "-p", pid_arg],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            shell=False,
        )
        if completed.returncode == 0:
            return completed.stdout.strip()
    except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired, OSError):
        return ""
    return ""


def run_nice_scheduling_demo() -> None:
    """nice 0 (normal) ve nice 19 (düşük öncelik) süreçlerinin CPU paylaşımını canlı karşılaştırır."""
    print(f"\n{STYLE.cyan('=' * 72)}")
    print(STYLE.bold("  [2] Süreç Önceliği ve Planlama Gösterimi (nice 0 vs nice 19)"))
    print(STYLE.cyan("=" * 72))
    print("  Linux'ta 'nice' değeri (-20 en yüksek, +19 en düşük öncelik) işletim")
    print("  sisteminin zamanlayıcısına (scheduler) hangi sürece daha çok CPU")
    print("  süresi vereceğini bildirir:")
    print(f"    • {STYLE.green('nice 0 ')} : Standart (normal) öncelikli süreç.")
    print(f"    • {STYLE.yellow('nice 19')}: En düşük öncelikli ('en kibar') arka plan süreci.")
    print()

    if not hasattr(os, "nice"):
        print(
            STYLE.yellow(
                "  [UYARI] Bu işletim sisteminde os.nice() desteklenmiyor. "
                "Bu canlı demoyu VirtualBox Ubuntu Linux terminalinde çalıştırın."
            )
        )
        return

    duration = _ask_int("Karşılaştırma süresi (saniye, 3-15)", default=5, min_val=3, max_val=15)
    if duration is None:
        print(STYLE.yellow("İşlem iptal edildi."))
        return

    barrier = multiprocessing.Barrier(2)
    result_queue: multiprocessing.Queue = multiprocessing.Queue()
    processes: List[multiprocessing.Process] = []
    ps_snapshot = ""

    print(
        STYLE.cyan(
            f"\n  -> İki özdeş hesaplama süreci (nice 0 ve nice 19) aynı CPU çekirdeğinde "
            f"{duration} sn yarıştırılıyor..."
        )
    )
    print(STYLE.dim("  (Güvenli iptal için Ctrl+C)\n"))

    try:
        p_normal = multiprocessing.Process(
            target=_nice_competition_worker,
            args=("Normal Öncelik", 0, float(duration), True, barrier, result_queue),
            name="demo-nice-0",
        )
        p_low = multiprocessing.Process(
            target=_nice_competition_worker,
            args=("Düşük Öncelik", 19, float(duration), True, barrier, result_queue),
            name="demo-nice-19",
        )
        p_normal.start()
        p_low.start()
        processes.extend([p_normal, p_low])

        # Süreçler çalışırken 1. saniyede 'ps' üzerinden gerçek NI değerlerini yakala.
        live_pids = [p.pid for p in processes if p.pid is not None]
        for step in range(duration):
            remaining = duration - step
            sys.stdout.write(f"\r  Zamanlayıcı ölçümü sürüyor... Kalan: {remaining:2d} sn   ")
            sys.stdout.flush()
            time.sleep(1.0)
            if step == 1 and live_pids:
                ps_snapshot = _inspect_ps_nice(live_pids)

        sys.stdout.write("\r  Zamanlayıcı ölçümü tamamlandı!                        \n")
        sys.stdout.flush()

        for proc in processes:
            proc.join(timeout=3.0)

    except KeyboardInterrupt:
        print(STYLE.yellow("\n\n  [Ctrl+C] Öncelik deneyi iptal edildi."))
        _terminate_processes(processes)
        return
    except Exception as exc:
        print(STYLE.red(f"\n  [HATA] Deney sırasında hata oluştu: {exc}"))
        _terminate_processes(processes)
        return
    finally:
        _terminate_processes(processes)

    results: List[Dict[str, object]] = []
    while not result_queue.empty():
        try:
            results.append(result_queue.get_nowait())
        except Exception:
            break

    if len(results) < 2:
        print(STYLE.yellow("  Sonuçlar tam toplanamadı; lütfen deneyi tekrar çalıştırın."))
        return

    results.sort(key=lambda r: int(r["target_nice"]))  # nice 0 önce, nice 19 sonra
    r_normal, r_low = results[0], results[1]
    u_normal = int(r_normal["work_units"])
    u_low = int(r_low["work_units"])
    total_units = max(1, u_normal + u_low)

    pct_normal = (u_normal / total_units) * 100.0
    pct_low = (u_low / total_units) * 100.0
    ratio = (u_normal / u_low) if u_low > 0 else float(u_normal)

    if ps_snapshot:
        print(f"\n  {STYLE.bold('Canlı Süreç Öncelik Tablosu (ps -o pid,ni,pri,pcpu,comm):')}")
        for line in ps_snapshot.splitlines():
            print(f"    {STYLE.dim(line)}")

    bar_n = "#" * max(1, int(pct_normal / 2.5))
    bar_l = "#" * max(1, int(pct_low / 2.5))

    print(f"\n  {STYLE.bold('Zamanlama (Scheduling) Karşılaştırma Sonucu:')}")
    print("  " + "-" * 68)
    print(
        f"  {STYLE.green('nice  0 (Normal)')} | İş: {u_normal:>6d} birim | "
        f"Pay: {pct_normal:5.1f}% | {STYLE.green(bar_n)}"
    )
    print(
        f"  {STYLE.yellow('nice 19 (Düşük) ')} | İş: {u_low:>6d} birim | "
        f"Pay: {pct_low:5.1f}% | {STYLE.yellow(bar_l)}"
    )
    print("  " + "-" * 68)
    print(
        f"  {STYLE.bold('Sonuç:')} Aynı CPU çekirdeği için yarışırken normal öncelikli süreç "
        f"({STYLE.green('nice 0')}), düşük öncelikli sürece ({STYLE.yellow('nice 19')}) göre "
        f"{STYLE.cyan(f'{ratio:.1f} kat')} daha fazla iş tamamladı!"
    )
    if not (r_normal.get("pinned") and r_low.get("pinned")):
        print(
            STYLE.dim(
                "  Not: Tek çekirdeğe sabitleme (sched_setaffinity) uygulanamadığı için "
                "farklı çekirdeklerde çalışmış olabilirler."
            )
        )


# ---------------------------------------------------------------------------
# 3. RAPOR / LOG FARK KARŞILAŞTIRICISI (DIFF)
# ---------------------------------------------------------------------------
def _collect_recent_files(directory: Path, pattern: str) -> List[Path]:
    """Belirli klasördeki dosyaları glob ile bulup en yeniden en eskiye sıralar."""
    matches = [Path(p) for p in glob.glob(str(directory / pattern)) if os.path.isfile(p)]
    try:
        matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        pass
    return matches


def _format_file_meta(path: Path) -> str:
    try:
        st = path.stat()
        size_kb = st.st_size / 1024.0
        mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        return f"{size_kb:5.1f} KB | {mtime}"
    except OSError:
        return "-"


def run_diff_comparator() -> None:
    """reports/ ve logs/ klasörlerindeki son dosyaları listeler ve renkli satır farkını gösterir."""
    print(f"\n{STYLE.cyan('=' * 72)}")
    print(STYLE.bold("  [3] Rapor / Log Fark Karşılaştırıcısı (diff)"))
    print(STYLE.cyan("=" * 72))

    reports = _collect_recent_files(BASE_DIR / "reports", "*.md")
    logs = _collect_recent_files(BASE_DIR / "logs", "*.log")

    # Her iki klasörden en son 2'şer dosyayı öne çıkar (ayrıca seçim listesine topla)
    recent_reports = reports[:2]
    recent_logs = logs[:2]

    selectable: List[Tuple[str, Path]] = []

    print(f"\n  {STYLE.bold('reports/ (En Son 2 Markdown Raporu):')}")
    if recent_reports:
        for path in recent_reports:
            selectable.append(("reports", path))
            idx = len(selectable)
            padded_name = f"{path.name:<44}"
            print(f"    [{idx}] {STYLE.cyan(padded_name)} ({_format_file_meta(path)})")
    else:
        print(STYLE.dim("    (reports/ altında henüz .md raporu yok)"))

    print(f"\n  {STYLE.bold('logs/ (En Son 2 Log Dosyası):')}")
    if recent_logs:
        for path in recent_logs:
            selectable.append(("logs", path))
            idx = len(selectable)
            padded_name = f"{path.name:<44}"
            print(f"    [{idx}] {STYLE.magenta(padded_name)} ({_format_file_meta(path)})")
    else:
        print(STYLE.dim("    (logs/ altında henüz .log dosyası yok)"))

    if len(selectable) < 2:
        print(
            STYLE.yellow(
                "\n  [UYARI] Karşılaştırma için en az 2 rapor veya log dosyası gereklidir."
            )
        )
        print(
            STYLE.dim(
                "  Önce 'python3 main.py' ile iki rapor/log üretip tekrar deneyebilirsiniz."
            )
        )
        return

    print(
        STYLE.dim(
            f"\n  Hızlı seçim: Boş Enter basarsanız [1] ve [2] numaralı dosyalar karşılaştırılır."
        )
    )
    first_idx = _ask_int(
        f"1. (Eski/Referans) dosya numarası (1-{len(selectable)})",
        default=2,
        min_val=1,
        max_val=len(selectable),
    )
    if first_idx is None:
        return

    default_second = 1 if first_idx != 1 else 2
    second_idx = _ask_int(
        f"2. (Yeni/Karşılaştırılan) dosya numarası (1-{len(selectable)})",
        default=default_second,
        min_val=1,
        max_val=len(selectable),
    )
    if second_idx is None:
        return

    file_a = selectable[first_idx - 1][1]
    file_b = selectable[second_idx - 1][1]

    if file_a == file_b:
        print(STYLE.yellow("\n  Aynı dosyayı iki kez seçtiniz; fark bulunmaz."))
        return

    try:
        lines_a = file_a.read_text(encoding="utf-8", errors="replace").splitlines()
        lines_b = file_b.read_text(encoding="utf-8", errors="replace").splitlines()
    except (PermissionError, OSError) as exc:
        print(STYLE.red(f"\n  [HATA] Dosya okunamadı: {exc}"))
        return

    diff_lines = list(
        difflib.unified_diff(
            lines_a,
            lines_b,
            fromfile=f"{file_a.parent.name}/{file_a.name}",
            tofile=f"{file_b.parent.name}/{file_b.name}",
            n=2,
            lineterm="",
        )
    )

    if not diff_lines:
        print(STYLE.green("\n  [SONUÇ] Seçilen iki dosya içerik olarak tamamen aynı; satır farkı yok."))
        return

    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))

    print(f"\n{STYLE.cyan('-' * 72)}")
    print(STYLE.bold("  Fark Özeti:"))
    print(f"    Referans (-) : {file_a.parent.name}/{file_a.name}")
    print(f"    Yeni     (+) : {file_b.parent.name}/{file_b.name}")
    print(
        f"    Değişiklik   : {STYLE.green(f'+{added} eklenen satır')}  |  "
        f"{STYLE.red(f'-{removed} silinen/değişen satır')}"
    )
    print(STYLE.cyan("-" * 72))

    max_preview = 70
    for line in diff_lines[:max_preview]:
        if line.startswith("+++") or line.startswith("---"):
            print(STYLE.bold(f"  {line}"))
        elif line.startswith("@@"):
            print(STYLE.cyan(f"  {line}"))
        elif line.startswith("+"):
            print(STYLE.green(f"  {line}"))
        elif line.startswith("-"):
            print(STYLE.red(f"  {line}"))
        else:
            print(STYLE.dim(f"  {line}"))

    if len(diff_lines) > max_preview:
        remaining = len(diff_lines) - max_preview
        print(STYLE.dim(f"\n  ... ({remaining} fark satırı daha var)"))
        show_rest = _safe_input("  Kalan satırları da görmek ister misiniz? [e/H]: ")
        if show_rest and show_rest.strip().lower() in ("e", "evet", "y", "yes"):
            for line in diff_lines[max_preview:]:
                if line.startswith("@@"):
                    print(STYLE.cyan(f"  {line}"))
                elif line.startswith("+"):
                    print(STYLE.green(f"  {line}"))
                elif line.startswith("-"):
                    print(STYLE.red(f"  {line}"))
                else:
                    print(STYLE.dim(f"  {line}"))


# ---------------------------------------------------------------------------
# ANA ETKİLEŞİMLİ MENÜ
# ---------------------------------------------------------------------------
def _print_banner() -> None:
    cpu_count = os.cpu_count() or 1
    load_str = _read_loadavg() or "Linux dışı ortam"
    print(f"\n{STYLE.cyan('=' * 72)}")
    print(STYLE.bold("  SysPulse & GitGuard — Canlı Demo Laboratuvarı (Grup 10)"))
    print(STYLE.cyan("=" * 72))
    print(
        f"  Sistem: {platform.system()} {platform.release()}  |  "
        f"CPU: {cpu_count} çekirdek  |  Python: {platform.python_version()}"
    )
    print(f"  Anlık Load Average: {STYLE.cyan(load_str)}")
    print(STYLE.cyan("-" * 72))


def main() -> int:
    """Demo laboratuvarı ana menü döngüsünü güvenli biçimde çalıştırır."""
    while True:
        try:
            _print_banner()
            print("  [1] Canlı CPU Yük Testi (Stress Demo — htop / vmstat için)")
            print("  [2] Süreç Önceliği ve Planlama Gösterimi (nice 0 vs nice 19)")
            print("  [3] Rapor / Log Fark Karşılaştırıcısı (reports/ & logs/ diff)")
            print("  [0] Çıkış")

            choice = _safe_input("\nSeçiminiz [0-3]: ")
            if choice is None or choice.strip() == "0":
                print(STYLE.cyan("\nDemo laboratuvarından çıkıldı. Başarılı bir sunum dileriz!"))
                return 0

            sel = choice.strip()
            if sel == "1":
                run_cpu_stress_demo()
                _pause()
            elif sel == "2":
                run_nice_scheduling_demo()
                _pause()
            elif sel == "3":
                run_diff_comparator()
                _pause()
            else:
                print(STYLE.yellow("Geçersiz seçim. Lütfen 0 ile 3 arasında bir numara girin."))
        except KeyboardInterrupt:
            print(STYLE.cyan("\n\n[Ctrl+C] Demo laboratuvarından güvenle çıkıldı."))
            return 0
        except Exception as exc:
            print(STYLE.red(f"\n[HATA] Beklenmeyen bir durum oluştu: {exc}"))
            _pause()


if __name__ == "__main__":
    raise SystemExit(main())

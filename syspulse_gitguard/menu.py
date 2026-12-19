"""SysPulse & GitGuard etkileşimli terminal menü arayüzü."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence

from . import __app_name__, __version__
from .gitguard import (
    GitActionResult,
    checkout_branch,
    commit_changes,
    configure_remote,
    create_and_checkout_branch,
    get_current_branch,
    get_git_status_short,
    get_push_target,
    get_recent_commits_graph,
    get_staged_files,
    init_git_repo,
    is_git_repo,
    list_git_branches,
    list_remotes,
    push_branch,
    run_all_gitguard,
    stage_changes,
)
from .models import AnalysisSection, AnalysisStatus
from .reporter import (
    DEFAULT_LOGS_DIR,
    DEFAULT_REPORTS_DIR,
    list_logs,
    list_reports,
    render_terminal_table,
    save_log_file,
    save_markdown_report,
)
from .runner import check_tool_readiness, get_system_context, is_linux, is_root
from .syspulse import (
    analyze_dmesg,
    analyze_htop,
    analyze_iotop,
    analyze_journalctl,
    analyze_vmstat,
    launch_interactive_htop,
    run_all_syspulse,
)


class _Style:
    """Terminal ANSI renk yardımcısı (TTY olmayan veya NO_COLOR ortamında devre dışı kalır)."""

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

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def status(self, status: AnalysisStatus) -> str:
        badge = status.badge
        if status == AnalysisStatus.OK:
            return self.green(badge)
        if status in (AnalysisStatus.WARNING, AnalysisStatus.NOT_APPLICABLE):
            return self.yellow(badge)
        return self.red(badge)


STYLE = _Style()


def _terminal_width() -> int:
    """Tablo düzeni için geçerli terminal genişliğini güvenli sınırlar içinde döndürür."""
    cols = shutil.get_terminal_size(fallback=(100, 30)).columns
    return max(72, min(cols - 2, 116))


def _safe_input(prompt: str) -> Optional[str]:
    """Kullanıcı girdisini EOF ve Ctrl+C hatalarına karşı güvenli biçimde okur."""
    try:
        return input(prompt)
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def _ask_yes_no(prompt: str, default: bool = False) -> bool:
    """Kullanıcıdan güvenli Evet/Hayır onayı alır."""
    suffix = " [E/h]: " if default else " [e/H]: "
    raw = _safe_input(prompt + suffix)
    if raw is None:
        return False
    val = raw.strip().lower()
    if not val:
        return default
    return val in ("e", "evet", "y", "yes")


def _pause() -> None:
    """Kullanıcının çıktıyı okuyabilmesi için devam onayı bekler."""
    _safe_input(STYLE.dim("\nDevam etmek için Enter tuşuna basın..."))


def _print_git_action(res: GitActionResult) -> None:
    """Bir GitActionResult nesnesini renkli, okunaklı Türkçe formatta ekrana yazar."""
    if res.ok:
        print(STYLE.green(f"\n[BAŞARILI] {res.message_tr}"))
    else:
        print(STYLE.red(f"\n[HATA] {res.message_tr}"))
    if res.command:
        print(STYLE.dim(f"  Komut : {res.command}"))
    if res.hint_tr:
        print(STYLE.cyan(f"  Öneri : {res.hint_tr}"))


def _print_banner() -> None:
    """Ana menü üst bilgisini ve ortam özetini ekrana yazar."""
    ctx = get_system_context()
    width = min(_terminal_width(), 80)
    line = "=" * width
    print(f"\n{STYLE.cyan(line)}")
    print(STYLE.bold(f"  {__app_name__} v{__version__}  —  Linux Sistem & Git Analiz Merkezi"))
    print(STYLE.cyan(line))
    print(f"  Sunucu   : {ctx['hostname']}  |  OS: {ctx['os']}")
    print(f"  Kullanıcı: {ctx['user']}  |  Çekirdek: {ctx['kernel']}")
    if not is_linux():
        print(
            STYLE.yellow(
                "  [BİLGİ] Şu an Linux dışı bir ortamdasınız. Sistem analizleri "
                "VirtualBox Ubuntu/Debian terminalinde tam sonuç verir."
            )
        )
    elif not is_root():
        print(
            STYLE.yellow(
                "  [BİLGİ] Standart kullanıcı ile çalışıyorsunuz. dmesg ve iotop için "
                "root yetkisi gerekebilir (sudo python3 main.py)."
            )
        )
    print(STYLE.cyan("-" * width))


def _print_sections_detailed(sections: Sequence[AnalysisSection], *, title: str) -> None:
    """Analiz sonuçlarını terminalde düzenli bölüm ve ASCII tablo formatında sunar."""
    width = _terminal_width()
    sep_double = "=" * width
    sep_single = "-" * width

    print(f"\n{STYLE.cyan(sep_double)}")
    print(STYLE.bold(f"  {title}"))
    print(STYLE.cyan(sep_double))

    summary_rows = [[s.category, s.title, s.status.badge, s.summary] for s in sections]
    print(
        render_terminal_table(
            ["Kategori", "Modül", "Durum", "Özet"],
            summary_rows,
            title="Genel Durum Özeti",
            max_total_width=width,
        )
    )

    for idx, sec in enumerate(sections, start=1):
        print(f"\n{STYLE.cyan(sep_single)}")
        print(
            f"  {STYLE.bold(f'{idx}. {sec.category} — {sec.title}')}  "
            f"{STYLE.status(sec.status)}"
        )
        print(STYLE.cyan(sep_single))
        print(f"  Özet  : {sec.summary}")
        if sec.command_used:
            print(f"  Komut : {STYLE.dim(sec.command_used)}")

        if sec.metrics:
            metric_rows = [[k, v] for k, v in sec.metrics.items()]
            print()
            print(
                render_terminal_table(
                    ["Metrik", "Değer"],
                    metric_rows,
                    title="Temel Metrikler",
                    max_total_width=width,
                )
            )

        if sec.warnings:
            print(f"\n  {STYLE.yellow('[Uyarılar]')}")
            for warn in sec.warnings:
                print(f"    {STYLE.yellow('!')} {warn}")

        if sec.recommendations:
            print(f"\n  {STYLE.cyan('[Öneriler / Kurulum / Yetki Çözümü]')}")
            for rec in sec.recommendations:
                print(f"    {STYLE.cyan('*')} {rec}")

        for table in sec.tables:
            print()
            print(
                render_terminal_table(
                    table.headers,
                    table.rows,
                    title=table.title,
                    empty_message=table.empty_message,
                    max_total_width=width,
                )
            )

    print(f"\n{STYLE.cyan(sep_double)}")


def _format_rel_path(path: Path) -> str:
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _save_outputs(
    sections: Sequence[AnalysisSection],
    *,
    title: str,
    prefix: str,
) -> None:
    """Markdown raporunu `reports/` altına kaydeder ve isteğe bağlı `logs/` kaydı sorar."""
    report_path, report_error = save_markdown_report(
        sections,
        title=title,
        filename_prefix=prefix,
    )
    if report_path is not None:
        print(STYLE.green(f"\n[MARKDOWN RAPOR] Kaydedildi: {_format_rel_path(report_path)}"))
    else:
        print(STYLE.red(f"\n[RAPOR HATASI] {report_error}"))

    if _ask_yes_no("Çıktıyı timestamp'li log dosyasına (logs/) kaydetmek ister misiniz?"):
        log_path, log_error = save_log_file(
            sections,
            title=title,
            filename_prefix=prefix,
        )
        if log_path is not None:
            print(STYLE.green(f"[LOG KAYDEDİLDİ] Timestamp'li log oluşturuldu: {_format_rel_path(log_path)}"))
        else:
            print(STYLE.red(f"[LOG HATASI] {log_error}"))


def _prompt_repo_path() -> Optional[str]:
    """Kullanıcıdan Git deposu yolunu alır (boş bırakılırsa mevcut dizin kullanılır)."""
    cwd = str(Path.cwd())
    raw = _safe_input(f"Git depo klasörü (varsayılan: {cwd}): ")
    if raw is None:
        return None
    cleaned = raw.strip()
    return cleaned if cleaned else cwd


def _ensure_or_init_git_repo(repo_path: str) -> Optional[str]:
    """Klasörde Git deposu olup olmadığını kontrol eder; yoksa `git init` başlatma seçeneği sunar."""
    ok, repo_root, err = is_git_repo(repo_path)
    if ok and repo_root is not None:
        return repo_root

    if not shutil.which("git"):
        print(STYLE.red(f"\n[HATA] {err}"))
        return None

    resolved = Path(repo_path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        print(STYLE.red(f"\n[HATA] Belirtilen klasör bulunamadı: {resolved}"))
        return None

    print(STYLE.yellow(f"\n[BİLGİ] '{resolved}' klasöründe bir Git deposu bulunamadı."))
    if _ask_yes_no("Bu klasörde yeni bir Git deposu başlatmak ister misiniz (git init)?"):
        init_res = init_git_repo(str(resolved))
        _print_git_action(init_res)
        if init_res.ok:
            return str(resolved)
    return None


def _progress_printer(message: str) -> None:
    print(f"  -> {message}")


def _handle_full_report() -> None:
    """Hem SysPulse hem GitGuard analizlerini çalıştırıp tablo/rapor/log üretir."""
    print(f"\n{STYLE.bold('Tam Sistem & Git Raporu (SysPulse + GitGuard)')}")
    repo_path = _prompt_repo_path()
    if repo_path is None:
        return

    ok, _root, _err = is_git_repo(repo_path)
    if not ok and shutil.which("git"):
        resolved = Path(repo_path).expanduser().resolve()
        if resolved.exists() and resolved.is_dir():
            print(STYLE.yellow(f"  [BİLGİ] '{resolved}' klasörü henüz bir Git deposu değil."))
            if _ask_yes_no("  Rapor öncesi 'git init' ile yeni depo başlatılsın mı?"):
                init_res = init_git_repo(str(resolved))
                _print_git_action(init_res)

    print()
    sections: List[AnalysisSection] = []
    sections.extend(run_all_syspulse(on_progress=_progress_printer))
    sections.extend(run_all_gitguard(repo_path=repo_path, on_progress=_progress_printer))

    title = "SysPulse & GitGuard — Tam Sistem ve Git Analiz Raporu"
    _print_sections_detailed(sections, title=title)
    _save_outputs(sections, title=title, prefix="tam_rapor")
    _pause()


def _handle_syspulse_all() -> None:
    """Tüm SysPulse analizlerini çalıştırır, terminalde tablo olarak gösterir ve kaydeder."""
    print(f"\n{STYLE.bold('SysPulse — Tüm Sistem Analizleri')}")
    sections = run_all_syspulse(on_progress=_progress_printer)
    title = "SysPulse — Linux Sistem Analiz Raporu"
    _print_sections_detailed(sections, title=title)
    _save_outputs(sections, title=title, prefix="syspulse_raporu")
    _pause()


def _handle_syspulse_single() -> None:
    """Tekil SysPulse aracı seçme ve canlı htop başlatma alt menüsü."""
    while True:
        print(f"\n{STYLE.bold('SysPulse — Tekil Sistem Analizi Seçimi')}")
        print("  [1] dmesg        — Çekirdek hata ve uyarı mesajları")
        print("  [2] journalctl   — Systemd servis ve sistem günlükleri")
        print("  [3] htop / ps    — Süreç, CPU ve bellek anlık analizi (rapor + log)")
        print("  [4] htop (Canlı) — Etkileşimli htop ekranını aç (çıkmak için 'q')")
        print("  [5] vmstat       — Sanal bellek, swap ve CPU darboğaz analizi")
        print("  [6] iotop        — Disk G/Ç analizi (sudo gerekebilir, yedekli)")
        print("  [0] Ana menüye dön")

        choice = _safe_input("\nSeçiminiz [0-6]: ")
        if choice is None or choice.strip() == "0":
            return

        selected = choice.strip()
        if selected == "4":
            ok, msg = launch_interactive_htop()
            print(STYLE.green(msg) if ok else STYLE.yellow(msg))
            _pause()
            continue

        tool_map = {
            "1": ("dmesg", "SysPulse — dmesg Çekirdek Analiz Raporu", analyze_dmesg),
            "2": ("journalctl", "SysPulse — journalctl Günlük Analiz Raporu", analyze_journalctl),
            "3": ("htop", "SysPulse — htop / Süreç ve Kaynak Analiz Raporu", analyze_htop),
            "5": ("vmstat", "SysPulse — vmstat Bellek ve CPU Analiz Raporu", analyze_vmstat),
            "6": ("iotop", "SysPulse — iotop Disk G/Ç Analiz Raporu", analyze_iotop),
        }

        if selected not in tool_map:
            print(STYLE.yellow("Geçersiz seçim. Lütfen 0 ile 6 arasında bir numara girin."))
            continue

        prefix, title, func = tool_map[selected]
        print(f"\n  -> {prefix} analizi çalıştırılıyor...")
        section = func()
        _print_sections_detailed([section], title=title)
        _save_outputs([section], title=title, prefix=f"syspulse_{prefix}")
        _pause()


# ---------------------------------------------------------------------------
# GİT & GİTHUB ETKİLEŞİMLİ ALT MENÜSÜ
# ---------------------------------------------------------------------------
def _git_status_code_label(code: str) -> str:
    """`git status -s` iki karakterli durum kodunu Türkçe açıklar."""
    mapping = {
        "??": "İzlenmeyen (Untracked)",
        "A ": "Staged (Yeni dosya)",
        "M ": "Staged (Değiştirilmiş)",
        "D ": "Staged (Silinmiş)",
        "R ": "Staged (Yeniden adlandırılmış)",
        " M": "Değiştirilmiş (Unstaged)",
        " D": "Silinmiş (Unstaged)",
        "MM": "Staged + Tekrar değiştirilmiş",
        "AM": "Staged (Yeni) + Değiştirilmiş",
        "UU": "Çakışmalı (Merge Conflict)",
        "AA": "Çakışmalı (İki tarafta eklendi)",
        "DD": "Çakışmalı (İki tarafta silindi)",
    }
    return mapping.get(code, f"Durum ({code.strip() or '-'})")


def _git_show_status(repo_root: str) -> None:
    """Mevcut çalışma ağacı durumunu (`git status -s`) tablo halinde gösterir."""
    res = get_git_status_short(repo_root)
    _print_git_action(res)
    if res.ok and res.output and res.output != "(Değişiklik yok)":
        rows: List[List[str]] = []
        for line in res.output.splitlines():
            if len(line) >= 3:
                code = line[:2]
                file_path = line[3:].strip()
                rows.append([code, _git_status_code_label(code), file_path])
        print()
        print(
            render_terminal_table(
                ["Kod", "Açıklama", "Dosya Yolu"],
                rows,
                title="Çalışma Ağacı Durumu (git status -s)",
                max_total_width=_terminal_width(),
            )
        )


def _git_manage_branches(repo_root: str) -> None:
    """Branch listeleme, yeni branch oluşturup geçme (`git checkout -b`) ve dal değiştirme."""
    while True:
        res, info = list_git_branches(repo_root)
        _print_git_action(res)
        if not res.ok:
            _pause()
            return

        local_rows = info.get("local_rows", [])
        remote_branches = info.get("remote_branches", [])
        print()
        print(
            render_terminal_table(
                ["Durum", "Dal Adı", "Commit", "Son Mesaj / Takip"],
                local_rows,
                title="Yerel Dallar (git branch -vv)",
                empty_message="Henüz yerel dal oluşmamış (ilk commit sonrası görünür).",
                max_total_width=_terminal_width(),
            )
        )
        if remote_branches:
            print()
            print(
                render_terminal_table(
                    ["#", "Uzak Dal (Remote)"],
                    [[str(i), rb] for i, rb in enumerate(remote_branches[:20], start=1)],
                    title="Uzak Dallar (git branch -r)",
                    max_total_width=_terminal_width(),
                )
            )

        print("\n  [1] Yeni branch oluştur ve geç (git checkout -b)")
        print("  [2] Mevcut bir branch'e geç (git checkout)")
        print("  [0] Git menüsüne dön")

        sub = _safe_input("\nBranch işlemi [0-2]: ")
        if sub is None or sub.strip() == "0":
            return
        sel = sub.strip()
        if sel == "1":
            name = _safe_input("Yeni branch adı (örn. feature/performans): ")
            if name is None:
                return
            action = create_and_checkout_branch(repo_root, name)
            _print_git_action(action)
            _pause()
        elif sel == "2":
            name = _safe_input("Geçiş yapılacak mevcut branch adı: ")
            if name is None:
                return
            action = checkout_branch(repo_root, name)
            _print_git_action(action)
            _pause()
        else:
            print(STYLE.yellow("Geçersiz seçim. Lütfen 0, 1 veya 2 girin."))


def _git_show_recent_commits(repo_root: str) -> None:
    """Son 10 commit geçmişini (`git log --oneline --graph -n 10`) gösterir."""
    res = get_recent_commits_graph(repo_root, limit=10)
    _print_git_action(res)
    if res.ok and res.output:
        width = _terminal_width()
        print(f"\n{STYLE.cyan('-' * width)}")
        print(STYLE.bold("  Son 10 Commit Geçmişi (git log --oneline --graph --decorate -n 10)"))
        print(STYLE.cyan("-" * width))
        for line in res.output.splitlines():
            print(f"  {line}")
        print(STYLE.cyan("-" * width))


def _git_manage_remotes(repo_root: str) -> None:
    """GitHub / uzak depo (remote) listeleme, ekleme ve güncelleme akışı."""
    res, remotes = list_remotes(repo_root)
    _print_git_action(res)
    rows = [[name, url] for name, url in remotes.items()]
    print()
    print(
        render_terminal_table(
            ["Remote Adı", "URL (GitHub / Uzak Depo)"],
            rows,
            title="Tanımlı Uzak Depolar (git remote -v)",
            empty_message="Henüz uzak depo tanımlı değil.",
            max_total_width=_terminal_width(),
        )
    )

    if _ask_yes_no("\nYeni uzak depo eklemek veya mevcut URL'yi güncellemek ister misiniz?"):
        rname = _safe_input("Remote adı (varsayılan: origin): ")
        if rname is None:
            return
        remote_name = rname.strip() or "origin"
        rurl = _safe_input(
            f"'{remote_name}' için GitHub depo URL'si (örn. https://github.com/kullanici/proje.git): "
        )
        if rurl is None:
            return
        cfg_res = configure_remote(repo_root, remote_name, rurl)
        _print_git_action(cfg_res)


def _git_stage_commit_push_flow(repo_root: str) -> None:
    """Adım adım güvenli Stage -> Commit (boş mesaj engelli) -> Push (dal onaylı) akışı."""
    print(f"\n{STYLE.bold('Stage + Commit + Push Akışı (Git & GitHub)')}")

    # 1. Mevcut durumu göster
    _git_show_status(repo_root)

    # 2. Stage adımı
    print(f"\n{STYLE.bold('Adım 1/3 — Stage (Dosya Hazırlama)')}")
    print("  [1] Tüm değişiklikleri ekle (git add -A)")
    print("  [2] Belirli dosya/klasör yollarını ekle (git add -- <dosya...>)")
    print("  [3] Mevcut staged dosyalarla devam et (yeni dosya ekleme)")
    print("  [0] Akışı iptal et")

    stage_choice = _safe_input("\nStage seçimi [0-3]: ")
    if stage_choice is None or stage_choice.strip() == "0":
        print(STYLE.yellow("İşlem iptal edildi."))
        return

    sel = stage_choice.strip()
    if sel == "1":
        st_res = stage_changes(repo_root, stage_all=True)
        _print_git_action(st_res)
        if not st_res.ok:
            return
    elif sel == "2":
        raw_paths = _safe_input("Eklenecek dosya/klasör yolları (boşlukla ayırın): ")
        if raw_paths is None:
            return
        try:
            paths = shlex.split(raw_paths)
        except ValueError:
            paths = raw_paths.split()
        st_res = stage_changes(repo_root, paths=paths, stage_all=False)
        _print_git_action(st_res)
        if not st_res.ok:
            return
    elif sel == "3":
        pass
    else:
        print(STYLE.yellow("Geçersiz seçim; akış iptal edildi."))
        return

    # Staged dosyaları doğrula
    staged_files = get_staged_files(repo_root)
    if not staged_files:
        print(STYLE.yellow("\n[UYARI] Commit'e hazır (staged) hiçbir değişiklik bulunamadı."))
        if not _ask_yes_no("Yeni commit olmadan mevcut commit'leri push adımına geçmek ister misiniz?"):
            return
    else:
        staged_rows = [
            (ln.split("\t", 1) + [""])[:2] if "\t" in ln else [ln[:2].strip(), ln[2:].strip()]
            for ln in staged_files
        ]
        print()
        print(
            render_terminal_table(
                ["İşlem", "Staged Dosya"],
                staged_rows,
                title="Commit'e Hazır (Staged) Dosyalar",
                max_total_width=_terminal_width(),
            )
        )

        # 3. Commit adımı — BOŞ MESAJ KESİNLİKLE ENGELLENİR
        print(f"\n{STYLE.bold('Adım 2/3 — Commit Oluşturma')}")
        commit_msg = ""
        while True:
            raw_msg = _safe_input("Commit mesajı (iptal için '0'): ")
            if raw_msg is None:
                print(STYLE.yellow("Commit işlemi iptal edildi."))
                return
            if raw_msg.strip() == "0":
                print(STYLE.yellow("Commit işlemi iptal edildi."))
                return
            if not raw_msg.strip():
                print(
                    STYLE.red(
                        "  [UYARI] Commit mesajı boş bırakılamaz! "
                        "Lütfen yapılan değişikliği açıklayan bir mesaj girin."
                    )
                )
                continue
            commit_msg = raw_msg.strip()
            break

        c_res = commit_changes(repo_root, commit_msg)
        _print_git_action(c_res)
        if not c_res.ok:
            return

    # 4. Push adımı — HEDEF BRANCH ONAYI ZORUNLUDUR
    print(f"\n{STYLE.bold('Adım 3/3 — Uzak Depoya Gönderme (GitHub Push)')}")
    if not _ask_yes_no("Değişiklikleri uzak depoya (GitHub) göndermek (push) ister misiniz?"):
        print(STYLE.cyan("Push adımı atlandı; commit yerel depoda güvenle saklandı."))
        return

    target_res, target = get_push_target(repo_root)
    if not target_res.ok:
        # Remote tanımlı değilse kullanıcıya hemen GitHub origin ekleme fırsatı ver
        _rem_res, existing_remotes = list_remotes(repo_root)
        if not existing_remotes:
            print(STYLE.yellow("\n[BİLGİ] Henüz tanımlı bir GitHub uzak deposu (origin) yok."))
            if _ask_yes_no("Şimdi 'origin' için GitHub depo URL'si eklemek ister misiniz?"):
                rurl = _safe_input("GitHub depo URL'si (örn. https://github.com/kullanici/proje.git): ")
                if rurl is None:
                    return
                cfg = configure_remote(repo_root, "origin", rurl)
                _print_git_action(cfg)
                if not cfg.ok:
                    return
                target_res, target = get_push_target(repo_root)
        if not target_res.ok:
            _print_git_action(target_res)
            return

    remote_name = str(target["remote"])
    remote_url = str(target["remote_url"])
    branch_name = str(target["branch"])
    push_cmd = target_res.command

    print()
    print(
        render_terminal_table(
            ["Push Bilgisi", "Değer"],
            [
                ["Uzak Depo (Remote)", remote_name],
                ["Uzak URL", remote_url],
                ["Gönderilecek Dal (Branch)", branch_name],
                ["Çalıştırılacak Komut", push_cmd],
            ],
            title="Push Onay Özeti",
            max_total_width=_terminal_width(),
        )
    )

    confirm = _ask_yes_no(
        f"\n'{branch_name}' dalını '{remote_name}' uzak deposuna göndermeyi onaylıyor musunuz?"
    )
    if not confirm:
        print(STYLE.yellow("Push işlemi kullanıcı tarafından iptal edildi."))
        return

    print(f"\n  -> '{remote_name}/{branch_name}' hedefine gönderiliyor...")
    p_res = push_branch(repo_root, remote=remote_name, branch=branch_name, confirmed=True)
    _print_git_action(p_res)
    if p_res.ok and p_res.output:
        print(STYLE.dim(f"  Çıktı:\n    " + "\n    ".join(p_res.output.splitlines()[:10])))


def _handle_gitguard() -> None:
    """GitGuard etkileşimli Git & GitHub yönetim ve analiz alt menüsünü çalıştırır."""
    print(f"\n{STYLE.bold('GitGuard — Git & GitHub Yönetimi ve Analizi')}")
    repo_path = _prompt_repo_path()
    if repo_path is None:
        return

    repo_root = _ensure_or_init_git_repo(repo_path)
    if repo_root is None:
        _pause()
        return

    while True:
        branch, is_detached, has_commits = get_current_branch(repo_root)
        _r_res, remotes = list_remotes(repo_root)
        remote_summary = ", ".join(remotes.keys()) if remotes else "tanımlı değil"
        branch_label = (
            f"{branch} (henüz commit yok)" if (not has_commits and not is_detached) else branch
        )
        width = min(_terminal_width(), 80)

        print(f"\n{STYLE.cyan('-' * width)}")
        print(STYLE.bold("  GitGuard — Git & GitHub İşlem Menüsü"))
        print(f"  Depo   : {repo_root}")
        print(f"  Dal    : {STYLE.green(branch_label)}  |  Remote: {remote_summary}")
        print(STYLE.cyan("-" * width))
        print("  [1] Mevcut Durum (git status -s)")
        print("  [2] Branch Listele / Yeni Branch Oluştur & Geç (git branch / checkout -b)")
        print("  [3] Son 10 Commit Geçmişi (git log --oneline --graph -n 10)")
        print("  [4] Stage + Commit + Push Akışı (GitHub Entegrasyonu)")
        print("  [5] Uzak Depo (GitHub Remote) Görüntüle / Ekle / Güncelle")
        print("  [6] Tam GitGuard Raporu Oluştur (Branch, Commit, Merge -> reports/ & logs/)")
        print("  [7] Farklı Depo Klasörü Seç")
        print("  [0] Ana Menüye Dön")

        choice = _safe_input("\nGitGuard seçiminiz [0-7]: ")
        if choice is None or choice.strip() == "0":
            return

        sel = choice.strip()
        if sel == "1":
            _git_show_status(repo_root)
            _pause()
        elif sel == "2":
            _git_manage_branches(repo_root)
        elif sel == "3":
            _git_show_recent_commits(repo_root)
            _pause()
        elif sel == "4":
            _git_stage_commit_push_flow(repo_root)
            _pause()
        elif sel == "5":
            _git_manage_remotes(repo_root)
            _pause()
        elif sel == "6":
            print()
            sections = run_all_gitguard(repo_path=repo_root, on_progress=_progress_printer)
            title = "GitGuard — Git Deposu Analiz Raporu"
            _print_sections_detailed(sections, title=title)
            _save_outputs(sections, title=title, prefix="gitguard_raporu")
            _pause()
        elif sel == "7":
            new_path = _prompt_repo_path()
            if new_path is not None:
                new_root = _ensure_or_init_git_repo(new_path)
                if new_root is not None:
                    repo_root = new_root
                else:
                    _pause()
        else:
            print(STYLE.yellow("Geçersiz seçim. Lütfen 0 ile 7 arasında bir değer girin."))


def _handle_readiness_check() -> None:
    """Sistemdeki araç kurulumlarını (shutil.which) ve yetki durumunu tablo halinde gösterir."""
    print(f"\n{STYLE.bold('Araç & Yetki Ön Kontrolü (shutil.which)')}")
    readiness = check_tool_readiness()
    missing_packages: List[str] = []
    table_rows: List[List[str]] = []

    for item in readiness:
        installed = item["installed"] == "Kurulu"
        durum = "KURULU" if installed else "EKSİK"
        pkg = item.get("package", item["tool"])
        if not installed and pkg not in missing_packages:
            missing_packages.append(pkg)
        table_rows.append(
            [
                item["tool"],
                durum,
                pkg,
                item["path"],
                item["purpose"],
            ]
        )

    print(
        render_terminal_table(
            ["Araç", "Durum", "APT Paketi", "Yol", "Açıklama"],
            table_rows,
            title="Sistem Araçları Hazırlık Tablosu",
            max_total_width=_terminal_width(),
        )
    )

    print(f"\n  Yetki Seviyesi: {'root (tam yetki)' if is_root() else 'standart kullanıcı'}")
    if not is_root():
        print(
            STYLE.yellow(
                "  Not: dmesg ve iotop tam çıktısı için 'sudo python3 main.py' kullanın "
                "(yetkisiz modda alternatif/kısıtlı çıktı gösterilir)."
            )
        )
    if missing_packages:
        print(
            STYLE.cyan(
                f"  Eksik araçları Ubuntu/Debian'da tek komutla kurmak için:\n"
                f"    sudo apt update && sudo apt install -y {' '.join(missing_packages)}"
            )
        )
    else:
        print(STYLE.green("  Tüm SysPulse ve GitGuard komutları sistemde hazır!"))
    _pause()


def _browse_saved_files(
    files: List[Path],
    *,
    heading: str,
    empty_msg: str,
) -> None:
    """Kaydedilmiş rapor veya log dosyalarını tablo halinde listeler ve önizler."""
    while True:
        print(f"\n{STYLE.bold(heading)}")
        if not files:
            print(f"  {empty_msg}")
            _pause()
            return

        shown = files[:20]
        rows: List[List[str]] = []
        for idx, file_path in enumerate(shown, start=1):
            try:
                stat = file_path.stat()
                size_kb = f"{stat.st_size / 1024.0:.1f} KB"
                mtime = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            except OSError:
                size_kb, mtime = "-", "-"
            rows.append([str(idx), file_path.name, size_kb, mtime])

        print(
            render_terminal_table(
                ["#", "Dosya Adı", "Boyut", "Değiştirilme Zamanı"],
                rows,
                max_total_width=_terminal_width(),
            )
        )
        print("  [0] Ana menüye dön")
        choice = _safe_input("\nÖnizlemek istediğiniz dosya numarası (0 = geri): ")
        if choice is None or choice.strip() == "0":
            return

        try:
            selected_idx = int(choice.strip())
            if not (1 <= selected_idx <= len(shown)):
                raise ValueError
        except ValueError:
            print(STYLE.yellow("Lütfen listeden geçerli bir numara girin."))
            continue

        chosen = shown[selected_idx - 1]
        try:
            content = chosen.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(STYLE.red(f"Dosya okunamadı: {exc}"))
            _pause()
            continue

        lines = content.splitlines()
        preview_limit = 70
        width = _terminal_width()
        print(f"\n{STYLE.cyan('=' * width)}")
        print(STYLE.bold(f"  Önizleme: {chosen.name} (Toplam {len(lines)} satır)"))
        print(STYLE.cyan("=" * width))
        for line in lines[:preview_limit]:
            print(line)
        if len(lines) > preview_limit:
            print(
                STYLE.dim(
                    f"\n... ({len(lines) - preview_limit} satır daha var. "
                    f"Tamamı için: less {chosen})"
                )
            )
        _pause()


def _handle_list_reports() -> None:
    """`reports/` altındaki Markdown raporlarını listeler ve önizler."""
    _browse_saved_files(
        list_reports(DEFAULT_REPORTS_DIR),
        heading="Üretilen Markdown Raporları (reports/)",
        empty_msg="Henüz üretilmiş bir Markdown raporu bulunamadı.",
    )


def _handle_list_logs() -> None:
    """`logs/` altındaki timestamp'li log dosyalarını listeler ve önizler."""
    _browse_saved_files(
        list_logs(DEFAULT_LOGS_DIR),
        heading="Kaydedilen Timestamp'li Log Dosyaları (logs/)",
        empty_msg="Henüz logs/ klasörüne kaydedilmiş bir log dosyası bulunamadı.",
    )


def run_interactive_menu() -> None:
    """SysPulse & GitGuard ana etkileşimli terminal menü döngüsünü çalıştırır."""
    while True:
        _print_banner()
        print("  [1] Tam Rapor Oluştur (SysPulse + GitGuard)")
        print("  [2] SysPulse — Tüm Sistem Analizleri (dmesg, journalctl, htop, vmstat, iotop)")
        print("  [3] SysPulse — Tekil Sistem Analizi Seç / Canlı htop")
        print("  [4] GitGuard — Git & GitHub Yönetimi ve Analizi")
        print("  [5] Araç & Yetki Ön Kontrolü (Sistem Hazırlığı)")
        print("  [6] Üretilen Markdown Raporlarını Listele ve Önizle (reports/)")
        print("  [7] Kaydedilen Log Dosyalarını Listele ve Önizle (logs/)")
        print("  [0] Çıkış")

        choice = _safe_input("\nSeçiminiz [0-7]: ")
        if choice is None:
            print(STYLE.cyan("\nSysPulse & GitGuard sonlandırıldı. İyi çalışmalar!"))
            return

        selected = choice.strip()
        if selected == "0":
            print(STYLE.cyan("\nSysPulse & GitGuard sonlandırıldı. İyi çalışmalar!"))
            return
        elif selected == "1":
            _handle_full_report()
        elif selected == "2":
            _handle_syspulse_all()
        elif selected == "3":
            _handle_syspulse_single()
        elif selected == "4":
            _handle_gitguard()
        elif selected == "5":
            _handle_readiness_check()
        elif selected == "6":
            _handle_list_reports()
        elif selected == "7":
            _handle_list_logs()
        else:
            print(STYLE.yellow("Geçersiz seçim. Lütfen 0 ile 7 arasında bir değer girin."))

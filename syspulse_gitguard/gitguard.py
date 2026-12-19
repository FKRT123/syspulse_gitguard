"""GitGuard: Git & GitHub etkileşimli yönetim, analiz ve raporlama modülü.

Kapsam:
- Depo kontrolü ve `git init` başlatma
- Durum (`git status -s`), dal listeleme/oluşturma/geçiş (`git branch`, `git checkout -b`)
- Son 10 commit grafiği (`git log --oneline --graph -n 10`)
- Güvenli stage -> commit (boş mesaj engelli) -> push (dal onaylı + GitHub remote kontrolü)
- Branch, Commit ve Merge raporlama (`AnalysisSection`)
- Tüm Git komutlarında temizlenmiş Türkçe `stderr` hata açıklamaları
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .models import AnalysisSection, AnalysisStatus, CommandResult, SectionTable
from .runner import install_hint_for, run_command

ProgressCallback = Optional[Callable[[str], None]]

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass
class GitActionResult:
    """Etkileşimli Git/GitHub işlemlerinin standart dönüş nesnesi."""

    ok: bool
    message_tr: str
    hint_tr: str = ""
    output: str = ""
    command: str = ""


def clean_git_stderr(stderr: str) -> str:
    """Git stderr çıktısındaki ANSI kodlarını ve fatal/error/hint öneklerini temizler."""
    if not stderr:
        return ""
    no_ansi = _ANSI_ESCAPE_RE.sub("", stderr)
    cleaned_lines: List[str] = []
    for raw_line in no_ansi.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # 'hint:' satırları genellikle gürültülüdür; ana hatayı öne çıkaralım.
        if line.lower().startswith("hint:"):
            continue
        line = re.sub(r"^(fatal|error|warning):\s*", "", line, flags=re.IGNORECASE)
        if line:
            cleaned_lines.append(line)
    if cleaned_lines:
        return " | ".join(cleaned_lines[:2])
    # Yalnızca hint satırları varsa yine de ilk satırı temizleyip dön.
    fallback_lines = [
        re.sub(r"^hint:\s*", "", ln.strip(), flags=re.IGNORECASE)
        for ln in no_ansi.splitlines()
        if ln.strip()
    ]
    return fallback_lines[0] if fallback_lines else ""


def translate_git_error(
    stderr: str,
    stdout: str = "",
    returncode: Optional[int] = None,
) -> Tuple[str, str]:
    """Git/GitHub hata çıktısını temizleyip anlaşılır Türkçe açıklama ve öneri döndürür."""
    cleaned = clean_git_stderr(stderr) or clean_git_stderr(stdout)
    combined = f"{stderr}\n{stdout}".lower()

    if "not a git repository" in combined:
        return (
            "Bu klasör henüz bir Git deposu değil.",
            "Menüden 'git init' başlatabilir veya geçerli bir Git klasörü seçebilirsiniz.",
        )
    if "author identity unknown" in combined or "please tell me who you are" in combined:
        return (
            "Git kullanıcı adı (user.name) veya e-posta (user.email) tanımlı değil; commit oluşturulamadı.",
            "Önce kimlik bilgilerinizi ayarlayın: git config --global user.name \"Adınız\" && git config --global user.email \"eposta@ornek.com\"",
        )
    if "nothing to commit" in combined or "no changes added to commit" in combined:
        return (
            "Commit edilecek hazırlanmış (staged) bir değişiklik bulunmuyor.",
            "Önce dosyalarınızı 'git add' ile ekleyin veya değişiklik yapın.",
        )
    if "already exists" in combined and "branch" in combined:
        return (
            f"Belirtilen dal (branch) zaten mevcut. ({cleaned})",
            "Farklı bir dal adı girin veya mevcut dala geçiş (git checkout) seçeneğini kullanın.",
        )
    if "already exists" in combined and "remote" in combined:
        return (
            f"Belirtilen uzak depo (remote) adı zaten tanımlı. ({cleaned})",
            "Mevcut remote adresini güncellemek için 'git remote set-url' kullanılır.",
        )
    if "not a valid branch name" in combined or "invalid branch name" in combined:
        return (
            f"Geçersiz dal (branch) adı girdiniz. ({cleaned})",
            "Boşluk, '..', '~', '^', ':' veya '?' gibi özel karakterler kullanmadan yeni bir dal adı deneyin.",
        )
    if "your local changes to the following files would be overwritten" in combined:
        return (
            "Dal değiştirilemedi: Çalışma dizinindeki kaydedilmemiş yerel değişiklikler ezilecek.",
            "Önce değişikliklerinizi commit edin veya 'git stash' ile geçici olarak saklayın.",
        )
    if "did not match any file" in combined or "pathspec" in combined:
        return (
            f"Belirtilen dosya veya dal adı depoda bulunamadı. ({cleaned})",
            "Dosya yolunu veya dal adını 'git status -s' / 'git branch' ile kontrol edin.",
        )
    if "does not have any commits yet" in combined or "needed a single revision" in combined:
        return (
            "Depoda henüz hiç commit bulunmuyor.",
            "Önce en az bir dosyayı stage edip ilk commit'inizi oluşturun.",
        )
    if "has no upstream branch" in combined:
        return (
            "Aktif dal için uzak takip dalı (upstream) henüz ayarlanmamış.",
            "İlk gönderimde upstream tanımlamak için 'git push -u origin <dal_adı>' kullanılır.",
        )
    if "no configured push destination" in combined or "does not appear to be a git repository" in combined:
        return (
            "Uzak depo (GitHub/remote) tanımlı değil veya adrese erişilemiyor.",
            "Menüden GitHub uzak depo URL'si (origin) ekleyin: git remote add origin <repo-url>",
        )
    if (
        "authentication failed" in combined
        or "could not read username" in combined
        or "permission denied (publickey)" in combined
        or "repository not found" in combined
        or "invalid username or password" in combined
        or "terminal prompts disabled" in combined
    ):
        return (
            f"GitHub kimlik doğrulama veya depo erişim yetkisi başarısız oldu. ({cleaned})",
            "HTTPS için Personal Access Token (PAT) + credential helper (git config --global credential.helper store) veya SSH anahtarı (ssh-keygen) yapılandırın.",
        )
    if "non-fast-forward" in combined or "fetch first" in combined or "failed to push some refs" in combined:
        return (
            f"Push reddedildi: Uzak (GitHub) dalında yerelinizde olmayan yeni commit'ler bulunuyor. ({cleaned})",
            "Önce uzak değişiklikleri çekip birleştirin (git pull --rebase), ardından tekrar push yapın.",
        )
    if "could not resolve host" in combined or "unable to access" in combined or "connection timed out" in combined:
        return (
            f"GitHub sunucusuna bağlanılamadı (ağ/DNS hatası). ({cleaned})",
            "VirtualBox ağ bağlantınızı (NAT/Bridged) ve internet erişiminizi kontrol edin.",
        )
    if "merge conflict" in combined or "unmerged files" in combined or "unresolved conflict" in combined:
        return (
            f"Çözülmemiş birleştirme çakışması (merge conflict) nedeniyle işlem tamamlanamadı. ({cleaned})",
            "Çakışan dosyaları düzenleyip 'git add' yaptıktan sonra commit oluşturun.",
        )

    if cleaned:
        code_info = f" (Hata kodu: {returncode})" if returncode is not None else ""
        return (
            f"Git işlemi başarısız oldu{code_info}: {cleaned}",
            "Depo durumunu 'git status -s' ile kontrol edip işlemi tekrar deneyin.",
        )
    return (
        "Git komutu beklenmeyen bir hata ile sonlandı.",
        "Depo durumunu ve yetkilerinizi kontrol edin.",
    )


def run_git(
    args: Sequence[str],
    *,
    cwd: str,
    timeout: int = 20,
) -> CommandResult:
    """Git komutunu subprocess üzerinden güvenli, zaman aşımlı ve promptsız çalıştırır."""
    return run_command(
        ["git", *args],
        timeout=timeout,
        cwd=cwd,
        extra_env={"GIT_TERMINAL_PROMPT": "0"},
    )


def _format_failed_git_action(res: CommandResult, fallback_cmd: str = "") -> GitActionResult:
    """Başarısız bir CommandResult nesnesini temizlenmiş Türkçe GitActionResult'a çevirir."""
    if res.status == AnalysisStatus.MISSING_TOOL:
        return GitActionResult(
            ok=False,
            message_tr=res.warning_tr or "'git' komutu sistemde bulunamadı.",
            hint_tr=res.hint_tr or install_hint_for("git"),
            command=res.command_str or fallback_cmd,
        )
    if res.status == AnalysisStatus.PERMISSION_DENIED:
        return GitActionResult(
            ok=False,
            message_tr=res.warning_tr or "'git' komutunu çalıştırmak için yeterli yetki yok.",
            hint_tr=res.hint_tr or "Klasör/depo dosya izinlerini kontrol edin veya uygun kullanıcıyla çalıştırın.",
            command=res.command_str or fallback_cmd,
        )
    if res.status == AnalysisStatus.ERROR and "zaman aşımı" in res.warning_tr.lower():
        return GitActionResult(
            ok=False,
            message_tr=res.warning_tr,
            hint_tr=res.hint_tr or "Ağ bağlantısını kontrol edip tekrar deneyin.",
            command=res.command_str or fallback_cmd,
        )
    msg_tr, hint_tr = translate_git_error(res.stderr, res.stdout, res.returncode)
    return GitActionResult(
        ok=False,
        message_tr=msg_tr,
        hint_tr=hint_tr,
        output=res.stdout.strip(),
        command=res.command_str or fallback_cmd,
    )


# ---------------------------------------------------------------------------
# ETKİLEŞİMLİ GİT & GİTHUB İŞLEMLERİ
# ---------------------------------------------------------------------------
def is_git_repo(repo_path: str = ".") -> Tuple[bool, Optional[str], str]:
    """Verilen klasörün bir Git deposu içinde olup olmadığını kontrol eder."""
    if not shutil.which("git"):
        return False, None, f"'git' komutu sistemde kurulu değil. {install_hint_for('git')}"

    resolved = Path(repo_path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        return False, None, f"Klasör bulunamadı: {resolved}"

    res = run_git(["rev-parse", "--show-toplevel"], cwd=str(resolved), timeout=10)
    if res.ok and res.stdout.strip():
        return True, res.stdout.strip(), ""

    msg_tr, _hint = translate_git_error(res.stderr, res.stdout, res.returncode)
    return False, None, msg_tr


def init_git_repo(repo_path: str = ".", default_branch: str = "main") -> GitActionResult:
    """Bulunulan veya seçilen klasörde güvenli şekilde yeni bir Git deposu (`git init`) başlatır."""
    if not shutil.which("git"):
        return GitActionResult(
            ok=False,
            message_tr="'git' komutu sistemde bulunamadı.",
            hint_tr=install_hint_for("git"),
            command="git init",
        )

    resolved = Path(repo_path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        return GitActionResult(
            ok=False,
            message_tr=f"Geçersiz hedef klasör: {resolved}",
            hint_tr="Var olan bir dizin yolu belirtin.",
            command="git init",
        )

    res = run_git(["init", "-b", default_branch], cwd=str(resolved), timeout=10)
    # Eski Git sürümleri (< 2.28) '-b' seçeneğini desteklemeyebilir; standart 'git init' dene.
    if not res.ok and ("unknown switch" in res.stderr.lower() or "usage:" in res.stderr.lower()):
        res = run_git(["init"], cwd=str(resolved), timeout=10)

    if not res.ok:
        return _format_failed_git_action(res, "git init")

    return GitActionResult(
        ok=True,
        message_tr=f"Yeni Git deposu başarıyla başlatıldı: {resolved}",
        hint_tr="Artık dosya ekleyip (stage), ilk commit'inizi atabilir ve GitHub remote ekleyebilirsiniz.",
        output=res.stdout.strip(),
        command=res.command_str,
    )


def get_git_status_short(repo_path: str = ".") -> GitActionResult:
    """`git status -s` çıktısını ve anlaşılır Türkçe çalışma ağacı özetini döndürür."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git status -s")

    res = run_git(["status", "-s"], cwd=repo_root, timeout=10)
    if not res.ok:
        return _format_failed_git_action(res, "git status -s")

    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    if not lines:
        return GitActionResult(
            ok=True,
            message_tr="Çalışma ağacı tamamen temiz; bekleyen değişiklik yok.",
            output="(Değişiklik yok)",
            command="git status -s",
        )

    staged = 0
    modified = 0
    untracked = 0
    conflicts = 0
    for ln in lines:
        code = ln[:2]
        if code == "??":
            untracked += 1
        elif "U" in code or code in ("AA", "DD"):
            conflicts += 1
        else:
            if code[0] != " ":
                staged += 1
            if len(code) > 1 and code[1] != " ":
                modified += 1

    summary = (
        f"Toplam {len(lines)} kayıt bulundu: {staged} staged, "
        f"{modified} değiştirilmiş, {untracked} izlenmeyen"
        + (f", {conflicts} çakışmalı" if conflicts else "")
        + "."
    )
    return GitActionResult(
        ok=True,
        message_tr=summary,
        output="\n".join(lines),
        command="git status -s",
    )


def get_current_branch(repo_root: str) -> Tuple[str, bool, bool]:
    """Aktif dal adını, detached HEAD ve commit varlığı durumunu döndürür.

    Returns: `(branch_name, is_detached, has_commits)`
    """
    has_commits = _has_commits(repo_root)
    cur_res = run_git(["branch", "--show-current"], cwd=repo_root, timeout=10)
    current = cur_res.stdout.strip() if cur_res.ok else ""
    if current:
        return current, False, has_commits
    if has_commits:
        sha_res = run_git(["rev-parse", "--short", "HEAD"], cwd=repo_root, timeout=10)
        return f"DETACHED HEAD ({sha_res.stdout.strip() or 'HEAD'})", True, True
    sym_res = run_git(["symbolic-ref", "--short", "HEAD"], cwd=repo_root, timeout=10)
    return (sym_res.stdout.strip() if sym_res.ok else "main"), False, False


def list_git_branches(repo_path: str = ".") -> Tuple[GitActionResult, Dict[str, Any]]:
    """Yerel ve uzak dalları (`git branch`) yapılandırılmış biçimde listeler."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git branch"), {}

    current_branch, is_detached, has_commits = get_current_branch(repo_root)
    br_res = run_git(["branch", "-vv", "--no-color"], cwd=repo_root, timeout=10)
    if not br_res.ok:
        return _format_failed_git_action(br_res, "git branch -vv"), {}

    local_branches: List[str] = []
    local_rows: List[List[str]] = []
    for raw_line in br_res.stdout.splitlines():
        if not raw_line.strip():
            continue
        is_active = raw_line.startswith("*")
        cleaned = raw_line[2:].strip() if len(raw_line) >= 2 else raw_line.strip()
        parts = cleaned.split(None, 2)
        if not parts:
            continue
        name = parts[0]
        sha = parts[1] if len(parts) > 1 else "-"
        desc = parts[2] if len(parts) > 2 else "-"
        if not name.startswith("("):
            local_branches.append(name)
        local_rows.append(["* Aktif" if is_active else "", name, sha, desc[:75]])

    rem_res = run_git(["branch", "-r", "--no-color"], cwd=repo_root, timeout=10)
    remote_branches = [
        ln.strip()
        for ln in (rem_res.stdout.splitlines() if rem_res.ok else [])
        if ln.strip() and "->" not in ln
    ]

    info = {
        "repo_root": repo_root,
        "current_branch": current_branch,
        "is_detached": is_detached,
        "has_commits": has_commits,
        "local_branches": local_branches,
        "local_rows": local_rows,
        "remote_branches": remote_branches,
    }
    msg = (
        f"Aktif dal: '{current_branch}' | Yerel dal: {len(local_branches)} | Uzak dal: {len(remote_branches)}"
        if has_commits
        else f"Aktif dal: '{current_branch}' (henüz commit yapılmadı)"
    )
    return (
        GitActionResult(ok=True, message_tr=msg, output=br_res.stdout.strip(), command="git branch -vv"),
        info,
    )


def create_and_checkout_branch(repo_path: str, branch_name: str) -> GitActionResult:
    """Yeni bir dal oluşturur ve o dala geçiş yapar (`git checkout -b <dal>`)."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git checkout -b")

    cleaned_name = branch_name.strip()
    if not cleaned_name:
        return GitActionResult(
            ok=False,
            message_tr="Dal (branch) adı boş bırakılamaz.",
            hint_tr="Örnek dal adı: feature/yeni-ozellik veya bugfix/hata-duzeltme",
            command="git checkout -b",
        )

    # Dal adı formatını git'in kendi doğrulayıcısıyla kontrol et
    check_ref = run_git(["check-ref-format", "--branch", cleaned_name], cwd=repo_root, timeout=8)
    if not check_ref.ok:
        return GitActionResult(
            ok=False,
            message_tr=f"'{cleaned_name}' geçerli bir Git dal adı değil.",
            hint_tr="Boşluk, '..', '~', '^', ':' gibi özel karakterler kullanmadan geçerli bir ad girin.",
            command=f"git checkout -b {cleaned_name}",
        )

    res = run_git(["checkout", "-b", cleaned_name], cwd=repo_root, timeout=15)
    if not res.ok:
        return _format_failed_git_action(res, f"git checkout -b {cleaned_name}")

    return GitActionResult(
        ok=True,
        message_tr=f"Yeni dal '{cleaned_name}' oluşturuldu ve aktif dal olarak geçildi.",
        output=(res.stdout or res.stderr).strip(),
        command=f"git checkout -b {cleaned_name}",
    )


def checkout_branch(repo_path: str, branch_name: str) -> GitActionResult:
    """Var olan bir dala geçiş yapar (`git checkout <dal>`)."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git checkout")

    cleaned_name = branch_name.strip()
    if not cleaned_name:
        return GitActionResult(
            ok=False,
            message_tr="Geçiş yapılacak dal adı boş olamaz.",
            command="git checkout",
        )

    res = run_git(["checkout", cleaned_name], cwd=repo_root, timeout=15)
    if not res.ok:
        return _format_failed_git_action(res, f"git checkout {cleaned_name}")

    return GitActionResult(
        ok=True,
        message_tr=f"'{cleaned_name}' dalına başarıyla geçiş yapıldı.",
        output=(res.stdout or res.stderr).strip(),
        command=f"git checkout {cleaned_name}",
    )


def get_recent_commits_graph(repo_path: str = ".", limit: int = 10) -> GitActionResult:
    """Son commit geçmişini grafikli biçimde (`git log --oneline --graph -n 10`) döndürür."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command=f"git log --oneline --graph -n {limit}")

    if not _has_commits(repo_root):
        return GitActionResult(
            ok=True,
            message_tr="Depoda henüz hiç commit bulunmuyor.",
            hint_tr="Önce Stage + Commit akışı ile ilk commit'inizi oluşturun.",
            output="(Henüz commit yok)",
            command=f"git log --oneline --graph -n {limit}",
        )

    res = run_git(
        ["log", "--oneline", "--graph", "--decorate", f"-n{limit}"],
        cwd=repo_root,
        timeout=10,
    )
    if not res.ok:
        return _format_failed_git_action(res, f"git log --oneline --graph -n {limit}")

    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    return GitActionResult(
        ok=True,
        message_tr=f"Son {len(lines)} commit geçmişi listelendi.",
        output=res.stdout.rstrip(),
        command=f"git log --oneline --graph --decorate -n {limit}",
    )


def list_remotes(repo_path: str = ".") -> Tuple[GitActionResult, Dict[str, str]]:
    """Tanımlı uzak depoları (GitHub / remote URL'leri) döndürür."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git remote -v"), {}

    res = run_git(["remote", "-v"], cwd=repo_root, timeout=10)
    if not res.ok:
        return _format_failed_git_action(res, "git remote -v"), {}

    remotes: Dict[str, str] = {}
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            name, url = parts[0], parts[1]
            # push URL'sini tercih et
            if name not in remotes or (len(parts) >= 3 and "push" in parts[2]):
                remotes[name] = url

    msg = (
        f"{len(remotes)} adet uzak depo (remote) tanımlı."
        if remotes
        else "Henüz tanımlı bir uzak depo (GitHub/remote) yok."
    )
    return GitActionResult(ok=True, message_tr=msg, output=res.stdout.strip(), command="git remote -v"), remotes


def configure_remote(repo_path: str, remote_name: str, url: str) -> GitActionResult:
    """Uzak depo (örn. GitHub `origin`) ekler veya mevcutsa URL'sini günceller."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git remote")

    rname = remote_name.strip()
    rurl = url.strip()
    if not rname or not rurl:
        return GitActionResult(
            ok=False,
            message_tr="Uzak depo adı ve URL boş bırakılamaz.",
            hint_tr="Örnek: origin -> https://github.com/kullanici/depo.git",
            command="git remote",
        )

    _res, existing = list_remotes(repo_root)
    if rname in existing:
        res = run_git(["remote", "set-url", rname, rurl], cwd=repo_root, timeout=10)
        action_verb = "güncellendi"
        cmd_str = f"git remote set-url {rname} {rurl}"
    else:
        res = run_git(["remote", "add", rname, rurl], cwd=repo_root, timeout=10)
        action_verb = "eklendi"
        cmd_str = f"git remote add {rname} {rurl}"

    if not res.ok:
        return _format_failed_git_action(res, cmd_str)

    return GitActionResult(
        ok=True,
        message_tr=f"Uzak depo '{rname}' ({rurl}) başarıyla {action_verb}.",
        command=cmd_str,
    )


def get_staged_files(repo_path: str = ".") -> List[str]:
    """Commit'e hazır (staged) dosyaları `git diff --cached --name-status` ile döndürür."""
    ok, repo_root, _err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return []
    res = run_git(["diff", "--cached", "--name-status"], cwd=repo_root, timeout=10)
    if not res.ok:
        return []
    return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]


def stage_changes(
    repo_path: str = ".",
    *,
    paths: Optional[Sequence[str]] = None,
    stage_all: bool = False,
) -> GitActionResult:
    """Değişiklikleri commit için stage alanına ekler (`git add`)."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git add")

    if stage_all:
        args = ["add", "-A"]
        cmd_str = "git add -A"
    else:
        cleaned_paths = [p.strip() for p in (paths or []) if p and p.strip()]
        if not cleaned_paths:
            return GitActionResult(
                ok=False,
                message_tr="Stage edilecek en az bir dosya veya klasör yolu belirtmelisiniz.",
                hint_tr="Tüm değişiklikleri eklemek için 'Tüm değişiklikleri ekle (git add -A)' seçeneğini kullanın.",
                command="git add",
            )
        args = ["add", "--", *cleaned_paths]
        cmd_str = "git add -- " + " ".join(cleaned_paths)

    res = run_git(args, cwd=repo_root, timeout=15)
    if not res.ok:
        return _format_failed_git_action(res, cmd_str)

    staged_files = get_staged_files(repo_root)
    return GitActionResult(
        ok=True,
        message_tr=f"Stage işlemi tamamlandı. Commit'e hazır dosya sayısı: {len(staged_files)}.",
        output="\n".join(staged_files) if staged_files else "(Staged değişiklik yok)",
        command=cmd_str,
    )


def commit_changes(repo_path: str, message: str) -> GitActionResult:
    """Staged değişiklikleri commit eder; boş commit mesajını kesinlikle engeller."""
    if not message or not message.strip():
        return GitActionResult(
            ok=False,
            message_tr="Commit mesajı boş olamaz! Anlamlı bir commit açıklaması girmeniz gerekir.",
            hint_tr="Örnek: 'feat: vmstat ve iotop yetki fallback desteği eklendi'",
            command="git commit",
        )

    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git commit")

    staged_files = get_staged_files(repo_root)
    if not staged_files:
        return GitActionResult(
            ok=False,
            message_tr="Commit edilecek hazırlanmış (staged) dosya bulunamadı.",
            hint_tr="Önce değişiklikleri 'git add' ile stage alanına ekleyin.",
            command="git commit",
        )

    cleaned_msg = message.strip()
    res = run_git(["commit", "-m", cleaned_msg], cwd=repo_root, timeout=15)
    if not res.ok:
        return _format_failed_git_action(res, "git commit -m <mesaj>")

    first_line = res.stdout.strip().splitlines()[0] if res.stdout.strip() else ""
    return GitActionResult(
        ok=True,
        message_tr=f"Commit başarıyla oluşturuldu: {first_line or cleaned_msg}",
        output=res.stdout.strip(),
        command=f'git commit -m "{cleaned_msg}"',
    )


def get_push_target(repo_path: str = ".", remote: str = "origin") -> Tuple[GitActionResult, Dict[str, Any]]:
    """Push öncesi hedef remote, aktif branch ve upstream durumunu doğrular."""
    ok, repo_root, err = is_git_repo(repo_path)
    if not ok or repo_root is None:
        return GitActionResult(ok=False, message_tr=err, command="git push"), {}

    branch, is_detached, has_commits = get_current_branch(repo_root)
    if not has_commits:
        return (
            GitActionResult(
                ok=False,
                message_tr="Depoda henüz hiç commit bulunmadığı için push yapılamaz.",
                hint_tr="Önce en az bir commit oluşturun.",
                command="git push",
            ),
            {},
        )
    if is_detached:
        return (
            GitActionResult(
                ok=False,
                message_tr=f"Depo 'detached HEAD' durumunda ({branch}); doğrudan push yapılamaz.",
                hint_tr="Önce yeni bir dal oluşturup (git checkout -b <dal>) o dala geçin.",
                command="git push",
            ),
            {},
        )

    rem_res, remotes = list_remotes(repo_root)
    if not rem_res.ok:
        return rem_res, {}
    if not remotes:
        return (
            GitActionResult(
                ok=False,
                message_tr="Tanımlı bir uzak depo (GitHub/remote) bulunamadı.",
                hint_tr="Önce GitHub depo URL'sini 'origin' olarak ekleyin.",
                command="git push",
            ),
            {},
        )

    chosen_remote = remote if remote in remotes else next(iter(remotes.keys()))
    upstream_res = run_git(
        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
        cwd=repo_root,
        timeout=8,
    )
    has_upstream = upstream_res.ok and bool(upstream_res.stdout.strip())

    target = {
        "repo_root": repo_root,
        "remote": chosen_remote,
        "remote_url": remotes[chosen_remote],
        "branch": branch,
        "has_upstream": has_upstream,
        "upstream": upstream_res.stdout.strip() if has_upstream else "",
        "remotes": remotes,
    }
    return (
        GitActionResult(
            ok=True,
            message_tr=f"Hedef hazır: {chosen_remote}/{branch} ({remotes[chosen_remote]})",
            command=f"git push {'-u ' if not has_upstream else ''}{chosen_remote} {branch}",
        ),
        target,
    )


def push_branch(
    repo_path: str = ".",
    *,
    remote: str = "origin",
    branch: Optional[str] = None,
    confirmed: bool = False,
) -> GitActionResult:
    """Aktif dalı uzak (GitHub) depoya gönderir; açık onay (`confirmed=True`) olmadan çalışmaz."""
    if not confirmed:
        return GitActionResult(
            ok=False,
            message_tr="Push işlemi iptal edildi: Gönderim öncesi hedef dal için kullanıcı onayı gereklidir.",
            command="git push",
        )

    target_res, target = get_push_target(repo_path, remote=remote)
    if not target_res.ok or not target:
        return target_res

    repo_root = str(target["repo_root"])
    chosen_remote = str(target["remote"])
    chosen_branch = (branch or str(target["branch"])).strip()
    has_upstream = bool(target["has_upstream"])

    args = ["push", "-u", chosen_remote, chosen_branch] if not has_upstream else ["push", chosen_remote, chosen_branch]
    cmd_str = "git " + " ".join(args)

    res = run_git(args, cwd=repo_root, timeout=30)
    if not res.ok:
        return _format_failed_git_action(res, cmd_str)

    combined_out = "\n".join(part for part in (res.stdout.strip(), res.stderr.strip()) if part)
    return GitActionResult(
        ok=True,
        message_tr=f"'{chosen_branch}' dalı '{chosen_remote}' uzak deposuna başarıyla gönderildi.",
        output=combined_out or "Push tamamlandı.",
        command=cmd_str,
    )


# ---------------------------------------------------------------------------
# RAPORLAMA ANALİZLERİ (BRANCH, COMMIT, MERGE)
# ---------------------------------------------------------------------------
def _validate_repo(repo_path: str) -> Tuple[Optional[str], Optional[AnalysisSection]]:
    """Git aracını ve hedef dizinin geçerli bir Git deposu olduğunu doğrular."""
    if not shutil.which("git"):
        return None, AnalysisSection(
            key="git_guard",
            title="GitGuard Depo Analizi",
            category="GitGuard",
            status=AnalysisStatus.MISSING_TOOL,
            summary="'git' komutu sistemde bulunamadı.",
            warnings=["Git kurulu olmadığı için depo analizi yapılamadı."],
            recommendations=[install_hint_for("git")],
        )

    resolved = Path(repo_path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        return None, AnalysisSection(
            key="git_guard",
            title="GitGuard Depo Analizi",
            category="GitGuard",
            status=AnalysisStatus.ERROR,
            summary=f"Belirtilen dizin bulunamadı veya geçerli bir klasör değil: {resolved}",
            warnings=[f"Geçersiz hedef dizin: {resolved}"],
            recommendations=["Mevcut bir Git proje dizini yolu girin."],
        )

    check = run_git(["rev-parse", "--show-toplevel"], cwd=str(resolved), timeout=10)
    if not check.ok:
        msg_tr, hint_tr = translate_git_error(check.stderr, check.stdout, check.returncode)
        return None, AnalysisSection(
            key="git_guard",
            title="GitGuard Depo Analizi",
            category="GitGuard",
            status=AnalysisStatus.NOT_APPLICABLE,
            summary=f"'{resolved}' dizini bir Git deposu değil.",
            warnings=[msg_tr],
            recommendations=[hint_tr],
            command_used=check.command_str,
        )

    repo_root = check.stdout.strip() or str(resolved)
    return repo_root, None


def _has_commits(repo_root: str) -> bool:
    """Depoda en az bir commit (geçerli HEAD) olup olmadığını kontrol eder."""
    head_res = run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root, timeout=10)
    return head_res.ok


def analyze_git_branches(repo_path: str = ".") -> AnalysisSection:
    """Git dallarını, aktif dalı, upstream farklarını ve çalışma ağacı durumunu analiz eder."""
    repo_root, err_section = _validate_repo(repo_path)
    if err_section is not None or repo_root is None:
        assert err_section is not None
        err_section.key = "git_branch"
        err_section.title = "Git Dal (Branch) ve Çalışma Ağacı Analizi"
        return err_section

    current_branch, detached_head, has_head = get_current_branch(repo_root)
    warnings: List[str] = []
    recommendations: List[str] = []

    if detached_head:
        warnings.append(
            f"Depo şu anda 'detached HEAD' durumunda ({current_branch}). "
            "Yapılacak yeni commit'ler bir dala bağlı kalmayabilir."
        )
        recommendations.append("Yeni bir dal oluşturmak için: git checkout -b <yeni-dal-adı>")
    elif not has_head:
        current_branch = f"{current_branch} (henüz commit yok)"
        warnings.append("Depoda henüz hiç commit bulunmuyor (yeni başlatılmış depo).")

    # Yerel dallar (detaylı)
    local_res = run_git(
        [
            "for-each-ref",
            "--format=%(HEAD)%x1f%(refname:short)%x1f%(objectname:short)%x1f%(committerdate:short)%x1f%(upstream:short)%x1f%(upstream:track)",
            "refs/heads",
        ],
        cwd=repo_root,
        timeout=10,
    )
    local_rows: List[List[str]] = []
    if local_res.ok:
        for line in local_res.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\x1f")
            if len(parts) >= 6:
                head_mark = "Aktif" if parts[0].strip() == "*" else ""
                local_rows.append(
                    [
                        head_mark,
                        parts[1],
                        parts[2],
                        parts[3],
                        parts[4] or "-",
                        parts[5].strip() or "-",
                    ]
                )

    # Uzak dallar ve remote'lar
    remote_res = run_git(["branch", "-r", "--no-color"], cwd=repo_root, timeout=10)
    remote_branches = [
        line.strip()
        for line in (remote_res.stdout.splitlines() if remote_res.ok else [])
        if line.strip() and "->" not in line
    ]
    _r_res, remotes = list_remotes(repo_root)

    # Çalışma ağacı (git status -s)
    status_res = run_git(["status", "-s"], cwd=repo_root, timeout=10)
    staged_count = 0
    modified_count = 0
    untracked_count = 0
    conflict_count = 0
    dirty_lines: List[str] = []

    if status_res.ok:
        for line in status_res.stdout.splitlines():
            if not line.strip():
                continue
            dirty_lines.append(line)
            code = line[:2]
            if code == "??":
                untracked_count += 1
            elif "U" in code or code in ("AA", "DD"):
                conflict_count += 1
            else:
                if code[0] != " ":
                    staged_count += 1
                if len(code) > 1 and code[1] != " ":
                    modified_count += 1

    # Upstream ahead/behind kontrolü
    upstream_status = "Upstream tanımlı değil"
    if has_head and not detached_head:
        ab_res = run_git(["rev-list", "--left-right", "--count", "HEAD...@{u}"], cwd=repo_root, timeout=10)
        if ab_res.ok and ab_res.stdout.strip():
            tokens = ab_res.stdout.strip().split()
            if len(tokens) == 2:
                ahead, behind = int(tokens[0]), int(tokens[1])
                upstream_status = f"{ahead} ileri (ahead), {behind} geri (behind)"
                if behind > 0:
                    warnings.append(f"Aktif dal uzak (upstream) dalın {behind} commit gerisinde.")
                    recommendations.append("Uzak değişiklikleri almak için: git pull --rebase (veya git pull)")
                if ahead > 0:
                    recommendations.append(f"Uzak depoya gönderilmemiş {ahead} yerel commit var: git push")

    if conflict_count > 0:
        warnings.append(f"Çalışma ağacında {conflict_count} çakışmalı (unmerged) dosya tespit edildi!")
        recommendations.append("Çakışmaları çözüp 'git add' ve 'git commit' ile tamamlayın.")
    if staged_count > 0 or modified_count > 0 or untracked_count > 0:
        warnings.append(
            f"Çalışma dizini temiz değil: {staged_count} staged, {modified_count} değiştirilmiş, "
            f"{untracked_count} izlenmeyen dosya var."
        )

    status = AnalysisStatus.WARNING if warnings else AnalysisStatus.OK
    summary = (
        f"Depo: {os.path.basename(repo_root)} | Aktif dal: {current_branch} | "
        f"Yerel dal: {len(local_rows)}, Uzak dal: {len(remote_branches)} | "
        f"Değişiklik: {len(dirty_lines)} dosya."
    )

    metrics: Dict[str, str] = {
        "Depo Yolu": repo_root,
        "Aktif Dal": current_branch,
        "Yerel Dal Sayısı": str(len(local_rows)),
        "Uzak Dal Sayısı": str(len(remote_branches)),
        "Uzak Depo (Remote)": ", ".join(f"{k} ({v})" for k, v in remotes.items()) if remotes else "Tanımlı değil",
        "Upstream Durumu": upstream_status,
        "Çalışma Dizini": (
            "Temiz"
            if not dirty_lines
            else f"{staged_count} staged / {modified_count} değiştirilmiş / {untracked_count} izlenmeyen"
        ),
    }

    tables = [
        SectionTable(
            title="Yerel Dallar (Branches)",
            headers=["Durum", "Dal Adı", "Son Commit", "Tarih", "Upstream", "Senkron"],
            rows=local_rows,
            empty_message="Yerel dal bulunamadı (henüz commit yapılmamış olabilir).",
        )
    ]
    if remote_branches:
        tables.append(
            SectionTable(
                title="Uzak Dallar (Remote Branches)",
                headers=["#", "Uzak Dal"],
                rows=[[str(i), rb] for i, rb in enumerate(remote_branches[:20], start=1)],
            )
        )

    raw_outputs: List[Tuple[str, str]] = []
    if dirty_lines:
        raw_outputs.append(("git status -s (ilk 20 kayıt)", "\n".join(dirty_lines[:20])))

    return AnalysisSection(
        key="git_branch",
        title="Git Dal (Branch) ve Çalışma Ağacı Analizi",
        category="GitGuard",
        status=status,
        summary=summary,
        metrics=metrics,
        warnings=warnings,
        recommendations=recommendations,
        tables=tables,
        raw_outputs=raw_outputs,
        command_used="git branch / git for-each-ref / git status -s",
    )


def analyze_git_commits(repo_path: str = ".", limit: int = 10) -> AnalysisSection:
    """Git commit geçmişini, grafikli son kayıtları ve yazar katkılarını analiz eder."""
    repo_root, err_section = _validate_repo(repo_path)
    if err_section is not None or repo_root is None:
        assert err_section is not None
        err_section.key = "git_commit"
        err_section.title = "Git Commit Geçmişi Analizi"
        return err_section

    if not _has_commits(repo_root):
        return AnalysisSection(
            key="git_commit",
            title="Git Commit Geçmişi Analizi",
            category="GitGuard",
            status=AnalysisStatus.WARNING,
            summary="Depoda henüz hiç commit yapılmamış.",
            metrics={"Depo Yolu": repo_root, "Toplam Commit": "0"},
            warnings=["Analiz edilecek commit geçmişi bulunamadı."],
            recommendations=["İlk commit'i oluşturmak için: git add -A && git commit -m 'İlk commit'"],
            command_used="git rev-parse --verify HEAD",
        )

    total_res = run_git(["rev-list", "--count", "HEAD"], cwd=repo_root, timeout=10)
    week_res = run_git(["rev-list", "--count", "--since=7 days ago", "HEAD"], cwd=repo_root, timeout=10)
    log_res = run_git(
        ["log", f"-n{limit}", "--date=short", "--pretty=format:%h%x1f%an%x1f%ad%x1f%s"],
        cwd=repo_root,
        timeout=10,
    )
    graph_res = run_git(
        ["log", "--oneline", "--graph", "--decorate", f"-n{limit}"],
        cwd=repo_root,
        timeout=10,
    )
    author_res = run_git(["shortlog", "-sn", "HEAD"], cwd=repo_root, timeout=10)

    total_commits = total_res.stdout.strip() if total_res.ok else "?"
    week_commits = week_res.stdout.strip() if week_res.ok else "?"

    commit_rows: List[List[str]] = []
    if log_res.ok:
        for line in log_res.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\x1f", 3)
            if len(parts) == 4:
                commit_rows.append([parts[0], parts[1][:30], parts[2], parts[3][:90]])

    author_rows: List[List[str]] = []
    if author_res.ok:
        for line in author_res.stdout.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split("\t", 1)
            if len(parts) != 2:
                parts = stripped.split(None, 1)
            if len(parts) == 2:
                author_rows.append([parts[1].strip(), parts[0].strip()])

    last_commit_info = (
        f"{commit_rows[0][0]} ({commit_rows[0][2]}) - {commit_rows[0][3]}"
        if commit_rows
        else "bilinmiyor"
    )

    metrics = {
        "Depo Yolu": repo_root,
        "Toplam Commit (HEAD)": total_commits,
        "Son 7 Gündeki Commit": week_commits,
        "Katkıda Bulunan Yazar Sayısı": str(len(author_rows)),
        "Son Commit": last_commit_info,
    }

    summary = (
        f"Aktif dalda toplam {total_commits} commit (son 7 günde {week_commits}) ve "
        f"{len(author_rows)} farklı yazar tespit edildi."
    )

    tables = [
        SectionTable(
            title=f"Son {min(limit, len(commit_rows))} Commit Kaydı",
            headers=["Hash", "Yazar", "Tarih", "Mesaj"],
            rows=commit_rows,
            empty_message="Commit kaydı okunamadı.",
        ),
        SectionTable(
            title="Yazar Bazlı Commit Dağılımı",
            headers=["Yazar", "Commit Sayısı"],
            rows=author_rows[:15],
            empty_message="Yazar istatistiği alınamadı.",
        ),
    ]

    raw_outputs: List[Tuple[str, str]] = []
    if graph_res.ok and graph_res.stdout.strip():
        raw_outputs.append((f"git log --oneline --graph -n {limit}", graph_res.stdout.rstrip()))

    return AnalysisSection(
        key="git_commit",
        title="Git Commit Geçmişi Analizi",
        category="GitGuard",
        status=AnalysisStatus.OK,
        summary=summary,
        metrics=metrics,
        tables=tables,
        raw_outputs=raw_outputs,
        command_used=f"git log --oneline --graph -n {limit} / git shortlog -sn HEAD",
    )


def analyze_git_merges(repo_path: str = ".", limit: int = 10) -> AnalysisSection:
    """Git merge geçmişini, devam eden çakışmaları ve birleştirilmemiş dalları analiz eder."""
    repo_root, err_section = _validate_repo(repo_path)
    if err_section is not None or repo_root is None:
        assert err_section is not None
        err_section.key = "git_merge"
        err_section.title = "Git Birleştirme (Merge) ve Çakışma Analizi"
        return err_section

    if not _has_commits(repo_root):
        return AnalysisSection(
            key="git_merge",
            title="Git Birleştirme (Merge) ve Çakışma Analizi",
            category="GitGuard",
            status=AnalysisStatus.WARNING,
            summary="Depoda henüz commit olmadığı için merge analizi uygulanamadı.",
            metrics={"Depo Yolu": repo_root, "Toplam Merge Commit": "0"},
            warnings=["Henüz commit geçmişi bulunmuyor."],
            command_used="git rev-parse --verify HEAD",
        )

    warnings: List[str] = []
    recommendations: List[str] = []

    merge_head_res = run_git(["rev-parse", "--verify", "-q", "MERGE_HEAD"], cwd=repo_root, timeout=10)
    merge_in_progress = merge_head_res.ok

    conflict_res = run_git(["diff", "--name-only", "--diff-filter=U"], cwd=repo_root, timeout=10)
    conflict_files = [
        line.strip()
        for line in (conflict_res.stdout.splitlines() if conflict_res.ok else [])
        if line.strip()
    ]

    if merge_in_progress:
        warnings.append("Depoda şu anda tamamlanmamış bir MERGE işlemi devam ediyor (MERGE_HEAD mevcut)!")
        recommendations.append(
            "Birleştirmeyi tamamlamak için çakışmaları çözüp 'git commit' yapın veya "
            "iptal etmek için 'git merge --abort' kullanın."
        )
    if conflict_files:
        warnings.append(f"Birleştirme çakışması (merge conflict) içeren {len(conflict_files)} dosya var!")

    merged_res = run_git(["branch", "--merged", "--no-color"], cwd=repo_root, timeout=10)
    unmerged_res = run_git(["branch", "--no-merged", "--no-color"], cwd=repo_root, timeout=10)

    merged_branches = [
        line.lstrip("* ").strip()
        for line in (merged_res.stdout.splitlines() if merged_res.ok else [])
        if line.strip()
    ]
    unmerged_branches = [
        line.lstrip("* ").strip()
        for line in (unmerged_res.stdout.splitlines() if unmerged_res.ok else [])
        if line.strip()
    ]

    if unmerged_branches:
        warnings.append(
            f"Aktif dala henüz birleştirilmemiş {len(unmerged_branches)} yerel dal var: "
            f"{', '.join(unmerged_branches[:5])}"
        )
        recommendations.append(
            "Birleştirilmemiş dalları gözden geçirip güncel tutun veya artık gerekmiyorsa temizleyin."
        )

    merge_count_res = run_git(["rev-list", "--merges", "--count", "HEAD"], cwd=repo_root, timeout=10)
    merge_log_res = run_git(
        [
            "log",
            "--merges",
            f"-n{limit}",
            "--date=short",
            "--pretty=format:%h%x1f%an%x1f%ad%x1f%p%x1f%s",
        ],
        cwd=repo_root,
        timeout=10,
    )

    total_merges = merge_count_res.stdout.strip() if merge_count_res.ok else "0"
    merge_rows: List[List[str]] = []
    if merge_log_res.ok:
        for line in merge_log_res.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\x1f", 4)
            if len(parts) == 5:
                parents_short = " + ".join(p[:7] for p in parts[3].split())
                merge_rows.append([parts[0], parts[1][:25], parts[2], parents_short, parts[4][:80]])

    status = AnalysisStatus.WARNING if warnings else AnalysisStatus.OK
    summary = (
        f"Toplam {total_merges} merge commit bulundu | "
        f"Devam eden merge: {'EVET' if merge_in_progress else 'Hayır'} | "
        f"Çakışan dosya: {len(conflict_files)} | "
        f"Birleştirilmemiş dal: {len(unmerged_branches)}."
    )

    metrics = {
        "Depo Yolu": repo_root,
        "Toplam Merge Commit": total_merges,
        "Devam Eden Merge": "EVET (MERGE_HEAD aktif)" if merge_in_progress else "Hayır",
        "Çakışan Dosya Sayısı": str(len(conflict_files)),
        "Birleştirilmiş Yerel Dal": str(len(merged_branches)),
        "Birleştirilmemiş Yerel Dal": str(len(unmerged_branches)),
    }

    tables: List[SectionTable] = []
    if conflict_files:
        tables.append(
            SectionTable(
                title="Çakışan (Unmerged) Dosyalar",
                headers=["#", "Dosya Yolu"],
                rows=[[str(i), path] for i, path in enumerate(conflict_files, start=1)],
            )
        )

    tables.append(
        SectionTable(
            title=f"Son {min(limit, len(merge_rows))} Merge Commit Kaydı",
            headers=["Hash", "Yazar", "Tarih", "Ebeveynler", "Mesaj"],
            rows=merge_rows,
            empty_message="Aktif dalda merge commit kaydı bulunamadı (fast-forward veya lineer geçmiş).",
        )
    )

    if unmerged_branches:
        tables.append(
            SectionTable(
                title="Henüz Birleştirilmemiş Yerel Dallar (--no-merged)",
                headers=["#", "Dal Adı"],
                rows=[[str(i), br] for i, br in enumerate(unmerged_branches, start=1)],
            )
        )

    return AnalysisSection(
        key="git_merge",
        title="Git Birleştirme (Merge) ve Çakışma Analizi",
        category="GitGuard",
        status=status,
        summary=summary,
        metrics=metrics,
        warnings=warnings,
        recommendations=recommendations,
        tables=tables,
        command_used=f"git log --merges -n{limit} / git branch --no-merged / git diff --diff-filter=U",
    )


def run_all_gitguard(
    repo_path: str = ".",
    on_progress: ProgressCallback = None,
) -> List[AnalysisSection]:
    """Belirtilen Git deposu için branch, commit ve merge analizlerini çalıştırır."""
    repo_root, err_section = _validate_repo(repo_path)
    if err_section is not None or repo_root is None:
        assert err_section is not None
        return [err_section]

    tasks = [
        ("Git dal (branch) ve çalışma ağacı analiz ediliyor...", analyze_git_branches),
        ("Git commit geçmişi ve yazar istatistikleri toplanıyor...", analyze_git_commits),
        ("Git merge geçmişi ve çakışma durumu inceleniyor...", analyze_git_merges),
    ]
    results: List[AnalysisSection] = []
    for label, func in tasks:
        if on_progress:
            on_progress(label)
        results.append(func(repo_root))
    return results

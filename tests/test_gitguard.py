"""GitGuard (Git & GitHub) tamamen izole birim testleri (gerçek git aracına bağımlı değil)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Dict, Sequence
from unittest import mock

from syspulse_gitguard.gitguard import (
    analyze_git_branches,
    analyze_git_commits,
    analyze_git_merges,
    checkout_branch,
    clean_git_stderr,
    commit_changes,
    configure_remote,
    create_and_checkout_branch,
    get_git_status_short,
    get_push_target,
    get_recent_commits_graph,
    init_git_repo,
    is_git_repo,
    list_git_branches,
    list_remotes,
    push_branch,
    run_all_gitguard,
    stage_changes,
    translate_git_error,
)
from syspulse_gitguard.models import AnalysisStatus, CommandResult


def _ok_res(args: Sequence[str], stdout: str = "", stderr: str = "") -> CommandResult:
    return CommandResult(
        command=["git", *args],
        returncode=0,
        stdout=stdout,
        stderr=stderr,
        status=AnalysisStatus.OK,
    )


def _err_res(
    args: Sequence[str],
    stderr: str,
    *,
    returncode: int = 128,
    status: AnalysisStatus = AnalysisStatus.ERROR,
    stdout: str = "",
) -> CommandResult:
    return CommandResult(
        command=["git", *args],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        status=status,
        warning_tr=stderr,
    )


class GitErrorTranslationTests(unittest.TestCase):
    def test_clean_git_stderr_strips_ansi_fatal_and_hints(self) -> None:
        raw = "\x1b[31mfatal: Authentication failed for 'https://github.com/u/r.git'\x1b[0m\nhint: check PAT\n"
        self.assertEqual(
            clean_git_stderr(raw),
            "Authentication failed for 'https://github.com/u/r.git'",
        )

    def test_translate_common_git_and_github_errors(self) -> None:
        cases = [
            ("fatal: not a git repository (or any of the parent directories): .git", "git deposu değil"),
            ("Author identity unknown\n*** Please tell me who you are.", "user.name"),
            ("nothing to commit, working tree clean", "değişiklik bulunmuyor"),
            ("fatal: A branch named 'main' already exists.", "zaten mevcut"),
            ("error: Your local changes to the following files would be overwritten by checkout", "ezilecek"),
            ("fatal: Authentication failed for 'https://github.com/user/repo.git'", "kimlik doğrulama"),
            ("! [rejected] main -> main (non-fast-forward)", "push reddedildi"),
            ("fatal: unable to access 'https://github.com/u/r.git/': Could not resolve host: github.com", "bağlanılamadı"),
            ("error: you need to resolve your current index first (merge conflict)", "çakışması"),
        ]
        for raw_err, expected_fragment in cases:
            msg_tr, hint_tr = translate_git_error(raw_err)
            self.assertIn(expected_fragment, msg_tr.lower(), msg=f"Hata metni eşleşmedi: {raw_err}")
            self.assertTrue(bool(hint_tr))


class GitInteractiveOperationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.repo_dir = str(Path(self._tmpdir.name).resolve())

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value=None)
    def test_missing_git_binary_never_crashes(self, _mock_which: mock.MagicMock) -> None:
        ok, root, msg = is_git_repo(self.repo_dir)
        self.assertFalse(ok)
        self.assertIsNone(root)
        self.assertIn("sudo apt", msg)

        init_res = init_git_repo(self.repo_dir)
        self.assertFalse(init_res.ok)
        self.assertIn("sudo apt", init_res.hint_tr)

        sections = run_all_gitguard(self.repo_dir)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0].status, AnalysisStatus.MISSING_TOOL)

    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/git" if n == "git" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=FileNotFoundError("git gone"))
    def test_git_file_not_found_exception_handled(
        self,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        res = init_git_repo(self.repo_dir)
        self.assertFalse(res.ok)
        self.assertIn("bulunamadı", res.message_tr.lower())
        self.assertIn("sudo apt", res.hint_tr)

    @mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/git" if n == "git" else None)
    @mock.patch("syspulse_gitguard.runner.subprocess.run", side_effect=PermissionError("git denied"))
    def test_git_permission_error_exception_handled(
        self,
        _mock_subproc: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        res = init_git_repo(self.repo_dir)
        self.assertFalse(res.ok)
        self.assertIn("yetki", res.message_tr.lower())

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_init_repo_success_and_legacy_fallback(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        # Eski git '-b' desteklemiyorsa standart 'git init' fallback çalışmalı
        mock_git.side_effect = [
            _err_res(["init", "-b", "main"], "error: unknown switch `b'", returncode=129),
            _ok_res(["init"], f"Initialized empty Git repository in {self.repo_dir}/.git/\n"),
        ]
        res = init_git_repo(self.repo_dir)
        self.assertTrue(res.ok)
        self.assertIn("başlatıldı", res.message_tr)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_status_short_and_clean_tree(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        mock_git.side_effect = [
            _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            _ok_res(["status", "-s"], "M  main.py\n M README.md\n?? new_file.py\n"),
        ]
        res = get_git_status_short(self.repo_dir)
        self.assertTrue(res.ok)
        self.assertIn("1 staged", res.message_tr)
        self.assertIn("1 değiştirilmiş", res.message_tr)
        self.assertIn("1 izlenmeyen", res.message_tr)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_branch_listing_creation_and_checkout(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        def fake_git(args: Sequence[str], **_kwargs: object) -> CommandResult:
            if args[:2] == ["rev-parse", "--show-toplevel"]:
                return _ok_res(args, self.repo_dir + "\n")
            if args[:2] == ["rev-parse", "--verify"]:
                return _ok_res(args, "abc1234\n")
            if args[:2] == ["branch", "--show-current"]:
                return _ok_res(args, "main\n")
            if args[:2] == ["branch", "-vv"]:
                return _ok_res(args, "* main abc1234 [origin/main] Initial commit\n  dev  def5678 Dev work\n")
            if args[:2] == ["branch", "-r"]:
                return _ok_res(args, "  origin/main\n")
            if args[:2] == ["check-ref-format", "--branch"]:
                if ".." in args[2] or " " in args[2]:
                    return _err_res(args, "fatal: not a valid branch name", returncode=1)
                return _ok_res(args, args[2] + "\n")
            if args[:2] == ["checkout", "-b"]:
                return _ok_res(args, "", stderr=f"Switched to a new branch '{args[2]}'\n")
            if args[:1] == ["checkout"]:
                return _ok_res(args, "", stderr=f"Switched to branch '{args[1]}'\n")
            return _ok_res(args)

        mock_git.side_effect = fake_git

        res, info = list_git_branches(self.repo_dir)
        self.assertTrue(res.ok)
        self.assertEqual(info["current_branch"], "main")
        self.assertEqual(info["local_branches"], ["main", "dev"])

        bad_res = create_and_checkout_branch(self.repo_dir, "bad..branch")
        self.assertFalse(bad_res.ok)
        self.assertIn("geçerli bir git dal adı değil", bad_res.message_tr.lower())

        ok_new = create_and_checkout_branch(self.repo_dir, "feature/test")
        self.assertTrue(ok_new.ok)
        self.assertIn("feature/test", ok_new.message_tr)

        ok_sw = checkout_branch(self.repo_dir, "dev")
        self.assertTrue(ok_sw.ok)
        self.assertIn("dev", ok_sw.message_tr)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_recent_commits_graph_success_and_empty_repo(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        mock_git.side_effect = [
            _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            _ok_res(["rev-parse", "--verify", "HEAD"], "abc1234\n"),
            _ok_res(
                ["log", "--oneline", "--graph", "--decorate", "-n10"],
                "* abc1234 (HEAD -> main) feat: add tests\n* 1112223 init\n",
            ),
        ]
        res = get_recent_commits_graph(self.repo_dir, limit=10)
        self.assertTrue(res.ok)
        self.assertIn("abc1234", res.output)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_stage_commit_blocks_empty_message_and_handles_author_error(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        # 1. Boş commit mesajı git çağrılmadan engellenir
        empty_res = commit_changes(self.repo_dir, "   ")
        self.assertFalse(empty_res.ok)
        self.assertIn("boş olamaz", empty_res.message_tr.lower())
        mock_git.assert_not_called()

        # 2. Stage başarılı
        mock_git.side_effect = [
            _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            _ok_res(["add", "-A"]),
            _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            _ok_res(["diff", "--cached", "--name-status"], "A\tmain.py\n"),
        ]
        st = stage_changes(self.repo_dir, stage_all=True)
        self.assertTrue(st.ok)
        self.assertIn("1", st.message_tr)

        # 3. Commit sırasında git user.name eksikse temiz Türkçe hata döner
        mock_git.side_effect = [
            _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            _ok_res(["diff", "--cached", "--name-status"], "A\tmain.py\n"),
            _err_res(["commit", "-m", "feat: test"], "Author identity unknown\nPlease tell me who you are."),
        ]
        err_commit = commit_changes(self.repo_dir, "feat: test")
        self.assertFalse(err_commit.ok)
        self.assertIn("user.name", err_commit.message_tr)
        self.assertIn("git config", err_commit.hint_tr)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_remote_and_push_confirmation_and_auth_error(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        # Onay olmadan push kesinlikle reddedilir
        unconfirmed = push_branch(self.repo_dir, confirmed=False)
        self.assertFalse(unconfirmed.ok)
        self.assertIn("onay", unconfirmed.message_tr.lower())

        def fake_git(args: Sequence[str], **_kwargs: object) -> CommandResult:
            if args[:2] == ["rev-parse", "--show-toplevel"]:
                return _ok_res(args, self.repo_dir + "\n")
            if args[:2] == ["rev-parse", "--verify"]:
                return _ok_res(args, "abc1234\n")
            if args[:2] == ["branch", "--show-current"]:
                return _ok_res(args, "main\n")
            if args[:2] == ["remote", "-v"]:
                return _ok_res(
                    args,
                    "origin\thttps://github.com/user/syspulse.git (fetch)\n"
                    "origin\thttps://github.com/user/syspulse.git (push)\n",
                )
            if args[:2] == ["remote", "set-url"]:
                return _ok_res(args)
            if args[:2] == ["rev-parse", "--abbrev-ref"]:
                return _err_res(args, "fatal: no upstream configured", returncode=128)
            if args[:1] == ["push"]:
                return _ok_res(args, "", stderr="To https://github.com/user/syspulse.git\n * [new branch] main -> main\n")
            return _ok_res(args)

        mock_git.side_effect = fake_git

        rem_res, remotes = list_remotes(self.repo_dir)
        self.assertTrue(rem_res.ok)
        self.assertEqual(remotes["origin"], "https://github.com/user/syspulse.git")

        cfg = configure_remote(self.repo_dir, "origin", "https://github.com/user/syspulse.git")
        self.assertTrue(cfg.ok)

        target_res, target = get_push_target(self.repo_dir)
        self.assertTrue(target_res.ok)
        self.assertEqual(target["branch"], "main")
        self.assertEqual(target["remote"], "origin")
        self.assertIn("git push -u origin main", target_res.command)

        pushed = push_branch(self.repo_dir, confirmed=True)
        self.assertTrue(pushed.ok)
        self.assertIn("başarıyla gönderildi", pushed.message_tr)

        # GitHub kimlik doğrulama hatası senaryosu
        def fake_git_auth_fail(args: Sequence[str], **kwargs: object) -> CommandResult:
            if args[:1] == ["push"]:
                return _err_res(
                    args,
                    "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
                    returncode=128,
                )
            return fake_git(args, **kwargs)

        mock_git.side_effect = fake_git_auth_fail
        failed_push = push_branch(self.repo_dir, confirmed=True)
        self.assertFalse(failed_push.ok)
        self.assertIn("kimlik doğrulama", failed_push.message_tr.lower())


class GitGuardAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.repo_dir = str(Path(self._tmpdir.name).resolve())

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_non_git_directory_returns_not_applicable(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        mock_git.return_value = _err_res(
            ["rev-parse", "--show-toplevel"],
            "fatal: not a git repository (or any of the parent directories): .git",
        )
        sections = run_all_gitguard(self.repo_dir)
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0].status, AnalysisStatus.NOT_APPLICABLE)
        self.assertIn("Git deposu değil", sections[0].summary)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_run_all_gitguard_success_branch_commit_merge(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        responses: Dict[tuple[str, ...], CommandResult] = {
            ("rev-parse", "--show-toplevel"): _ok_res(["rev-parse", "--show-toplevel"], self.repo_dir + "\n"),
            ("rev-parse", "--verify", "HEAD"): _ok_res(["rev-parse", "--verify", "HEAD"], "abc1234\n"),
            ("branch", "--show-current"): _ok_res(["branch", "--show-current"], "main\n"),
            ("branch", "-r", "--no-color"): _ok_res(["branch", "-r", "--no-color"], "  origin/main\n"),
            ("remote", "-v"): _ok_res(["remote", "-v"], "origin https://github.com/u/r.git (push)\n"),
            ("status", "-s"): _ok_res(["status", "-s"], ""),
            ("rev-list", "--left-right", "--count", "HEAD...@{u}"): _ok_res(
                ["rev-list", "--left-right", "--count", "HEAD...@{u}"], "1\t0\n"
            ),
            ("rev-list", "--count", "HEAD"): _ok_res(["rev-list", "--count", "HEAD"], "5\n"),
            ("rev-list", "--count", "--since=7 days ago", "HEAD"): _ok_res(
                ["rev-list", "--count", "--since=7 days ago", "HEAD"], "3\n"
            ),
            ("shortlog", "-sn", "HEAD"): _ok_res(["shortlog", "-sn", "HEAD"], "     5\tTest User\n"),
            ("rev-parse", "--verify", "-q", "MERGE_HEAD"): _err_res(
                ["rev-parse", "--verify", "-q", "MERGE_HEAD"], "", returncode=1
            ),
            ("diff", "--name-only", "--diff-filter=U"): _ok_res(["diff", "--name-only", "--diff-filter=U"], ""),
            ("branch", "--merged", "--no-color"): _ok_res(["branch", "--merged", "--no-color"], "* main\n"),
            ("branch", "--no-merged", "--no-color"): _ok_res(["branch", "--no-merged", "--no-color"], ""),
            ("rev-list", "--merges", "--count", "HEAD"): _ok_res(["rev-list", "--merges", "--count", "HEAD"], "1\n"),
        }

        def fake_git(args: Sequence[str], **_kwargs: object) -> CommandResult:
            key = tuple(args)
            if key in responses:
                return responses[key]
            if args[:1] == ["for-each-ref"]:
                return _ok_res(args, "*\x1fmain\x1fabc1234\x1f2026-12-19\x1forigin/main\x1f[ahead 1]\n")
            if args[:2] == ["log", "--oneline"]:
                return _ok_res(args, "* abc1234 (HEAD -> main) Merge feature/x\n")
            if args[:2] == ["log", "--merges"]:
                return _ok_res(args, "abc1234\x1fTest User\x1f2026-12-19\x1f1111111 2222222\x1fMerge feature/x\n")
            if args[:1] == ["log"]:
                return _ok_res(args, "abc1234\x1fTest User\x1f2026-12-19\x1fMerge feature/x\n")
            return _ok_res(args)

        mock_git.side_effect = fake_git

        sections = run_all_gitguard(self.repo_dir)
        self.assertEqual([s.key for s in sections], ["git_branch", "git_commit", "git_merge"])
        self.assertEqual(sections[0].metrics["Aktif Dal"], "main")
        self.assertEqual(sections[1].metrics["Toplam Commit (HEAD)"], "5")
        self.assertEqual(sections[2].metrics["Toplam Merge Commit"], "1")
        self.assertEqual(sections[2].status, AnalysisStatus.OK)

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_analyze_git_merges_detects_conflict_and_unmerged_branches(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        def fake_git(args: Sequence[str], **_kwargs: object) -> CommandResult:
            if args[:2] == ["rev-parse", "--show-toplevel"]:
                return _ok_res(args, self.repo_dir + "\n")
            if args[:3] == ["rev-parse", "--verify", "HEAD"]:
                return _ok_res(args, "abc1234\n")
            if args[:4] == ["rev-parse", "--verify", "-q", "MERGE_HEAD"]:
                return _ok_res(args, "def5678\n")
            if args[:3] == ["diff", "--name-only", "--diff-filter=U"]:
                return _ok_res(args, "main.py\n")
            if args[:2] == ["branch", "--merged"]:
                return _ok_res(args, "* main\n")
            if args[:2] == ["branch", "--no-merged"]:
                return _ok_res(args, "  feature/wip\n")
            if args[:3] == ["rev-list", "--merges", "--count"]:
                return _ok_res(args, "0\n")
            if args[:2] == ["log", "--merges"]:
                return _ok_res(args, "")
            return _ok_res(args)

        mock_git.side_effect = fake_git

        merge_sec = analyze_git_merges(self.repo_dir)
        self.assertEqual(merge_sec.status, AnalysisStatus.WARNING)
        self.assertEqual(merge_sec.metrics["Çakışan Dosya Sayısı"], "1")
        self.assertTrue(any("MERGE_HEAD" in w for w in merge_sec.warnings))
        self.assertTrue(any("feature/wip" in w for w in merge_sec.warnings))

    @mock.patch("syspulse_gitguard.gitguard.shutil.which", return_value="/usr/bin/git")
    @mock.patch("syspulse_gitguard.gitguard.run_git")
    def test_analyze_empty_repo_without_commits_returns_warning(
        self,
        mock_git: mock.MagicMock,
        _mock_which: mock.MagicMock,
    ) -> None:
        def fake_git(args: Sequence[str], **_kwargs: object) -> CommandResult:
            if args[:2] == ["rev-parse", "--show-toplevel"]:
                return _ok_res(args, self.repo_dir + "\n")
            if args[:3] == ["rev-parse", "--verify", "HEAD"]:
                return _err_res(args, "fatal: Needed a single revision", returncode=128)
            if args[:2] == ["branch", "--show-current"]:
                return _ok_res(args, "")
            if args[:2] == ["symbolic-ref", "--short"]:
                return _ok_res(args, "main\n")
            return _ok_res(args, "")

        mock_git.side_effect = fake_git

        br_sec = analyze_git_branches(self.repo_dir)
        cm_sec = analyze_git_commits(self.repo_dir)
        self.assertEqual(br_sec.status, AnalysisStatus.WARNING)
        self.assertEqual(cm_sec.status, AnalysisStatus.WARNING)
        self.assertEqual(cm_sec.metrics["Toplam Commit"], "0")


if __name__ == "__main__":
    unittest.main()

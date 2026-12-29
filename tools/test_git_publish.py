"""使用臨時本機倉庫驗證多人發布，不連到使用者的 GitHub。"""
import gc
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import git_publish


class PublishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Windows 的 Git 子程序會建立讀取執行緒，先在主執行緒回收前一組測試的 Tk 表單。
        gc.collect()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.remote = self.root / "remote.git"
        git_publish.git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.repo = self.root / "editor-a"
        git_publish.git(self.root, "clone", str(self.remote), str(self.repo))
        self.identity(self.repo)
        (self.repo / "content").mkdir()
        (self.repo / "content/site.json").write_text("{}")
        git_publish.git(self.repo, "add", ".")
        git_publish.git(self.repo, "commit", "-m", "initial")
        git_publish.git(self.repo, "push", "origin", "main")

    def identity(self, repo):
        git_publish.git(repo, "config", "user.name", "Local Test")
        git_publish.git(repo, "config", "user.email", "local@example.invalid")

    def test_publish_commits_sources_not_unrelated_documents(self):
        (self.repo / "content/site.json").write_text('{"title":"updated"}')
        (self.repo / "private.docx").write_text("not for publishing")
        build = Mock()
        self.assertIn("推送成功", git_publish.publish(self.repo, "update", Mock(), build))
        build.assert_called_once()
        self.assertEqual(git_publish.git(self.repo, "rev-parse", "HEAD"), git_publish.git(self.repo, "rev-parse", "origin/main"))
        self.assertIn("private.docx", git_publish.git(self.repo, "status", "--porcelain"))

    def other_editor(self):
        other = self.root / "editor-b"
        git_publish.git(self.root, "clone", str(self.remote), str(other))
        self.identity(other)
        return other

    def test_sync_keeps_unrelated_edits(self):
        other = self.other_editor()
        (other / "content/site.json").write_text('{"other":true}')
        git_publish.publish(other, "other editor", Mock(), Mock())
        (self.repo / "content/new.json").write_text("{}")
        git_publish.sync(self.repo, Mock())
        self.assertEqual((self.repo / "content/site.json").read_text(), '{"other":true}')
        self.assertTrue((self.repo / "content/new.json").exists())

    def test_conflict_keeps_original_changes_unstaged(self):
        other = self.other_editor()
        (other / "content/site.json").write_text('{"other":true}')
        git_publish.publish(other, "other editor", Mock(), Mock())
        (self.repo / "content/site.json").write_text('{"local":true}')
        head = git_publish.git(self.repo, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "site.json"):
            git_publish.sync(self.repo, Mock())
        with self.assertRaisesRegex(ValueError, "site.json"):
            git_publish.publish(self.repo, "conflict", Mock(), Mock())
        self.assertEqual((self.repo / "content/site.json").read_text(), '{"local":true}')
        self.assertEqual(git_publish.git(self.repo, "rev-parse", "HEAD"), head)
        self.assertFalse(git_publish.git(self.repo, "diff", "--cached", "--name-only"))
        self.assertEqual(git_publish.git(self.remote, "rev-parse", "main"), git_publish.git(other, "rev-parse", "HEAD"))

    def test_forgot_pull_combines_same_file_and_keeps_linear_history(self):
        path = self.repo / "content/site.json"
        base = '{\n  "a": 1,\n  "b": 2,\n  "c": 3\n}\n'
        path.write_text(base)
        git_publish.publish(self.repo, "base", Mock(), Mock())
        other = self.other_editor()
        (other / "content/site.json").write_text(base.replace("1", "4"))
        git_publish.publish(other, "first", Mock(), Mock())
        path.write_text(base.replace("3", "5"))
        expected = base.replace("1", "4").replace("3", "5")
        def build(progress):
            self.assertEqual(path.read_text(), expected)
        git_publish.publish(self.repo, "second", Mock(), build)
        self.assertEqual(git_publish.git(self.remote, "show", "main:content/site.json"), expected.strip())
        self.assertFalse(git_publish.git(self.remote, "rev-list", "--merges", "main"))

    def test_concurrent_push_retries_and_rebuilds(self):
        other = self.other_editor()
        (self.repo / "content/new.json").write_text("{}")
        def concurrent_update(progress):
            if not (self.repo / "content/other.json").exists():
                (other / "content/other.json").write_text("{}")
                git_publish.publish(other, "other", Mock(), Mock())
        build = Mock(side_effect=concurrent_update)
        git_publish.publish(self.repo, "new", Mock(), build)
        self.assertEqual(build.call_count, 2)
        for name in ("new", "other"):
            self.assertEqual(git_publish.git(self.remote, "show", f"main:content/{name}.json"), "{}")

    def test_failed_build_preserves_commit_and_retry_works(self):
        (self.repo / "content/new.json").write_text("{}")
        old = git_publish.git(self.remote, "rev-parse", "main")
        with self.assertRaisesRegex(ValueError, "建置失敗"):
            git_publish.publish(self.repo, "local", Mock(), Mock(side_effect=ValueError("建置失敗")))
        self.assertEqual(git_publish.git(self.remote, "rev-parse", "main"), old)
        self.assertIn("推送成功", git_publish.publish(self.repo, "retry", Mock(), Mock()))

    def test_unpublished_private_commit_is_blocked(self):
        (self.repo / "private.txt").write_text("private")
        git_publish.git(self.repo, "add", "private.txt")
        git_publish.git(self.repo, "commit", "-m", "private")
        with self.assertRaisesRegex(ValueError, "private.txt"):
            git_publish.publish(self.repo, "do not publish", Mock(), Mock())

    def test_existing_staged_files_stop_publish(self):
        (self.repo / "staged.txt").write_text("separate work")
        git_publish.git(self.repo, "add", "staged.txt")
        with self.assertRaisesRegex(ValueError, "暫存"):
            git_publish.publish(self.repo, "no", Mock(), Mock())

    def test_command_timeout_is_actionable(self):
        with patch.object(git_publish.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 120)):
            with self.assertRaisesRegex(ValueError, "逾時"):
                git_publish.git(self.repo, "push")

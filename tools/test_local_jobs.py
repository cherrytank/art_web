"""Regression tests for non-blocking editing, safe preview and image reuse."""
from pathlib import Path
from queue import Empty
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from functools import partial
import gc
from urllib.request import urlopen

from PIL import Image
import build_site
import image_pipeline
from local_jobs import LocalJob


class BuildSafetyTests(unittest.TestCase):
    def test_failed_build_preserves_previous_site(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dist = root / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("old site")
            with patch.object(build_site, "ROOT", root), patch.object(build_site, "DIST", dist), patch.object(build_site, "_build_current", side_effect=ValueError("bad image")):
                with self.assertRaisesRegex(ValueError, "bad image"):
                    build_site.build()
                self.assertEqual(build_site.DIST, dist)
            self.assertEqual((dist / "index.html").read_text(), "old site")
            self.assertFalse(list((root / ".codex-work").glob("site-build-*")))

    def test_cache_reuses_images_and_invalidates_changed_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            picture = source / "sample.png"
            Image.new("RGB", (60, 40), "red").save(picture)
            with patch.object(image_pipeline, "_generate_one", wraps=image_pipeline._generate_one) as generate:
                first, _ = image_pipeline.build_responsive_images(source, root / "one", cache_dir=root / "cache")
                second, _ = image_pipeline.build_responsive_images(source, root / "two", cache_dir=root / "cache")
                self.assertEqual(generate.call_count, 1)
                self.assertEqual(first, second)
                Image.new("RGB", (60, 40), "blue").save(picture)
                image_pipeline.build_responsive_images(source, root / "three", cache_dir=root / "cache")
                self.assertEqual(generate.call_count, 2)

    def test_actions_only_converts_new_changed_or_missing_images(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            cache = root / "actions-images"

            def build(folder):
                return image_pipeline.build_responsive_images(
                    source, root / folder, cloud_build=True, actions_cache=cache
                )[0]

            for name in ("keep", "change", "delete"):
                Image.new("RGB", (60, 40), "red").save(source / f"{name}.png")
            initial = build("first")
            with patch.object(image_pipeline, "_generate_one", wraps=image_pipeline._generate_one) as generate:
                self.assertEqual(initial, build("unchanged"))
                generate.assert_not_called()
                Image.new("RGB", (60, 40), "blue").save(source / "change.png")
                Image.new("RGB", (60, 40), "green").save(source / "new.png")
                (source / "delete.png").unlink()
                updated = build("changed")
                self.assertEqual(set(updated), {"keep.png", "change.png", "new.png"})
                self.assertCountEqual([call.args[0].name for call in generate.call_args_list],
                                      ["change.png", "new.png"])
                self.assertEqual(len(list(cache.iterdir())), 3)
                self.assertFalse(list((root / "changed").glob("delete-*.webp")))
                next(cache.rglob("keep-*.webp")).unlink()
                generate.reset_mock()
                build("repaired")
                generate.assert_called_once()
                self.assertEqual(generate.call_args.args[0].name, "keep.png")

    def test_worker_errors_are_reported_without_raising_on_ui_thread(self):
        job = LocalJob(lambda progress: 1 / 0)
        job.start()
        kind, value = job.events.get(timeout=2)
        self.assertEqual(kind, "error")
        self.assertIn("division", value)


class ResponsiveGuiTests(unittest.TestCase):
    def setUp(self):
        # Finalize destroyed Tk windows on the main thread before starting any
        # worker/server thread (cyclic collection may otherwise run there).
        gc.collect()
        import tkinter
        import content_manager
        self.manager = content_manager
        try:
            self.app = content_manager.ContentManager()
            self.app.withdraw()
        except tkinter.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.app.destroy)

    def wait_job(self):
        deadline = time.monotonic() + 4
        while self.app.busy and time.monotonic() < deadline:
            self.app.update()
            time.sleep(.01)
        self.assertFalse(self.app.busy)

    def test_startup_sync_reloads_forms_and_offline_still_allows_editing(self):
        with patch.object(self.manager.git_publish, "sync", side_effect=["已同步", ValueError("離線")]):
            self.app.refresh_team(startup=True)
            self.wait_job()
            self.assertEqual(self.app.status.get(), "已同步")
            self.app.refresh_team(startup=True)
            self.wait_job()
            self.assertIn("可繼續編輯", self.app.status.get())
            self.app.workspace.show_page("works")
            self.assertEqual(self.app.workspace.page, "works")

    def test_ui_heartbeat_runs_during_background_work_and_rejects_overlap(self):
        gate = threading.Event()
        heartbeat = []
        ui_thread = threading.get_ident()
        results = []
        self.app.after(20, lambda: (heartbeat.append(True), gate.set()))
        def work(progress):
            self.assertNotEqual(threading.get_ident(), ui_thread)
            progress("working")
            if not gate.wait(2):
                raise RuntimeError("UI event loop blocked")
            return 42
        def complete(value):
            self.assertEqual(threading.get_ident(), ui_thread)
            results.append(value)
        self.app._run_job("test", work, complete)
        duplicate = Mock()
        self.app._run_job("duplicate", duplicate, complete)
        self.wait_job()
        self.assertTrue(heartbeat)
        self.assertEqual(results, [42])
        duplicate.assert_not_called()

    def test_workspace_preserves_drafts_across_pages_and_warns_before_preview(self):
        workspace = self.app.workspace
        workspace.show_page("works")
        workspace.show_task("new")
        form = workspace.forms[("works", "new")]
        form.values["title_zh"].set("未儲存的新作品")
        workspace.show_page("contact")
        workspace.show_page("works")
        self.assertEqual(workspace.active_key, ("works", "new"))
        self.assertIs(workspace.forms[workspace.active_key], form)
        self.assertEqual(form.values["title_zh"].get(), "未儲存的新作品")
        self.assertIn(("works", "new"), workspace.dirty_forms())
        with patch.object(self.manager.messagebox, "askyesno", return_value=False), patch.object(self.app, "_run_job") as run:
            self.app.open_preview()
        run.assert_not_called()
        with patch.object(self.manager.messagebox, "askyesno", return_value=False), patch.object(self.app, "destroy") as destroy:
            self.app.close()
        destroy.assert_not_called()

    def test_record_image_is_edited_with_text_and_current_is_separate(self):
        workspace = self.app.workspace
        workspace.show_page("works")
        form = workspace.forms[("works", "edit")]
        form.choice.set(next(name for name, path in form.documents.items() if path.startswith("works/")))
        form.load_page()
        self.assertIn((("image",), "image"), [(keys, mode) for keys, _, mode in form.widgets])
        workspace.show_task("images")
        self.assertTrue(all(slot is not None for _, slot, _, _ in workspace.forms[("works", "images")].targets.values()))
        workspace.show_page("exhibitions")
        workspace.show_task("current")
        current = workspace.forms[("exhibitions", "current")]
        self.assertFalse(hasattr(current, "introduction"))
        workspace.show_task("new")
        new = workspace.forms[("exhibitions", "new")]
        self.assertTrue(hasattr(new, "introduction"))
        self.assertFalse(new.current_selector.master.grid_info())

    def test_failure_releases_controls_and_allows_retry(self):
        def fail(progress):
            raise ValueError("test failure")
        with patch.object(self.manager.messagebox, "showerror") as error:
            self.app._run_job("test", fail, Mock())
            self.wait_job()
            error.assert_called_once()
        done = Mock()
        self.app._run_job("retry", lambda progress: "ok", done)
        self.wait_job()
        done.assert_called_once_with("ok")

    def test_log_window_opens_during_work_and_records_failure(self):
        gate = threading.Event()
        self.app._run_job("Log 測試", lambda progress: gate.wait(2), Mock())
        self.app.show_logs()
        self.assertTrue(self.app.log_window.winfo_exists())
        self.assertTrue(self.app.log_window.debug_control)
        gate.set()
        self.wait_job()
        def fail(progress):
            progress("測試進度")
            raise ValueError("測試完整錯誤")
        with patch.object(self.manager.messagebox, "showerror"):
            self.app._run_job("失敗測試", fail, Mock())
            self.wait_job()
        text = self.manager.manager_log.tail()
        self.assertIn("開始工作：失敗測試", text)
        self.assertIn("測試進度", text)
        self.assertIn("Traceback", text)
        self.assertIn("ValueError: 測試完整錯誤", text)

    def test_preview_chooses_own_port_if_8000_is_occupied(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "dist").mkdir()
            (root / "dist/index.html").write_text("correct preview", encoding="utf-8")
            occupied = None
            try:
                occupied = ThreadingHTTPServer(("127.0.0.1", 8000), partial(SimpleHTTPRequestHandler, directory=directory))
            except OSError:
                pass  # An existing local process already occupies the test port.
            try:
                with patch.object(self.manager, "ROOT", root), patch.object(self.manager.webbrowser, "open"):
                    url = self.app._launch_preview()
                    self.assertNotEqual(self.app.preview_server.server_port, 8000)
                    with urlopen(url, timeout=5) as response:
                        self.assertEqual(response.read(), b"correct preview")
            finally:
                if occupied:
                    occupied.server_close()
                self.app.preview_server.shutdown()
                self.app.preview_server.server_close()
                self.app.preview_server = None


if __name__ == "__main__":
    unittest.main()

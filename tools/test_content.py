"""Fast regression checks for editorial formatting, privacy and the local UI.

Run: python -m unittest discover -s tools -p "test_*.py"
GUI checks are skipped if Tk cannot open a display (for example, Linux CI).
"""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch
import build_site
from content_format import blocks_to_markup, parse_markup, render_blocks, plain_summary
from page_images import PAGE_IMAGE_LABELS, import_page_image
from PIL import Image
from image_pipeline import build_responsive_images


class ContentTests(unittest.TestCase):
    def test_exhibition_month_sort_and_date_fallback(self):
        items = [{"year": "2026"}, {"year": "2025", "month": "12"},
                 {"year": "2026", "date": "2026.07.01–2026.09.30"},
                 {"year": "2026", "month": "11", "date": "2026.02.01"}]
        self.assertEqual(sorted(map(build_site.exhibition_period, items), reverse=True),
                         ["2026.11", "2026.07", "2026", "2025.12"])

    def test_current_exhibition_navigation_and_fallback(self):
        with patch.object(build_site, "load_records", return_value=[{"slug": "current-show"}]), patch.object(build_site, "load_json") as load:
            load.return_value = [{"slug": "current-show", "current": True}]
            self.assertEqual(build_site.current_exhibition_url("../../"), "../../exhibitions/current-show/index.html")
            for records in ([], [{"slug": "current-show", "current": False}], [{"slug": "missing", "current": True}]):
                load.return_value = records
                self.assertEqual(build_site.current_exhibition_url("../"), "../exhibitions/index.html")

    def test_chronology_format_roundtrip_validation_and_escaping(self):
        import chronology
        entries = [{"year": "2026", "events": ["<測試事件>", "第二件"]}, {"year": "2025", "events": []}]
        self.assertEqual(chronology.from_text(chronology.to_text(entries)), entries)
        for invalid in ["未填年份", "2026\n事件\n2026\n重複年份"]:
            with self.assertRaises(ValueError):
                chronology.from_text(invalid)
        data = {"intro_zh": "中文", "intro_en": "English", "entries": entries}
        with patch.object(build_site, "load_json", return_value=data), patch.object(build_site, "write_page") as write:
            build_site.build_chronology({"name_zh": "沈東榮"})
        main = write.call_args.kwargs["main"]
        self.assertIn("&lt;測試事件&gt;", main)
        self.assertNotIn("<h2>2025</h2>", main)
        self.assertNotIn("{{", main)

    def test_publication_category_year_and_detail(self):
        import add_content
        self.assertEqual(add_content.CATEGORIES["publications"], ("出版品", "Publications"))
        self.assertEqual(build_site.date_display("2021"), "2021")
        self.assertEqual(build_site.date_display("2026-10-08"), "2026.10.08")
        for invalid in ["0000", "202", "2026-02-30"]:
            with self.assertRaises(ValueError):
                build_site.date_display(invalid)
        article = build_site.load_json(build_site.CONTENT / "articles/heaven-earth-2021.json")
        article.update(category="publications", category_zh="出版品", category_en="Publications")
        with patch.object(build_site, "responsive_image", return_value="<img>"), patch.object(build_site, "write_page") as write:
            build_site.build_writings({"name_zh": "沈東榮"}, [article])
        index = write.call_args_list[0].kwargs["main"]
        self.assertIn('data-article-filter="publications"', index)
        self.assertIn('data-category="publications"', index)
        self.assertIn("page-publication", write.call_args.kwargs["body_class"])
        self.assertIn('<time datetime="2021">2021</time>', write.call_args.kwargs["main"])

    def test_stylesheet_version_tracks_css_content(self):
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            css = root / "static/css/styles.css"
            css.parent.mkdir(parents=True)
            css.write_text("p { font-size: 15px; }", encoding="utf-8")
            script = root / "static/js/site.js"
            script.parent.mkdir(parents=True)
            script.write_text("// 測試", encoding="utf-8")
            (script.parent / "update-check.js").write_text("// 版本檢查", encoding="utf-8")
            with patch.object(build_site, "ROOT", root), patch.object(build_site, "DIST", root / "dist"):
                def generate():
                    build_site.write_page("index.html", title="Test", description="Test", main="<h1>Test</h1>", root="", active="home", body_class="page-home")
                    return (root / "dist/index.html").read_text(encoding="utf-8")
                first = generate()
                version = hashlib.sha256(css.read_bytes()).hexdigest()[:16]
                self.assertIn(f"assets/css/styles.css?v={version}", first)
                self.assertEqual(generate(), first)
                css.write_text("p { font-size: 14px; }", encoding="utf-8")
                self.assertNotEqual(generate(), first)

    def test_site_version_is_shared_and_changes_with_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def generate(text):
                for name in ("index.html", "about.html"):
                    (root / name).write_text('__SITE_BUILD_VERSION__' + text, encoding="utf-8")
                return build_site.stamp_site_version(root)
            first = generate("原始內容")
            self.assertEqual(json.loads((root / "site-version.json").read_text())["version"], first)
            for name in ("index.html", "about.html"):
                self.assertIn(first, (root / name).read_text(encoding="utf-8"))
            self.assertEqual(first, generate("原始內容"))
            self.assertNotEqual(first, generate("修改內容"))

    def test_work_years_descending_and_numbers_ascending(self):
        works = [
            {"slug": "small", "catalog_number": "9", "year": "2026"},
            {"slug": "large", "catalog_number": "10", "year": "2025"},
            {"slug": "newest", "catalog_number": "026021", "year": "2026"},
            {"slug": "empty", "catalog_number": "", "year": "2027"},
            {"slug": "missing", "year": "2028"},
        ]
        self.assertEqual([work["slug"] for work in build_site.sort_works(works)],
                         ["missing", "empty", "small", "newest", "large"])
        self.assertEqual(works[0]["slug"], "small")

    def test_catalog_order_with_year_filter_and_leading_zero(self):
        works = [
            {"slug": "last-26", "year": "2026", "catalog_number": "026026"},
            {"slug": "second-25", "year": "2025", "catalog_number": "025002"},
            {"slug": "second-27", "year": "2027", "catalog_number": "27002"},
            {"slug": "first-26", "year": "2026", "catalog_number": "026001"},
            {"slug": "first-25", "year": "2025", "catalog_number": "025001"},
            {"slug": "first-27", "year": "2027", "catalog_number": "27001"},
            {"slug": "second-26", "year": "2026", "catalog_number": "026002"},
            {"slug": "missing-26", "year": "2026"},
        ]
        ordered = build_site.sort_works(works)
        self.assertEqual([item["slug"] for item in ordered], [
            "first-27", "second-27", "first-26", "second-26", "last-26",
            "missing-26", "first-25", "second-25",
        ])
        self.assertEqual([item["catalog_number"] for item in ordered
                          if item["year"] == "2025"], ["025001", "025002"])
        self.assertEqual([item.get("catalog_number") for item in ordered
                          if item["year"] == "2026"], ["026001", "026002", "026026", None])

    def test_every_page_slot_uses_configured_image_and_options(self):
        for slot in PAGE_IMAGE_LABELS:
            with patch.object(build_site, "load_json", return_value={slot: {"image": "chosen.png", "alt": "替換說明"}}):
                with patch.object(build_site, "responsive_image", return_value="rendered") as render:
                    self.assertEqual(build_site.page_image(slot, "../", "55vw", priority=True), "rendered")
                    render.assert_called_once_with("chosen.png", "替換說明", "../", "55vw", priority=True)

    def test_title_breaks_escape_html(self):
        self.assertEqual(build_site.display_title({"title": "<標題>"}), "&lt;標題&gt;")
        self.assertEqual(build_site.display_title({"title": "列表", "title_lines": ["第一行", "<第二行>"]}), "第一行<br>&lt;第二行&gt;")

    def test_formatted_work_reaches_detail_html_and_plain_metadata(self):
        work = build_site.load_records("works")[0]
        work["description"] = parse_markup("! **作品引言**\n\n## 大標\n\n::: box\n補充文字\n:::")
        with patch.object(build_site, "responsive_image", return_value="<img>"), patch.object(build_site, "write_page") as write:
            build_site.build_works(build_site.load_json(build_site.CONTENT / "site.json"), [work])
        detail = write.call_args.kwargs
        self.assertEqual(detail["description"], "作品引言")
        self.assertIn('class="work-body formatted-content"', detail["main"])
        self.assertIn('<h2>大標</h2>', detail["main"])
        self.assertIn('<div class="text-box">補充文字</div>', detail["main"])

    def test_collector_names_are_not_rendered_or_searchable(self):
        record = {"title_zh": "測試", "slug": "test", "year": 2026, "dimensions": "10F", "image": "test.png", "alt": "測試", "collection": "私人姓名收藏"}
        with patch.object(build_site, "responsive_image", return_value="<img>"):
            card = build_site.work_card(record, "../")
        self.assertNotIn("私人姓名", card)
        self.assertIn("已收藏", card)
        self.assertEqual(build_site.collection_label({"collection": ""}), "")


class EditorTests(unittest.TestCase):
    def test_new_publication_imports_gallery_and_inline_images(self):
        picture = self.make_image(self.root / "incoming-book", "green")
        detail = self.make_image(self.root / "incoming-book-detail", "blue")
        form = self.manager.ArticleForm(self.manager.ttk.Notebook(self.window), self.app, default_category="出版品")
        for key, value in {"slug":"test-book", "title":"測試畫冊", "image":str(picture), "summary":"畫冊摘要"}.items():
            form.values[key].set(value)
        form.gallery_text.insert("1.0", f"{picture}\n{detail}")
        form.body_text.insert("1.0", f"第一段\n\n![內頁]({detail})\n\n第二段")
        with patch.object(self.manager.messagebox, "showerror") as error: form.save()
        error.assert_not_called()
        data = json.loads((self.root / "content/articles/test-book.json").read_text(encoding="utf-8"))
        self.assertEqual(data["category"], "publications")
        self.assertEqual(len(data["gallery"]), 2)
        self.assertEqual(data["body"][1]["src"], data["gallery"][1])
        with patch.object(build_site, "responsive_image", return_value="<img>"), patch.object(build_site, "write_page") as write:
            build_site.build_writings({"name_zh":"測試"}, [data])
        self.assertEqual(write.call_args.kwargs["main"].count('class="content-image"'), 3)

    def test_existing_gallery_and_inline_images_save_and_remove(self):
        body = self.select_record("works")
        picture = self.make_image(self.root / "incoming-details", "blue")
        gallery = next(widget for _, widget, mode in self.panel.widgets if mode == "gallery")
        gallery.delete("1.0", "end")
        gallery.insert("1.0", str(picture))
        body.delete("1.0", "end")
        body.insert("1.0", f"第一段\n\n![細部]({picture})\n\n第二段")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True), patch.object(self.manager.messagebox, "showerror") as error:
            self.panel.save()
        error.assert_not_called()
        saved = json.loads(self.panel.original)
        self.assertEqual(saved["gallery"][0], saved["description"][1]["src"])
        self.assertTrue((self.root / "static/assets/images" / saved["gallery"][0]).exists())
        gallery = next(widget for _, widget, mode in self.panel.widgets if mode == "gallery")
        gallery.delete("1.0", "end")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True): self.panel.save()
        self.assertEqual(json.loads(self.panel.original)["gallery"], [])

    def test_current_exhibition_can_be_empty(self):
        form = self.manager.ExhibitionForm(self.manager.ttk.Notebook(self.window), self.app, mode="current")
        form.current_selection.set("目前無檔期")
        form.set_current_exhibition()
        summaries = json.loads((self.root / "content/exhibitions.json").read_text(encoding="utf-8"))
        self.assertFalse(any(item.get("current") for item in summaries))
        self.assertEqual(form.current_selection.get(), "目前無檔期")

    def test_delete_last_publication_and_chronology_year(self):
        panel = self.manager.PageTextForm(self.manager.ttk.Notebook(self.window), self.app, "publications")
        path = panel.path
        with patch.object(self.manager.messagebox, "askyesno", return_value=True): panel.delete_selected()
        self.assertFalse(path.exists())
        self.assertIsNone(panel.path)
        years = self.manager.PageTextForm(self.manager.ttk.Notebook(self.window), self.app, "chronology")
        year = int(years.data["entries"][0]["year"])
        with patch.object(self.manager.simpledialog, "askinteger", return_value=year), patch.object(self.manager.messagebox, "askyesno", return_value=True):
            years.delete_chronology_year()
            years.save()
        self.assertFalse(any(str(item["year"]) == str(year) for item in json.loads(years.original)["entries"]))
        self.assertFalse((self.root / ".codex-work/content-backups").exists())

    def setUp(self):
        import tkinter
        import content_manager
        self.manager = content_manager
        try:
            self.window = tkinter.Tk()
            self.window.withdraw()
        except tkinter.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.window.destroy)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(build_site.CONTENT, self.root / "content")
        # 固定測試分類，避免真實文案調整改變測試前提。
        publication_path = self.root / "content/articles/heaven-earth-2021.json"
        publication = json.loads(publication_path.read_text(encoding="utf-8"))
        publication.update(category="publications", category_zh="出版品", category_en="Publications")
        publication_path.write_text(json.dumps(publication), encoding="utf-8")
        self.root_patch = patch.object(content_manager, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.app = Mock()
        def inline_job(_label, work, complete):
            try:
                result = work(lambda text: None)
            except Exception as error:
                content_manager.messagebox.showerror("處理失敗", str(error))
            else:
                complete(result)
        self.app._run_job.side_effect = inline_job
        self.panel = content_manager.PageTextForm(content_manager.ttk.Notebook(self.window), self.app)

    def test_all_page_fields_load_without_changes(self):
        for choice in self.panel.documents:
            self.panel.choice.set(choice)
            self.panel.load_page()
            self.assertFalse(self.panel.has_changes(), choice)
            self.assertTrue(self.panel.widgets, choice)

    def test_discard_current_draft_preserves_other_pages_and_files(self):
        self.app.busy = False
        workspace = self.manager.ManagerWorkspace(self.window, self.app)
        home = workspace.forms[("home", "edit")]
        original = home.path.read_bytes()
        widget = home.widgets[0][1]
        widget.insert("end", "草稿")
        self.assertTrue(home.has_changes())
        workspace.show_page("works")
        workspace.show_task("new")
        new = workspace.forms[("works", "new")]
        new.values["title_zh"].set("未儲存作品")
        with patch.object(self.manager.messagebox, "askyesno", return_value=False):
            workspace.discard_changes()
        self.assertEqual(new.values["title_zh"].get(), "未儲存作品")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            workspace.discard_changes()
        self.assertNotIn(("works", "new"), workspace.dirty_forms())
        self.assertTrue(home.has_changes())
        workspace.show_page("home")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            workspace.discard_changes()
        self.assertFalse(home.has_changes())
        self.assertEqual(home.path.read_bytes(), original)

    def test_publication_editor_saves_title_year_body_cover_and_backup(self):
        panel = self.manager.PageTextForm(self.manager.ttk.Notebook(self.window), self.app, "publications")
        self.assertEqual(len(panel.documents), 1)
        self.assertTrue(panel.choice.get().startswith("出版品："))
        original = panel.original
        incoming = self.make_image(self.root / "incoming-publication", "blue")
        changes = {("title",): "修改後的作品集", ("date",): "2024", ("body",): "## 出版介紹\n\n新的正文", ("image",): str(incoming)}
        for keys, widget, mode in panel.widgets:
            if keys not in changes:
                continue
            if isinstance(widget, self.manager.Text):
                widget.delete("1.0", "end")
                widget.insert("1.0", changes[keys])
            else:
                widget.input_variable.set(changes[keys])
        with patch.object(self.manager.messagebox, "askyesno", return_value=True), patch.object(self.manager.messagebox, "showerror") as error:
            panel.save()
        error.assert_not_called()
        saved = json.loads(panel.original)
        self.assertEqual(saved["title"], "修改後的作品集")
        self.assertEqual(saved["title_lines"], [])
        self.assertEqual(build_site.display_title(saved), "修改後的作品集")
        self.assertEqual(saved["date"], "2024")
        self.assertEqual(saved["category"], "publications")
        self.assertEqual(saved["body"], parse_markup(changes[("body",)]))
        self.assertTrue((self.root / "static/assets/images" / saved["image"]).is_file())
        self.assertFalse(panel.has_changes())
        self.assertTrue(any(path.read_text(encoding="utf-8") == original for path in (self.root / ".codex-work/content-backups").rglob("*.json")))

    def test_empty_publications_editor_discovers_new_record(self):
        path = self.root / "content/articles/heaven-earth-2021.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["category"] = "painting-notes"
        path.write_text(json.dumps(data), encoding="utf-8")
        panel = self.manager.PageTextForm(self.manager.ttk.Notebook(self.window), self.app, "publications")
        self.assertIsNone(panel.path)
        self.assertFalse(panel.has_changes())
        data["category"] = "publications"
        path.write_text(json.dumps(data), encoding="utf-8")
        panel.refresh_documents()
        panel.load_page()
        self.assertEqual(panel.data["category"], "publications")

    def test_reopen_historical_exhibition_and_add_exhibited_work(self):
        panel = self.manager.PageTextForm(self.window, self.app, "exhibitions")
        history = next(label for label, ref in panel.documents.items() if ref.startswith("history/"))
        panel.choice.set(history)
        panel.load_page()
        summaries = json.loads(panel.original)
        i = panel.history_index
        title = next(widget for keys, widget, _ in panel.widgets if keys == ("title_zh",))
        title.input_variable.set("修改後的展覽")
        month = next(widget for keys, widget, _ in panel.widgets if keys == ("month",))
        month.input_variable.set("9")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            panel.save()
        summaries[i]["title"] = "修改後的展覽"
        summaries[i]["month"] = "9"
        self.assertEqual(panel.data["month"], "9")
        summaries[i]["slug"] = panel.data["slug"]
        self.assertEqual(json.loads((self.root / "content/exhibitions.json").read_text(encoding="utf-8")), summaries)
        self.assertIsNone(panel.history_index)
        picker = next(widget for _, widget, mode in panel.widgets if mode == "works")
        old = set(panel.data["selected_work_slugs"])
        new = next(i for i, slug in enumerate(picker.slugs) if slug not in old)
        expected = old | {picker.slugs[new]}
        picker.selection_set(new)
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            panel.save()
        self.assertEqual(set(panel.data["selected_work_slugs"]), expected)

    def test_delete_only_selected_history_row(self):
        panel = self.manager.PageTextForm(self.window, self.app, "exhibitions")
        panel.choice.set(next(label for label, ref in panel.documents.items() if ref.startswith("history/")))
        panel.load_page()
        path = panel.path
        expected = json.loads(panel.original)
        del expected[panel.history_index]
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            panel.delete_selected()
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), expected)

    def test_page_scopes_only_list_related_content_and_images(self):
        for page in ["home", "about", "chronology", "works", "exhibitions", "classes", "writings", "contact"]:
            with self.subTest(page=page):
                tabs = self.manager.ttk.Notebook(self.window)
                panel = self.manager.PageTextForm(tabs, self.app, page)
                folder = {"works": "works", "exhibitions": "exhibition_details", "writings": "articles"}.get(page)
                for path in panel.documents.values():
                    if "/" in path:
                        allowed = {folder, "history"} if page == "exhibitions" else {folder}
                        self.assertIn(path.split("/")[0], allowed)
                if folder:
                    self.assertEqual(list(panel.documents.values()).count("page_copy.json"), 1)
                    self.assertTrue(all(keys[0].startswith(page + "_") for keys, _, _ in panel.widgets))
                if page != "chronology":
                    images = self.manager.PageImageForm(tabs, self.app, page)
                    for path, slot, _, _ in images.targets.values():
                        if slot:
                            self.assertTrue(slot == page or slot.startswith(page + "_") or (page == "about" and slot == "philosophy"))
                        else:
                            self.assertEqual(path.parent.name, folder)

    def test_year_form_add_preserves_draft_sorts_and_saves(self):
        panel = self.manager.PageTextForm(self.manager.ttk.Notebook(self.window), self.app, "chronology")
        event = next(widget for keys, widget, _ in panel.widgets if keys == ("entries", 0, "events"))
        event.insert("end", "\n尚未儲存的事件")
        with patch.object(self.manager.simpledialog, "askinteger", return_value=2099):
            panel.add_chronology_year()
        self.assertTrue(panel.has_changes())
        self.assertEqual(panel.data["entries"][0]["year"], "2099")
        self.assertIn("尚未儲存的事件", panel.data["entries"][1]["events"])
        event = next(widget for keys, widget, _ in panel.widgets if keys == ("entries", 0, "events"))
        event.insert("1.0", "新的展覽\n新的創作")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            panel.save()
        saved = json.loads(panel.original)
        self.assertEqual(saved["entries"][0], {"year": "2099", "events": ["新的展覽", "新的創作"]})
        self.assertFalse(panel.has_changes())
        with patch.object(self.manager.simpledialog, "askinteger", return_value=2099), patch.object(self.manager.messagebox, "showinfo") as info:
            panel.add_chronology_year()
        info.assert_called_once()

    def test_chronology_can_add_year_and_save_without_json(self):
        self.panel.choice.set("年表．大事記")
        self.panel.load_page()
        original_count = len(self.panel.data["entries"])
        widget = next(widget for _, widget, mode in self.panel.widgets if mode == "chronology")
        widget.insert("1.0", "2099\n新增藝術活動\n\n")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            self.panel.save()
        data = json.loads(self.panel.original)
        self.assertEqual(data["entries"][0], {"year": "2099", "events": ["新增藝術活動"]})
        self.assertEqual(len(data["entries"]), original_count + 1)
        self.assertFalse(self.panel.has_changes())

    def test_existing_article_can_change_to_publication_category(self):
        self.select_record("articles")
        widget = next(widget for _, widget, mode in self.panel.widgets if mode == "category")
        widget.delete("1.0", "end")
        widget.insert("1.0", "出版品")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            self.panel.save()
        data = json.loads(self.panel.original)
        self.assertEqual((data["category"], data["category_zh"], data["category_en"]),
                         ("publications", "出版品", "Publications"))

    def test_edit_save_backup_and_title_line_breaks(self):
        choice = next(key for key, value in self.panel.documents.items() if value == "articles/covered-colors.json")
        self.panel.choice.set(choice)
        self.panel.load_page()
        original = self.panel.original
        widget = next(widget for keys, widget, _ in self.panel.widgets if keys == ("title_lines",))
        widget.delete("1.0", "end")
        widget.insert("1.0", "第一行\n第二行")
        self.assertTrue(self.panel.has_changes())
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            self.panel.save()
        data = json.loads(self.panel.path.read_text(encoding="utf-8"))
        self.assertEqual(data["title_lines"], ["第一行", "第二行"])
        self.assertEqual(data["body"], json.loads(original)["body"])
        backups = list((self.root / ".codex-work/content-backups").rglob("*.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), original)
        self.app.finish_save.assert_called_once()

    def test_external_edits_are_not_overwritten(self):
        self.panel.path.write_text(self.panel.original + "\n", encoding="utf-8")
        with patch.object(self.manager.messagebox, "showerror") as error:
            self.panel.save()
        error.assert_called_once()
        self.app.finish_save.assert_not_called()

    def select_record(self, folder):
        self.panel.choice.set(next(key for key, value in self.panel.documents.items() if value.startswith(folder + "/")))
        self.panel.load_page()
        return next(widget for _, widget, mode in self.panel.widgets if mode == "formatted")

    def test_existing_work_and_article_body_can_be_replaced_and_reordered(self):
        for folder, field in [("works", "description"), ("articles", "body")]:
            with self.subTest(folder=folder):
                widget = self.select_record(folder)
                before = json.loads(self.panel.original)
                source = "## 新大標\n\n新段落 **重點**\n\n::: box\n補充\n:::"
                widget.delete("1.0", "end")
                widget.insert("1.0", source)
                with patch.object(self.manager.messagebox, "askyesno", return_value=True):
                    self.panel.save()
                after = json.loads(self.panel.original)
                self.assertEqual(after[field], parse_markup(source))
                for key, value in before.items():
                    if key != field:
                        self.assertEqual(after[key], value, key)
                self.assertFalse(self.panel.has_changes())

    def test_invalid_body_and_cancel_leave_record_unchanged(self):
        widget = self.select_record("works")
        original = self.panel.original
        widget.insert("end", "\n\n::: box\n沒有結尾")
        with patch.object(self.manager.messagebox, "showerror") as error:
            self.panel.save()
        error.assert_called_once()
        self.assertEqual(self.panel.path.read_text(encoding="utf-8"), original)
        widget.delete("1.0", "end")
        widget.insert("1.0", "新的內文")
        with patch.object(self.manager.messagebox, "askyesno", return_value=False):
            self.panel.save()
        self.assertEqual(self.panel.path.read_text(encoding="utf-8"), original)
        self.app.finish_save.assert_not_called()

    def test_new_record_appears_without_restarting_and_keeps_unsaved_edits(self):
        widget = self.select_record("works")
        widget.insert("end", "尚未儲存的文字")
        new_record = dict(self.panel.data, slug="new-test", title_zh="新的作品")
        (self.root / "content/works/new-test.json").write_text(json.dumps(new_record), encoding="utf-8")
        self.panel.refresh_documents()
        self.assertIn("works/new-test.json", self.panel.documents.values())
        self.assertTrue(self.panel.has_changes())
        self.assertIn("尚未儲存的文字", widget.get("1.0", "end"))

    def test_work_body_can_be_cleared(self):
        widget = self.select_record("works")
        widget.delete("1.0", "end")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            self.panel.save()
        self.assertEqual(json.loads(self.panel.original)["description"], [])

    def test_new_work_import_uses_background_job_and_preserves_source(self):
        picture = self.make_image(self.root / "incoming", "red")
        form = self.manager.WorkForm(self.manager.ttk.Notebook(self.window), self.app)
        form.values["slug"].set("new-work")
        form.values["title_zh"].set("新作品")
        form.values["image"].set(str(picture))
        form.values["gallery"].set(str(picture))
        form.description.insert("1.0", "## 創作筆記\n\n文字")
        form.save()
        data = json.loads((self.root / "content/works/new-work.json").read_text(encoding="utf-8"))
        self.assertTrue(data["image"].startswith("page-"))
        self.assertEqual(data["gallery"], [data["image"]])
        self.assertEqual(data["description"][0]["type"], "heading")
        self.assertTrue(picture.exists())
        self.app._run_job.assert_called_once()
        self.app.finish_save.assert_called_once()

    def test_failed_new_import_does_not_save_record_or_clear_form(self):
        form = self.manager.WorkForm(self.manager.ttk.Notebook(self.window), self.app)
        form.values["slug"].set("failed-work")
        form.values["title_zh"].set("保留輸入")
        form.values["image"].set(str(self.root / "missing.png"))
        with patch.object(self.manager.messagebox, "showerror") as error:
            form.save()
        error.assert_called_once()
        self.assertFalse((self.root / "content/works/failed-work.json").exists())
        self.assertEqual(form.values["title_zh"].get(), "保留輸入")
        self.app.finish_save.assert_not_called()

    def test_exhibition_editor_updates_summary_and_optional_publication(self):
        self.select_record("exhibition_details")
        for keys, widget, mode in self.panel.widgets:
            if keys == ("title_zh",):
                widget.delete("1.0", "end")
                widget.insert("1.0", "新展覽名稱")
            if keys == ("publication", "title"):
                widget.insert("1.0", "展覽畫冊")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            self.panel.save()
        data = json.loads(self.panel.original)
        self.assertEqual(data["publication"]["title"], "展覽畫冊")
        summaries = json.loads((self.root / "content/exhibitions.json").read_text(encoding="utf-8"))
        self.assertEqual(next(item for item in summaries if item.get("slug") == data["slug"])["title"], "新展覽名稱")
        self.assertIn("展覽畫冊", build_site.publication_html(data["publication"]))
        self.assertEqual(build_site.publication_html({"title": "", "image": "unused.png"}), "")

    def image_panel(self):
        return self.manager.PageImageForm(self.manager.ttk.Notebook(self.window), self.app)

    def make_image(self, folder, color):
        folder.mkdir(parents=True, exist_ok=True)
        image = folder / "cover.png"
        Image.new("RGB", (40, 60), color).save(image)
        return image

    def test_image_editor_loads_all_main_and_detail_pages(self):
        panel = self.image_panel()
        self.assertGreater(len(panel.targets), len(PAGE_IMAGE_LABELS))
        for choice in panel.targets:
            panel.choice.set(choice)
            panel.load_page()
            self.assertFalse(panel.has_changes())
            self.assertTrue(panel.image_path.get())
            self.assertTrue(panel.image_alt.get())

    def test_cover_save_is_independent_and_keeps_backup(self):
        panel = self.image_panel()
        image = self.make_image(self.root / "import", "red")
        before = json.loads(panel.original)
        panel.image_path.set(str(image))
        panel.image_alt.set("新的首頁封面")
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            panel.save()
        data = json.loads(panel.path.read_text(encoding="utf-8"))
        self.assertNotEqual(data["home"]["image"], before["home"]["image"])
        self.assertEqual(data["home"]["alt"], "新的首頁封面")
        self.assertEqual(data["works"], before["works"])
        self.assertTrue((self.root / "static/assets/images" / data["home"]["image"]).exists())
        self.assertEqual(len(list((self.root / ".codex-work/content-backups").rglob("page_images.json"))), 1)
        self.app.finish_save.assert_called_once()

    def test_same_filename_imports_do_not_overwrite_each_other(self):
        assets = self.root / "static/assets/images"
        first = self.make_image(self.root / "first", "red")
        second = self.make_image(self.root / "second", "blue")
        first_name = import_page_image(str(first), assets)
        first_bytes = (assets / first_name).read_bytes()
        second_name = import_page_image(str(second), assets)
        self.assertNotEqual(first_name, second_name)
        self.assertEqual((assets / first_name).read_bytes(), first_bytes)
        self.assertEqual(import_page_image(str(first), assets), first_name)
        self.assertEqual(import_page_image(first_name, assets), first_name)

    def test_imported_cover_uses_responsive_and_lightbox_pipeline(self):
        assets = self.root / "static/assets/images"
        name = import_page_image(str(self.make_image(self.root / "new", "white")), assets)
        catalog, report = build_responsive_images(assets, self.root / "output")
        with patch.object(build_site, "IMAGE_CATALOG", catalog), patch.object(build_site, "load_json", return_value={"works": {"image": name, "alt": "新封面"}}):
            html = build_site.page_image("works", "../", "55vw", priority=True, lightbox=True)
        self.assertEqual(report.source_count, 1)
        self.assertIn('srcset=', html)
        self.assertIn('width="40" height="60"', html)
        self.assertIn('data-lightbox-src=', html)
        self.assertIn('fetchpriority="high"', html)
        self.assertIn(name.removesuffix(".png"), html)

    def test_missing_image_does_not_change_settings(self):
        panel = self.image_panel()
        before = panel.original
        panel.image_path.set(str(self.root / "missing.png"))
        with patch.object(self.manager.messagebox, "askyesno", return_value=True), patch.object(self.manager.messagebox, "showerror") as error:
            panel.save()
        error.assert_called_once()
        self.assertEqual(panel.path.read_text(encoding="utf-8"), before)
        self.app.finish_save.assert_not_called()

    def test_article_cover_updates_its_record_only(self):
        panel = self.image_panel()
        panel.choice.set(next(key for key, target in panel.targets.items() if target[0].name == "covered-colors.json"))
        panel.load_page()
        original = json.loads(panel.original)
        panel.image_path.set(str(self.make_image(self.root / "new", "green")))
        with patch.object(self.manager.messagebox, "askyesno", return_value=True):
            panel.save()
        data = json.loads(panel.path.read_text(encoding="utf-8"))
        self.assertNotEqual(data["image"], original["image"])
        self.assertEqual(data["body"], original["body"])
        self.assertEqual(data["title_lines"], original["title_lines"])

    def test_cover_cancel_and_external_edits_do_not_save(self):
        panel = self.image_panel()
        panel.image_alt.set("未儲存")
        with patch.object(self.manager.messagebox, "askyesno", return_value=False):
            panel.save()
        self.assertEqual(panel.path.read_text(encoding="utf-8"), panel.original)
        panel.path.write_text(panel.original + "\n", encoding="utf-8")
        with patch.object(self.manager.messagebox, "showerror") as error:
            panel.save()
        error.assert_called_once()
        self.app.finish_save.assert_not_called()


class FormattingTests(unittest.TestCase):
    def test_all_formats_roundtrip(self):
        source = "## 大標\n\n### 小標\n\n! 引言\n\n段落\n換行 **重點**\n\n> 引用\n> 第二行\n\n- 甲\n- 乙\n\n::: box\n背景框\n\n第二段\n:::"
        blocks = parse_markup(source)
        self.assertEqual([block["type"] for block in blocks], ["heading", "subheading", "lead", "paragraph", "quote", "list", "box"])
        self.assertEqual(parse_markup(blocks_to_markup(blocks)), blocks)
        rendered = render_blocks(blocks)
        for token in ["<h2>", "<h3>", 'class="lead"', "<strong>重點</strong>", "<blockquote>", "<ul><li>甲</li><li>乙</li></ul>", 'class="text-box"']:
            self.assertIn(token, rendered)

    def test_html_is_escaped_and_summary_is_plain(self):
        blocks = parse_markup('**<script>alert(1)</script>**\n<img src=x onerror="alert(2)">')
        rendered = render_blocks(blocks)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn("<img", rendered)
        self.assertIn("<strong>&lt;script&gt;", rendered)
        self.assertEqual(plain_summary(parse_markup("**重點**")), "重點")

    def test_legacy_paragraphs_and_reserved_markers(self):
        paragraphs = ["一般文字", "## 普通文字\n\\路徑", "::: 不是框"]
        self.assertEqual([block["text"] for block in parse_markup(blocks_to_markup(paragraphs))], paragraphs)
        self.assertEqual(render_blocks(["舊作品說明"]), "<p>舊作品說明</p>")
        self.assertEqual(parse_markup(""), [])
        for path in (build_site.CONTENT / "articles").glob("*.json"):
            blocks = json.loads(path.read_text(encoding="utf-8"))["body"]
            self.assertEqual(parse_markup(blocks_to_markup(blocks)), blocks)

    def test_invalid_boxes_are_rejected(self):
        for source in ["::: box\n未關閉", "::: other\n文字\n:::", ":::"]:
            with self.assertRaises(ValueError):
                parse_markup(source)


if __name__ == "__main__":
    unittest.main()

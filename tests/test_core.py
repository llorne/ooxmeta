from datetime import datetime
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from ooxmeta import __version__
from ooxmeta.config import AppConfig, BUILTIN_PRESETS, get_config_path
from ooxmeta.core import generate_dates, inspect_file, preview_metadata_changes, process_file
from ooxmeta.i18n import STRINGS, format_file_size, format_short_date, format_volume


REALISTIC_SETTINGS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
            xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"
            xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"
            mc:Ignorable="w14 w15">
  <w:rsids>
    <w:rsidRoot w:val="00A1B2C3"/>
    <w:rsid w:val="00A1B2C3"/>
  </w:rsids>
</w:settings>"""

REALISTIC_APP = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
            xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Template>Normal.dotm</Template>
  <Company>Acme Corp</Company>
  <Manager>John Boss</Manager>
  <TotalTime>0</TotalTime>
  <Words>0</Words>
  <Application>Python-docx</Application>
</Properties>"""

REALISTIC_CORE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
                   xmlns:dc="http://purl.org/dc/elements/1.1/"
                   xmlns:dcterms="http://purl.org/dc/terms/"
                   xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>Draft</dc:title>
  <dc:creator>Old Author</dc:creator>
  <cp:lastModifiedBy>Old Author</cp:lastModifiedBy>
  <cp:lastPrinted>2026-01-01T12:00:00Z</cp:lastPrinted>
  <cp:revision>1</cp:revision>
  <dcterms:created xsi:type="dcterms:W3CDTF">2021-09-14T10:21:00Z</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">2023-05-10T14:00:00Z</dcterms:modified>
</cp:coreProperties>"""

CONTENT_TYPES_BASE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
</Types>"""

ROOT_RELS_BASE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""


class TestOoxMetaCore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.out_dir = self.base / "out"
        self.out_dir.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def _make_docx(self, name="sample.docx", words=600) -> Path:
        p = self.base / name
        body = " ".join(["word"] * words)
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", CONTENT_TYPES_BASE)
            z.writestr("_rels/.rels", ROOT_RELS_BASE)
            z.writestr(
                "word/document.xml",
                f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p></w:body></w:document>',
            )
            z.writestr("word/settings.xml", REALISTIC_SETTINGS)
            z.writestr("docProps/core.xml", REALISTIC_CORE)
            z.writestr("docProps/app.xml", REALISTIC_APP)
        return p

    def _make_pptx(self, name="slides.pptx", slide_count=8) -> Path:
        p = self.base / name
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", CONTENT_TYPES_BASE)
            z.writestr("_rels/.rels", ROOT_RELS_BASE)
            for i in range(1, slide_count + 1):
                z.writestr(
                    f"ppt/slides/slide{i}.xml",
                    f'<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Slide {i} text content here</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
                )
        return p

    def _make_xlsx(self, name="book.xlsx") -> Path:
        p = self.base / name
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", CONTENT_TYPES_BASE)
            z.writestr("_rels/.rels", ROOT_RELS_BASE)
            z.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1"><v>42</v></c><c r="B1"><v>99</v></c></row></sheetData></worksheet>',
            )
            z.writestr(
                "docProps/app.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>openpyxl</Application><AppVersion>16.0300</AppVersion></Properties>',
            )
        return p

    def test_version_is_1_2_0(self):
        self.assertEqual(__version__, "1.2.0")

    def test_docx_edit_preserves_namespaces_and_extra_fields(self):
        src = self._make_docx()
        cfg = AppConfig(
            mode="edit",
            author="A & B <Test>",
            title="Final Report",
            company="North Lab",
            clear_last_printed=True,
            date_mode="manual",
            manual_created="2026-12-10 14:15",
            manual_modified="2026-12-12 18:40",
            time_mode="auto",
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(src, cfg)
        self.assertTrue(res.output.is_file())

        meta = inspect_file(res.output)
        self.assertEqual(meta.creator, "A & B <Test>")
        self.assertEqual(meta.last_modified_by, "A & B <Test>")
        self.assertEqual(meta.title, "Final Report")
        self.assertEqual(meta.company, "North Lab")
        self.assertEqual(meta.last_printed, "")
        self.assertEqual(meta.application, "Microsoft Office Word")
        self.assertGreater(int(meta.total_time), 20)
        self.assertGreaterEqual(int(meta.revision), 4)

        with zipfile.ZipFile(res.output, "r") as z:
            self.assertIsNone(z.testzip())
            settings_xml = z.read("word/settings.xml").decode("utf-8")
            self.assertIn('mc:Ignorable="w14 w15"', settings_xml)
            self.assertIn("xmlns:w14=", settings_xml)
            self.assertGreaterEqual(settings_xml.count("<w:rsid "), 4)

    def test_keep_original_created_preserves_created_and_updates_modified(self):
        src = self._make_docx("keep_created.docx")
        before = inspect_file(src)
        cfg = AppConfig(
            mode="edit",
            author="New Author",
            date_mode="manual",
            keep_original_created=True,
            manual_modified="2026-12-20 18:30",
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(src, cfg)
        after = inspect_file(res.output)
        self.assertEqual(after.created, before.created)
        self.assertEqual(after.modified, "2026-12-20 18:30")
        self.assertEqual(after.creator, "New Author")

    def test_date_mode_keep_preserves_both_dates(self):
        src = self._make_docx("keep_both.docx")
        before = inspect_file(src)
        cfg = AppConfig(
            mode="edit",
            author="Only Author Changed",
            date_mode="keep",
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(src, cfg)
        after = inspect_file(res.output)
        self.assertEqual(after.created, before.created)
        self.assertEqual(after.modified, before.modified)
        self.assertEqual(after.creator, "Only Author Changed")

    def test_live_preview_reflects_settings(self):
        src = self._make_docx("preview.docx", words=650)
        meta = inspect_file(src)

        # Edit with keep_original_created
        cfg = AppConfig(
            mode="edit",
            author="Timur",
            date_mode="manual",
            keep_original_created=True,
            manual_modified="2026-12-21 15:00",
            time_mode="auto",
        )
        pv = preview_metadata_changes(meta, cfg, lang="ru")
        self.assertTrue(pv.has_changes)
        self.assertTrue(pv.creator.changed)
        self.assertEqual(pv.creator.new_val, "Timur")
        self.assertFalse(pv.created.changed)
        self.assertTrue(pv.modified.changed)
        self.assertEqual(pv.modified.new_val, "2026-12-21 15:00")
        self.assertTrue(pv.total_time.changed)
        self.assertIn("~", pv.total_time.new_val)

        # Strip mode preview marks creator as removed
        cfg_strip = AppConfig(mode="strip", strip_reset_dates=False)
        pv_strip = preview_metadata_changes(meta, cfg_strip, lang="en")
        self.assertTrue(pv_strip.creator.changed)
        self.assertTrue(pv_strip.creator.removed)
        self.assertFalse(pv_strip.created.changed)

    def test_docx_strip_removes_identifiers(self):
        src = self._make_docx()
        cfg = AppConfig(
            mode="strip",
            strip_reset_dates=True,
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(src, cfg)
        meta = inspect_file(res.output)
        self.assertEqual(meta.creator, "")
        self.assertEqual(meta.last_modified_by, "")
        self.assertEqual(meta.company, "")
        self.assertEqual(meta.manager, "")
        self.assertEqual(meta.title, "")
        self.assertEqual(meta.last_printed, "")
        self.assertEqual(meta.total_time, "0")
        self.assertEqual(meta.revision, "1")

    def test_pptx_without_props_adds_relationships_and_content_types(self):
        src = self._make_pptx()
        cfg = AppConfig(
            mode="edit",
            author="Jane Doe",
            date_mode="random",
            days_ago_min=3,
            days_ago_max=4,
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(src, cfg)
        meta = inspect_file(res.output)
        self.assertEqual(meta.creator, "Jane Doe")
        self.assertEqual(meta.slides, 8)
        self.assertEqual(meta.application, "Microsoft Office PowerPoint")

        with zipfile.ZipFile(res.output, "r") as z:
            self.assertIsNone(z.testzip())
            ct = z.read("[Content_Types].xml").decode("utf-8")
            rels = z.read("_rels/.rels").decode("utf-8")
            self.assertIn("/docProps/core.xml", ct)
            self.assertIn("/docProps/app.xml", ct)
            self.assertIn("docProps/core.xml", rels)
            self.assertIn("docProps/app.xml", rels)
            ET.fromstring(ct.encode("utf-8"))
            ET.fromstring(rels.encode("utf-8"))

    def test_xlsx_edit_keeps_excel_schema_clean(self):
        src = self._make_xlsx()
        cfg = AppConfig(
            mode="edit",
            author="Analyst",
            date_mode="random",
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(src, cfg)
        meta = inspect_file(res.output)
        self.assertEqual(meta.creator, "Analyst")
        self.assertEqual(meta.sheets, 1)
        self.assertEqual(meta.cells, 2)
        self.assertEqual(meta.application, "Microsoft Excel")
        self.assertEqual(meta.total_time, "")

    def test_overwrite_mode_atomic(self):
        src = self._make_docx("inplace.docx")
        cfg = AppConfig(
            mode="edit",
            author="Inplace User",
            date_mode="random",
            output_mode="overwrite",
        )
        res = process_file(src, cfg)
        self.assertEqual(res.output.resolve(), src.resolve())
        meta = inspect_file(src)
        self.assertEqual(meta.creator, "Inplace User")

    def test_child_scoped_namespaces_in_core_xml(self):
        p = self.base / "child_ns.xlsx"
        child_ns_core = (
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties">'
            '<dc:creator xmlns:dc="http://purl.org/dc/elements/1.1/">openpyxl</dc:creator>'
            '<dcterms:created xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:created>'
            "</cp:coreProperties>"
        )
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("[Content_Types].xml", CONTENT_TYPES_BASE)
            z.writestr("_rels/.rels", ROOT_RELS_BASE)
            z.writestr("docProps/core.xml", child_ns_core)
            z.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
            )

        cfg = AppConfig(
            mode="edit",
            author="Timur",
            date_mode="random",
            output_mode="custom",
            custom_output_dir=str(self.out_dir),
        )
        res = process_file(p, cfg)
        meta = inspect_file(res.output)
        self.assertEqual(meta.creator, "Timur")
        self.assertEqual(meta.last_modified_by, "Timur")

    def test_strict_date_validation(self):
        with self.assertRaises(ValueError):
            generate_dates(AppConfig(date_mode="random", hour_start=10, hour_end=53))
        with self.assertRaises(ValueError):
            generate_dates(AppConfig(date_mode="random", hour_start=20, hour_end=10))
        with self.assertRaises(ValueError):
            generate_dates(AppConfig(date_mode="random", days_ago_min=5, days_ago_max=2))
        with self.assertRaises(ValueError):
            generate_dates(AppConfig(date_mode="random", days_ago_min=-1, days_ago_max=2))
        with self.assertRaises(ValueError):
            generate_dates(
                AppConfig(
                    date_mode="manual",
                    manual_created="1111-05-01 12:00",
                    manual_modified="2026-12-10 12:00",
                )
            )
        with self.assertRaises(ValueError):
            generate_dates(
                AppConfig(
                    date_mode="manual",
                    manual_created="2026-12-10 12:00",
                    manual_modified="2150-01-01 12:00",
                )
            )

    def test_config_presets_and_persistence(self):
        cfg_file = self.base / "nested" / "ooxmeta" / "config.json"
        cfg = AppConfig(author="Test Author", company="Lab", keep_original_created=True, hour_start=9, hour_end=21)
        cfg.custom_presets["Diploma"] = cfg.to_preset_dict()
        cfg.apply_preset_dict(BUILTIN_PRESETS["anonymous"])
        self.assertEqual(cfg.mode, "strip")
        cfg.save(cfg_file)

        loaded = AppConfig.load(cfg_file)
        self.assertIn("Diploma", loaded.custom_presets)
        loaded.apply_preset_dict(loaded.custom_presets["Diploma"])
        self.assertEqual(loaded.mode, "edit")
        self.assertEqual(loaded.author, "Test Author")
        self.assertTrue(loaded.keep_original_created)
        self.assertEqual(get_config_path().parent.name, "ooxmeta")

    def test_i18n_parity_and_formatting(self):
        self.assertEqual(set(STRINGS["en"].keys()), set(STRINGS["ru"].keys()))
        self.assertEqual(format_volume("ru", ".xlsx", 0, 0, 1, 247), "1 лист · 247 ячеек")
        self.assertEqual(format_volume("ru", ".docx", 21, 0, 0, 0), "21 слово")
        self.assertEqual(format_volume("ru", ".docx", 22, 0, 0, 0), "22 слова")
        self.assertEqual(format_volume("ru", ".pptx", 90, 10, 0, 0), "10 слайдов · 90 слов")
        self.assertEqual(format_volume("en", ".xlsx", 0, 0, 1, 247), "1 sheet · 247 cells")
        self.assertEqual(format_short_date(datetime(2026, 12, 18, 14, 30), "ru", True), "18 дек, 14:30")
        self.assertEqual(format_short_date(datetime(2026, 12, 18, 14, 30), "ru", False, True), "18 дек 2026")
        self.assertEqual(format_short_date(datetime(2026, 12, 18, 14, 30), "en", False), "Dec 18")
        self.assertEqual(format_file_size(1536), "1.5 KB")


if __name__ == "__main__":
    unittest.main()

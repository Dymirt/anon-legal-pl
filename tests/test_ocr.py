import io
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import Mock, patch

from anon_legal_pl.ocr import _ocr_strony, _tekst_mieszany, pdf_na_tekst


class PdfTest(unittest.TestCase):
    def test_missing_pymupdf_reports_a_file_error(self):
        with patch.dict(sys.modules, {"pymupdf": None}):
            with self.assertRaisesRegex(RuntimeError, r"PyMuPDF>=1\.24\.3"):
                pdf_na_tekst("test.pdf")

    def test_mixed_text_preserves_repeated_lines_without_duplicating_matches(self):
        source = "Sekcja  A\nSekcja  A"
        self.assertEqual(_tekst_mieszany(source, "Sekcja A\nSkan"), source + "\nSkan")
        self.assertEqual(_tekst_mieszany(source, "Sekcja A\nSekcja A\n"), source)

    def test_render_error_is_distinct_from_tesseract_error(self):
        page = Mock()
        page.get_pixmap.side_effect = ValueError("invalid page")
        engine = Mock()
        with (
            patch("anon_legal_pl.ocr._polecenie_tesseract", return_value="tesseract"),
            patch.dict(sys.modules, {"pytesseract": engine, "PIL": Mock()}),
        ):
            region = (40, 100, 550, 750)
            with self.assertRaisesRegex(RuntimeError, "render") as caught:
                _ocr_strony(page, 300, clip=region)
            self.assertEqual(page.get_pixmap.call_args.kwargs["clip"], region)
            self.assertNotIn("Tesseract", str(caught.exception))
            engine.image_to_string.assert_not_called()
            page.get_pixmap.side_effect = None
            page.get_pixmap.return_value.tobytes.return_value = b"png"
            engine.image_to_string.side_effect = OSError("missing executable")
            with self.assertRaisesRegex(RuntimeError, "Tesseract"):
                _ocr_strony(page, 300)


@unittest.skipUnless(find_spec("pymupdf"), "Test wymaga opcjonalnej zależności PDF")
class PageSelectionTest(unittest.TestCase):
    LOGO = (12, 12, 52, 52)
    SCAN = (40, 100, 550, 750)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.pdf"

    def write_pdf(self, *pages):
        import pymupdf

        with pymupdf.open() as doc:
            for text, *images in pages:
                page = doc.new_page()
                if text:
                    page.insert_text((72, 72), text)
                for rect in images:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 40, 40), False)
                    pix.clear_with(240)
                    page.insert_image(rect, pixmap=pix, keep_proportion=False)
            doc.save(self.path)

    def test_native_pdf_uses_the_documented_import(self):
        source = "To test odczytu tekstu z dokumentu PDF."
        self.write_pdf((source,))
        self.assertEqual(pdf_na_tekst(self.path), source)

    def test_short_native_text_does_not_need_ocr(self):
        self.write_pdf(("Podpis",))
        with patch("anon_legal_pl.ocr._ocr_strony", side_effect=AssertionError("unexpected OCR")) as ocr:
            self.assertEqual(pdf_na_tekst(self.path), "Podpis")
            ocr.assert_not_called()

    def test_small_logo_preserves_native_email_without_ocr(self):
        source = "Adres kontaktowy\njan.testowy@example.com"
        self.write_pdf((source, self.LOGO))
        with patch("anon_legal_pl.ocr._ocr_strony", side_effect=RuntimeError("brak Tesseracta")) as ocr:
            self.assertEqual(pdf_na_tekst(self.path), source)
            ocr.assert_not_called()

    def test_mixed_page_with_long_header_uses_ocr_only_in_image(self):
        header = "Testowy naglowek zawierajacy ponad trzydziesci znakow"
        self.write_pdf((header, self.SCAN), ("Podpis",))
        with patch("anon_legal_pl.ocr._ocr_strony", return_value=header + "\nSkan") as ocr:
            self.assertEqual(pdf_na_tekst(self.path), header + "\nSkan\n\nPodpis")
            ocr.assert_called_once()
            self.assertEqual(tuple(ocr.call_args.kwargs["clip"]), self.SCAN)

    def test_mixed_page_reads_each_large_image_and_skips_logo(self):
        top, bottom = (40, 100, 550, 350), (40, 400, 550, 750)
        self.write_pdf(("Naglowek", self.LOGO, top, bottom))
        with patch("anon_legal_pl.ocr._ocr_strony", side_effect=["Skan 1", "Skan 2"]) as ocr:
            self.assertEqual(pdf_na_tekst(self.path), "Naglowek\nSkan 1\nSkan 2")
            self.assertEqual([tuple(c.kwargs["clip"]) for c in ocr.call_args_list], [top, bottom])

    def test_rotated_page_clips_the_visible_image_once(self):
        import pymupdf

        self.write_pdf(("Naglowek", self.SCAN, self.SCAN))
        with pymupdf.open(self.path) as doc:
            doc[0].set_rotation(90)
            doc.saveIncr()
        with patch("anon_legal_pl.ocr._ocr_strony", return_value="Skan") as ocr:
            self.assertEqual(pdf_na_tekst(self.path), "Naglowek\nSkan")
            ocr.assert_called_once()
            self.assertEqual(tuple(ocr.call_args.kwargs["clip"]), (92, 40, 742, 550))

    def test_ocr_failure_warns_only_when_native_text_is_available(self):
        self.write_pdf(("Naglowek", self.SCAN))
        with patch("anon_legal_pl.ocr._ocr_strony", side_effect=RuntimeError("brak Tesseracta")):
            with self.assertWarnsRegex(RuntimeWarning, "(?i)obraz"):
                self.assertEqual(pdf_na_tekst(self.path), "Naglowek")
            with self.assertRaisesRegex(RuntimeError, "Tesseract"):
                pdf_na_tekst(self.path, wymus_ocr=True)
            self.write_pdf(("", self.SCAN))
            with self.assertRaisesRegex(RuntimeError, "Tesseract"):
                pdf_na_tekst(self.path)

    def test_mixed_page_retains_text_omitted_by_ocr(self):
        self.write_pdf(("Naglowek", self.SCAN))
        for result in ("Skan", ""):
            with self.subTest(result=result), patch("anon_legal_pl.ocr._ocr_strony", return_value=result):
                self.assertEqual(pdf_na_tekst(self.path), ("Naglowek\n" + result).strip())

    def test_image_only_page_uses_ocr(self):
        self.write_pdf(("", self.SCAN))
        with patch("anon_legal_pl.ocr._ocr_strony", return_value="Skan") as ocr:
            self.assertEqual(pdf_na_tekst(self.path, dpi=175), "Skan")
            self.assertEqual(ocr.call_args.args[1], 175)
            self.assertIsNone(ocr.call_args.kwargs.get("clip"))

    def test_cli_force_ocr(self):
        import ocr

        self.write_pdf(("Podpis",))
        target = self.path.with_suffix(".txt")
        with (
            patch.object(sys, "argv", ["ocr.py", "--wymus-ocr", str(self.path), str(target)]),
            patch("sys.stdout", new_callable=io.StringIO),
            patch("anon_legal_pl.ocr._ocr_strony", return_value="Skan") as read,
        ):
            ocr.main()
            read.assert_called_once()
            self.assertEqual(target.read_text(encoding="utf-8"), "Skan")

    def test_force_ocr_bypasses_text_extraction_on_every_page(self):
        self.write_pdf(("Tekst",), ("Naglowek", self.SCAN))
        with (
            patch("pymupdf.Page.get_text", side_effect=AssertionError("unexpected extraction")),
            patch("anon_legal_pl.ocr._ocr_strony", side_effect=["OCR 1", "OCR 2"]) as ocr,
        ):
            self.assertEqual(pdf_na_tekst(self.path, wymus_ocr=True), "OCR 1\n\nOCR 2")
            self.assertEqual(ocr.call_count, 2)
            self.assertTrue(all(c.kwargs.get("clip") is None for c in ocr.call_args_list))

    def test_explicit_legacy_threshold_is_respected(self):
        self.write_pdf(("Podpis",))
        with patch("anon_legal_pl.ocr._ocr_strony", return_value="OCR") as ocr:
            self.assertEqual(pdf_na_tekst(self.path, 200, 30), "OCR")
            ocr.assert_called_once()

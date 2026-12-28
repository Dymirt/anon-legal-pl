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
        self.assertEqual(_tekst_mieszany(source, "Sekcja A\nSkan"), "Sekcja  A\nSekcja A\nSkan")
        self.assertEqual(_tekst_mieszany(source, "Sekcja A\nSekcja A\n"), source)

    def test_render_error_is_distinct_from_tesseract_error(self):
        page = Mock()
        page.get_pixmap.side_effect = ValueError("invalid page")
        engine = Mock()
        with (
            patch("anon_legal_pl.ocr._polecenie_tesseract", return_value="tesseract"),
            patch.dict(sys.modules, {"pytesseract": engine, "PIL": Mock()}),
        ):
            with self.assertRaisesRegex(RuntimeError, "render") as caught:
                _ocr_strony(page, 300)
            self.assertNotIn("Tesseract", str(caught.exception))
            engine.image_to_string.assert_not_called()
            page.get_pixmap.side_effect = None
            page.get_pixmap.return_value.tobytes.return_value = b"png"
            engine.image_to_string.side_effect = OSError("missing executable")
            with self.assertRaisesRegex(RuntimeError, "Tesseract"):
                _ocr_strony(page, 300)


@unittest.skipUnless(find_spec("pymupdf"), "Test wymaga opcjonalnej zależności PDF")
class PageSelectionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.pdf"

    def write_pdf(self, *pages):
        import pymupdf

        with pymupdf.open() as doc:
            for text, image in pages:
                page = doc.new_page()
                if text:
                    page.insert_text((72, 72), text)
                if image:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 40, 40), False)
                    pix.clear_with(240)
                    page.insert_image((40, 100, 550, 750), pixmap=pix)
            doc.save(self.path)

    def test_native_pdf_uses_the_documented_import(self):
        source = "To test odczytu tekstu z dokumentu PDF."
        self.write_pdf((source, False))
        self.assertEqual(pdf_na_tekst(self.path), source)

    def test_short_native_text_does_not_need_ocr(self):
        self.write_pdf(("Podpis", False))
        with patch("anon_legal_pl.ocr._ocr_strony", side_effect=AssertionError("unexpected OCR")) as ocr:
            self.assertEqual(pdf_na_tekst(self.path), "Podpis")
            ocr.assert_not_called()

    def test_mixed_page_with_long_header_uses_ocr_once(self):
        header = "Testowy naglowek zawierajacy ponad trzydziesci znakow"
        self.write_pdf((header, True), ("Podpis", False))
        with patch("anon_legal_pl.ocr._ocr_strony", return_value=header + "\nSkan") as ocr:
            self.assertEqual(pdf_na_tekst(self.path), header + "\nSkan\n\nPodpis")
            ocr.assert_called_once()

    def test_mixed_page_retains_text_omitted_by_ocr(self):
        self.write_pdf(("Naglowek", True))
        for result in ("Skan", ""):
            with self.subTest(result=result), patch("anon_legal_pl.ocr._ocr_strony", return_value=result):
                self.assertEqual(pdf_na_tekst(self.path), ("Naglowek\n" + result).strip())

    def test_image_only_page_uses_ocr(self):
        self.write_pdf(("", True))
        with patch("anon_legal_pl.ocr._ocr_strony", return_value="Skan") as ocr:
            self.assertEqual(pdf_na_tekst(self.path, dpi=175), "Skan")
            self.assertEqual(ocr.call_args.args[1], 175)

    def test_cli_force_ocr(self):
        import ocr

        self.write_pdf(("Podpis", False))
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
        self.write_pdf(("Tekst", False), ("Naglowek", True))
        with (
            patch("pymupdf.Page.get_text", side_effect=AssertionError("unexpected extraction")),
            patch("anon_legal_pl.ocr._ocr_strony", side_effect=["OCR 1", "OCR 2"]) as ocr,
        ):
            self.assertEqual(pdf_na_tekst(self.path, wymus_ocr=True), "OCR 1\n\nOCR 2")
            self.assertEqual(ocr.call_count, 2)

    def test_explicit_legacy_threshold_is_respected(self):
        self.write_pdf(("Podpis", False))
        with patch("anon_legal_pl.ocr._ocr_strony", return_value="OCR") as ocr:
            self.assertEqual(pdf_na_tekst(self.path, 200, 30), "OCR")
            ocr.assert_called_once()

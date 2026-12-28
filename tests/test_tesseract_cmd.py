import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from anon_legal_pl import ocr


class TesseractCommandTest(unittest.TestCase):
    def test_explicit_command_name_is_resolved_on_path(self):
        executable = Path(sys.executable)
        with patch.dict(os.environ, TESSERACT_CMD=executable.name, PATH=str(executable.parent)):
            self.assertEqual(ocr._polecenie_tesseract(), sys.executable)

    def test_explicit_executable_path_takes_precedence(self):
        engine = Mock()
        engine.image_to_osd.return_value = {}
        engine.image_to_string.return_value = "tekst"
        page = Mock()
        page.get_pixmap.return_value.tobytes.return_value = b"png"
        with (
            patch.dict(os.environ, TESSERACT_CMD=sys.executable),
            patch.dict(sys.modules, {"pytesseract": engine, "PIL": Mock()}),
        ):
            self.assertEqual(ocr._ocr_strony(page, 300), "tekst")
        self.assertEqual(engine.pytesseract.tesseract_cmd, sys.executable)

    def test_invalid_setting_stops_ocr_even_if_default_exists(self):
        engine = Mock()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, PATH=directory),
            patch.object(ocr, "_TESS_WINDOWS", sys.executable),
            patch.dict(sys.modules, {"pytesseract": engine, "PIL": Mock()}),
        ):
            for value in ("", "missing-tesseract", str(Path(directory) / "missing-tesseract")):
                with self.subTest(value=value):
                    os.environ["TESSERACT_CMD"] = value
                    with self.assertRaisesRegex(RuntimeError, "TESSERACT_CMD"):
                        ocr._ocr_strony(Mock(), 300)
            engine.image_to_osd.assert_not_called()
            engine.image_to_string.assert_not_called()

    def test_unset_command_uses_available_default_or_path(self):
        with patch.dict(os.environ), tempfile.TemporaryDirectory() as directory:
            os.environ.pop("TESSERACT_CMD", None)
            with patch.object(ocr, "_TESS_WINDOWS", sys.executable):
                self.assertEqual(ocr._polecenie_tesseract(), sys.executable)
            with patch.object(ocr, "_TESS_WINDOWS", str(Path(directory) / "missing.exe")):
                self.assertEqual(ocr._polecenie_tesseract(), "tesseract")

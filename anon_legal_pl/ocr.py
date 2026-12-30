"""
Lokalna ekstrakcja tekstu z PDF przez funkcję pdf_na_tekst().

Strona z samym tekstem    -> odczyt przez PyMuPDF, także dla krótkich podpisów.
Strona mieszana           -> tekst natywny i OCR dużych obszarów obrazów.
Skan bez tekstu           -> OCR całej strony przez Tesseract (język polski).
Skan obrócony             -> auto-wykrycie orientacji (OSD) i obrót przed OCR.

Zależności: pip install "PyMuPDF>=1.24.3"  (PDF natywny — wystarczy)
            pip install pytesseract pillow  + Tesseract z danymi 'pol' i 'osd' (skany)

"""
import io
import os
import shutil
import sys
import warnings
from collections import Counter

_TESS_WINDOWS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
_MIN_UDZIAL_OBRAZU = 0.02


class OstrzezenieOCR(RuntimeWarning):
    """Odczytano warstwę tekstową, ale OCR obrazu się nie powiódł."""


def _polecenie_tesseract():
    """Sprawdź konfigurację dopiero wtedy, gdy strona wymaga OCR."""
    ustawienie = os.environ.get("TESSERACT_CMD")
    if ustawienie is None:
        return shutil.which(_TESS_WINDOWS) or "tesseract"
    polecenie = shutil.which(ustawienie)
    if not polecenie:
        raise RuntimeError(
            "Nieprawidłowe TESSERACT_CMD. Podaj ścieżkę do pliku wykonywalnego "
            "lub nazwę polecenia dostępnego w PATH."
        )
    return polecenie


def _ocr_strony(page, dpi, *, clip=None):
    polecenie = _polecenie_tesseract()
    try:
        import pytesseract
        from PIL import Image
    except ImportError as e:
        raise RuntimeError(
            "Strona wymaga OCR, ale brakuje pytesseract/Pillow. "
            "Zainstaluj: pip install pytesseract pillow"
        ) from e
    pytesseract.pytesseract.tesseract_cmd = polecenie

    try:
        pix = page.get_pixmap(dpi=dpi, clip=clip)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
    except Exception as e:
        raise RuntimeError("Nie udało się wyrenderować strony PDF do obrazu dla OCR.") from e

    # auto-korekta orientacji: obrócony skan psuje OCR. OSD wykrywa kąt, obracamy.
    try:
        osd = pytesseract.image_to_osd(img, output_type=pytesseract.Output.DICT)
        kat = int(osd.get("rotate", 0))
        if kat:
            img = img.rotate(-kat, expand=True)
    except Exception:
        pass  # OSD bywa zawodny przy małej ilości tekstu — wtedy OCR bez obracania

    try:
        return pytesseract.image_to_string(img, lang="pol")
    except Exception as e:
        raise RuntimeError(
            "OCR nie zadziałał — sprawdź instalację Tesseracta i danych języka 'pol'."
        ) from e


def _tekst_mieszany(tekst, odczyt):
    """Do oryginalnego tekstu dopisz tylko wiersze brakujące w warstwie tekstowej."""
    if not odczyt.strip() or tekst.split() == odczyt.split():
        return tekst
    natywne = Counter(" ".join(w.split()) for w in tekst.splitlines())
    wynik = [tekst]
    for wiersz in odczyt.splitlines():
        klucz = " ".join(wiersz.split())
        if natywne[klucz]:
            natywne[klucz] -= 1
        elif klucz:
            wynik.append(wiersz)
    return "\n".join(wynik)


def _obszary_obrazow(page):
    """Pomiń drobne elementy graficzne i wielokrotne rysowanie tego samego obszaru."""
    import pymupdf

    granica = page.rect.get_area() * _MIN_UDZIAL_OBRAZU
    obszary = set()
    for obraz in page.get_image_info():
        # get_image_info zwraca współrzędne sprzed obrotu, get_pixmap używa obróconej strony.
        obszar = (pymupdf.Rect(obraz["bbox"]) * page.rotation_matrix) & page.rect
        if not obszar.is_empty and obszar.get_area() >= granica:
            obszary.add(tuple(obszar))
    return sorted(obszary, key=lambda r: (r[1], r[0], r[3], r[2]))


def pdf_na_tekst(path, dpi=300, prog_tekstu=1, *, wymus_ocr=False):
    """Odczytaj tekst natywny i uzupełnij go o tekst z obrazów.

    prog_tekstu ustala minimalną liczbę znaków, poniżej której OCR obejmuje całą stronę.
    wymus_ocr pomija warstwę tekstową na każdej stronie.
    """
    try:
        import pymupdf
    except ImportError as e:
        raise RuntimeError('Odczyt PDF wymaga pakietu PyMuPDF>=1.24.3.') from e
    czesci = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, 1):
            tekst = "" if wymus_ocr else page.get_text().strip()
            if not tekst or len(tekst) < prog_tekstu:
                tekst = _ocr_strony(page, dpi)
                tryb = "OCR" if tekst.strip() else "OCR (nie rozpoznano tekstu)"
            else:
                obszary = _obszary_obrazow(page)
                odczyty = []
                for nr, obszar in enumerate(obszary, 1):
                    try:
                        odczyty.append(_ocr_strony(page, dpi, clip=obszar))
                    except RuntimeError as blad:
                        warnings.warn(
                            f"Strona {i}, obraz {nr}. Nie odczytano treści obrazu. "
                            f"Zachowano warstwę tekstową. {blad}",
                            OstrzezenieOCR, stacklevel=2,
                        )
                if odczyty:
                    tekst = _tekst_mieszany(tekst, "\n".join(odczyty))
                tryb = "warstwa tekstowa + OCR obrazów" if odczyty else "warstwa tekstowa"
            czesci.append(tekst)
            print(f"strona {i}/{len(doc)}: {tryb}", file=sys.stderr)
    return "\n\n".join(czesci)

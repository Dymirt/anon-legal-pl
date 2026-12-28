"""
Lokalna ekstrakcja tekstu z PDF przez funkcję pdf_na_tekst().

Strona z samym tekstem    -> odczyt przez PyMuPDF, także dla krótkich podpisów.
Skan lub strona mieszana  -> OCR całej strony przez Tesseract (język polski).
Skan obrócony             -> auto-wykrycie orientacji (OSD) i obrót przed OCR.

Zależności: pip install "PyMuPDF>=1.24.3"  (PDF natywny — wystarczy)
            pip install pytesseract pillow  + Tesseract z danymi 'pol' i 'osd' (skany)

"""
import io
import os
import shutil
import sys
from collections import Counter

_TESS_WINDOWS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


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


def _ocr_strony(page, dpi):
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
        pix = page.get_pixmap(dpi=dpi)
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
    """Zachowaj wiersze z warstwy tekstowej, które pominął OCR całej strony."""
    if not odczyt.strip() or tekst.split() == odczyt.split():
        return tekst
    rozpoznane = Counter(" ".join(w.split()) for w in odczyt.splitlines())
    brakujace = []
    for wiersz in tekst.splitlines():
        klucz = " ".join(wiersz.split())
        if rozpoznane[klucz]:
            rozpoznane[klucz] -= 1
        elif klucz:
            brakujace.append(wiersz)
    return "\n".join([*brakujace, odczyt])


def pdf_na_tekst(path, dpi=300, prog_tekstu=1, *, wymus_ocr=False):
    """Czytaj tekst natywny lub wykonaj OCR strony z obrazami albo bez tekstu.

    prog_tekstu ustala minimalną liczbę znaków dla stron bez obrazów.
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
            # get_image_info obejmuje również obrazy osadzone bezpośrednio w strumieniu strony.
            ma_obrazy = not wymus_ocr and bool(page.get_image_info())
            if wymus_ocr or ma_obrazy or len(tekst) < prog_tekstu:
                odczyt = _ocr_strony(page, dpi)
                czesci.append(_tekst_mieszany(tekst, odczyt) if ma_obrazy and tekst else odczyt)
                tryb = "OCR" if odczyt.strip() else "OCR (nie rozpoznano tekstu)"
            else:
                czesci.append(tekst)
                tryb = "warstwa tekstowa"
            print(f"strona {i}/{len(doc)}: {tryb}", file=sys.stderr)
    return "\n\n".join(czesci)

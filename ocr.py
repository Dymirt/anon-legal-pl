#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ocr.py — LOKALNA ekstrakcja tekstu z PDF do .txt, oraz funkcja pdf_na_tekst()
do użycia z ui.py. 100% offline.

Strona z samym tekstem    -> odczyt przez PyMuPDF.
Strona mieszana           -> tekst natywny i OCR dużych obszarów obrazów.
Skan bez tekstu           -> OCR całej strony przez Tesseract (język polski).
Skan obrócony             -> auto-wykrycie orientacji (OSD) i obrót przed OCR.

Zależności: pip install "PyMuPDF>=1.24.3"  (PDF natywny — wystarczy)
            pip install pytesseract pillow  + Tesseract z danymi 'pol' i 'osd' (skany)

CLI:  python ocr.py [--wymus-ocr] akta.pdf akta.txt
"""
import argparse

from anon_legal_pl.ocr import pdf_na_tekst


def main():
    parser = argparse.ArgumentParser(description="Lokalny odczyt tekstu z PDF.")
    parser.add_argument("wejscie", help="plik PDF")
    parser.add_argument("wyjscie", help="wynikowy plik tekstowy")
    parser.add_argument("--wymus-ocr", action="store_true", help="Użyj OCR na wszystkich stronach PDF.")
    args = parser.parse_args()
    try:
        tekst = pdf_na_tekst(args.wejscie, wymus_ocr=args.wymus_ocr)
    except RuntimeError as blad:
        parser.exit(1, f"{blad}\n")
    with open(args.wyjscie, "w", encoding="utf-8") as f:
        f.write(tekst)
    print(f"OK: {args.wyjscie}")

if __name__ == "__main__":
    main()

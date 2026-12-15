"""Regenerate tests/fixtures/sample_bill.pdf. Run once by hand; tests only read the committed PDF.

reportlab is NOT a project dependency. Use a throwaway environment:
    python3.11 -m venv /tmp/pdfgen   # reportlab needs Python 3.10+ && /tmp/pdfgen/bin/pip install reportlab==5.1.0
    /tmp/pdfgen/bin/python tests/fixtures/make_sample_pdf.py

Synthetic bill (fictional vendor, fake GSTIN in the valid format). Fixed metadata, so the file is
reproducible byte for byte.
"""

from pathlib import Path

from reportlab.lib.pagesizes import A6
from reportlab.pdfgen import canvas

LINES = [
    "Saravana Bhavan",
    "Bill No: SB-5120",
    "Date: 03/11/2026 20:15",
    "Meals x2 450.00",
    "GST 5% 22.50",
    "TOTAL 472.50",
    "GSTIN 29ABCDE1234F1Z5",
]
OUT = Path(__file__).with_name("sample_bill.pdf")

c = canvas.Canvas(str(OUT), pagesize=A6, invariant=1, pageCompression=1)  # invariant: no timestamps / random IDs
c.setTitle("Sample bill (synthetic)")
y = A6[1] - 40
for line in LINES:
    c.drawString(24, y, line)
    y -= 16
c.save()
print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")

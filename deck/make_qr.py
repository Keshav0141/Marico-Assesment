"""One page with QR codes for the live prototype and the GitHub repository (deck/QR_Codes.pdf + .png).

    python make_qr.py
Uses reportlab's built-in QR encoder; renders a PNG with PyMuPDF and checks both codes decode with OpenCV.
"""
from pathlib import Path

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

HERE = Path(__file__).parent
LINKS = [("Live prototype", "Talk to Asha in the browser, or listen to a recorded call",
          "https://marico-agent.vercel.app"),
         ("Source code", "Working prototype, tests, data and both decks on GitHub",
          "https://github.com/Keshav0141/Marico-Assesment")]
TEAL, INK, MUTED, SAFFRON, SOFT = (HexColor(c) for c in ("#0B4F4A", "#14211F", "#5E6E6C", "#F2A900", "#EEF5F3"))


def qr(c, url, x, y, size):
    w = QrCodeWidget(url, barLevel="Q", barBorder=2)   # 'Q' survives ~25% damage; 2-module quiet zone on white
    x0, y0, x1, y1 = w.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


def build(pdf: Path):
    W, H = landscape(A4)
    c = canvas.Canvas(str(pdf), pagesize=(W, H))
    c.setTitle("Asha - QR codes: live prototype and GitHub")
    c.setAuthor("Aryan Prasad (DA25M007)")
    c.setFillColor(TEAL); c.rect(0, H - 120, W, 120, stroke=0, fill=1)
    c.setFillColor(SAFFRON); c.roundRect(40, H - 52, 300, 22, 11, stroke=0, fill=1)
    c.setFillColor(INK); c.setFont("Helvetica-Bold", 10); c.drawString(52, H - 45, "MARICO x IIT MADRAS  ·  CASE STUDY SUBMISSION")
    c.setFillColor(white); c.setFont("Helvetica-Bold", 24)
    c.drawString(40, H - 88, "Asha: AI telecalling agent for General Trade")
    c.setFont("Helvetica", 13); c.drawString(40, H - 108, "Aryan Prasad  ·  Roll No. DA25M007")

    card_w, card_h, gap = 360, 380, 42
    x0 = (W - 2 * card_w - gap) / 2
    for i, (title, sub, url) in enumerate(LINKS):
        x, y = x0 + i * (card_w + gap), 50
        c.setFillColor(SOFT); c.roundRect(x, y, card_w, card_h, 16, stroke=0, fill=1)
        c.setFillColor(white); c.roundRect(x + 55, y + 100, 250, 250, 10, stroke=0, fill=1)
        qr(c, url, x + 60, y + 105, 240)
        c.setFillColor(TEAL); c.setFont("Helvetica-Bold", 18); c.drawCentredString(x + card_w / 2, y + 72, title)
        c.setFillColor(MUTED); c.setFont("Helvetica", 10.5); c.drawCentredString(x + card_w / 2, y + 54, sub)
        c.setFillColor(INK); c.setFont("Helvetica-Bold", 11); c.drawCentredString(x + card_w / 2, y + 30, url.replace("https://", ""))
        c.linkURL(url, (x, y, x + card_w, y + card_h), relative=0)
    c.setFillColor(MUTED); c.setFont("Helvetica", 9)
    c.drawCentredString(W / 2, 22, "Scan with a phone camera, or click a card in the PDF.")
    c.showPage(); c.save()


def check(pdf: Path, png: Path):
    import cv2
    import fitz
    fitz.open(pdf)[0].get_pixmap(dpi=200).save(png)
    found = set(cv2.QRCodeDetector().detectAndDecodeMulti(cv2.imread(str(png)))[1])
    want = {u for *_, u in LINKS}
    assert want <= found, f"decoded {found}, expected {want}"
    print("both QR codes decode:", ", ".join(sorted(want)))


if __name__ == "__main__":
    pdf, png = HERE / "QR_Codes.pdf", HERE / "QR_Codes.png"
    build(pdf)
    check(pdf, png)
    print("wrote", pdf.name, "and", png.name)

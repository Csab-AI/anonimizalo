"""A forrasok.py jelölt szövegeiből elkészíti a tesztfájlokat (fajlok/) és a címkefájlt (cimkek.json).

Futtatás:  python tesztkeszlet/generalo.py
Kell hozzá: python-docx, openpyxl, reportlab, Pillow, pypdfium2 (és egy Unicode-betűkészlet, pl. DejaVu Sans).
"""
import json, os, re, sys

ITT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ITT)
from forrasok import MIND  # noqa: E402

KI = os.path.join(ITT, "fajlok")
JEL = re.compile(r"\[\[([^:\]]+):([^:\]]+):(.+?)\]\]", re.S)
SZAM = re.compile(r"\{\{SZÁM:([^:]+):([^:]+):([^}]+)\}\}")


def tisztit(s, cimkek, dok):
    """Jelölés eltávolítása, címkék gyűjtése."""
    def r(m):
        cimkek.append({"dok": dok, "kategoria": m.group(1), "entitas": m.group(2), "szoveg": m.group(3)})
        return m.group(3)
    return JEL.sub(r, s)


def betukeszlet():
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", r"C:\Windows\Fonts\arial.ttf",
              "/System/Library/Fonts/Supplemental/Arial.ttf"]:
        if os.path.exists(p): return p
    raise SystemExit("Nem találok Unicode-betűkészletet (DejaVuSans.ttf vagy arial.ttf).")


def docx_ir(d, cimkek, cel):
    import docx
    doc = docx.Document()
    if d.get("fejlec"):
        doc.sections[0].header.paragraphs[0].text = tisztit(d["fejlec"], cimkek, d["nev"])
    for b in d["bekezdesek"]:
        doc.add_paragraph(tisztit(b, cimkek, d["nev"]))
    if d.get("tablazat"):
        t = doc.add_table(rows=len(d["tablazat"]), cols=len(d["tablazat"][0]))
        for i, sor in enumerate(d["tablazat"]):
            for j, c in enumerate(sor):
                t.cell(i, j).text = tisztit(c, cimkek, d["nev"])
    doc.save(cel)


def pdf_ir(sorok, cel, betu):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("U", betu))
    c = canvas.Canvas(cel, pagesize=A4)
    c.setFont("U", 11)
    y = A4[1] - 60
    for s in sorok:
        for darab in s.split("\n"):
            szavak, sor = darab.split(" "), ""
            for w in szavak:   # egyszerű tördelés 85 karakterre
                if len(sor) + len(w) + 1 > 85:
                    c.drawString(50, y, sor); y -= 16; sor = w
                else:
                    sor = (sor + " " + w).strip()
            c.drawString(50, y, sor); y -= 16
        y -= 6
    c.save()


def szkennelt_ir(sorok, cel, betu):
    """Szöveges PDF → 200 dpi-s, kissé zajos szürkeárnyalatos kép → képalapú PDF."""
    import pypdfium2 as pdfium
    from PIL import ImageFilter
    ideig = cel + ".tmp.pdf"
    pdf_ir(sorok, ideig, betu)
    p = pdfium.PdfDocument(ideig)
    kep = p[0].render(scale=200 / 72).to_pil().convert("L").rotate(0.4, fillcolor=255).filter(ImageFilter.GaussianBlur(0.6))
    p.close(); os.remove(ideig)
    kep.save(cel, "PDF", resolution=200)


def xlsx_ir(d, cimkek, cel):
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active
    ws.title = d["munkalap"]
    k, e, sz = d["munkalap_cimke"]
    cimkek.append({"dok": d["nev"], "kategoria": k, "entitas": e, "szoveg": sz, "hely": "munkalapnév"})
    for sor in d["sorok"]:
        ki = []
        for c in sor:
            if isinstance(c, str) and SZAM.fullmatch(c):
                m = SZAM.fullmatch(c)
                cimkek.append({"dok": d["nev"], "kategoria": m.group(1), "entitas": m.group(2),
                               "szoveg": m.group(3), "hely": "számcella"})
                ki.append(int(m.group(3)))
            elif isinstance(c, str):
                ki.append(tisztit(c, cimkek, d["nev"]))
            else:
                ki.append(c)
        ws.append(ki)
    wb.save(cel)


def main():
    os.makedirs(KI, exist_ok=True)
    betu = betukeszlet()
    cimkek, fajlok = [], []
    for d in MIND:
        t = d["tipus"]
        if t == "docx":
            cel = os.path.join(KI, d["nev"] + ".docx"); docx_ir(d, cimkek, cel)
        elif t == "pdf":
            cel = os.path.join(KI, d["nev"] + ".pdf")
            pdf_ir([tisztit(b, cimkek, d["nev"]) for b in d["bekezdesek"]], cel, betu)
        elif t == "szkennelt":
            cel = os.path.join(KI, d["nev"] + ".pdf")
            szkennelt_ir([tisztit(b, cimkek, d["nev"]) for b in d["bekezdesek"]], cel, betu)
        elif t == "txt":
            cel = os.path.join(KI, d["nev"] + ".txt")
            open(cel, "w", encoding="utf-8").write(tisztit(d["szoveg"], cimkek, d["nev"]))
        elif t == "xlsx":
            cel = os.path.join(KI, d["nev"] + ".xlsx"); xlsx_ir(d, cimkek, cel)
        fajlok.append({"dok": d["nev"], "fajl": os.path.basename(cel), "tipus": t})
    import rejtett
    fajlok += rejtett.mind(KI, cimkek, betu)
    fajlok += rejtett.mind2(KI, cimkek, betu)
    import audit
    fajlok += audit.mind3(KI, cimkek, betu)
    import audit2
    fajlok += audit2.mind4(KI, cimkek, betu)
    import audit3
    fajlok += audit3.mind5(KI, cimkek, betu)
    import audit4
    fajlok += audit4.mind6(KI, cimkek, betu)
    json.dump({"fajlok": fajlok, "cimkek": cimkek}, open(os.path.join(ITT, "cimkek.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"{len(fajlok)} fájl, {len(cimkek)} címke → {KI}")


if __name__ == "__main__":
    main()

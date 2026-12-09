"""A negyedik független átvizsgálás (2026. december) által talált hibák tesztesetei. Minden adat kitalált.
Fejjel lefelé álló „kereshető” (szövegréteges) szkennelés, fektetve szkennelt lap, több címke egy sorban,
iratszám-címkék, magányos névcella a költségvetés megjegyzés oszlopában."""
import os, re

from audit import ADATOK, SOROK
from audit3 import _lapkep
from rejtett import _cimke


def _cimkek(cimkek, dok, hely):
    for k, e, sz in ADATOK: _cimke(cimkek, dok, k, e, sz, hely)


def mind6(ki, cimkek, betu):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    fajlok = []
    # 1. fejjel lefelé szkennelt lap, rajta (használhatatlan) láthatatlan szövegréteg – „kereshető PDF”
    dok = "35_pdf_keresheto_180"; cel = os.path.join(ki, "35_keresheto_fejjel_lefele.pdf")
    c = canvas.Canvas(cel, pagesize=A4); c.drawImage(ImageReader(_lapkep(betu).rotate(180).convert("L")), 0, 0, width=A4[0], height=A4[1])
    t = c.beginText(); t.setTextRenderMode(3); t.setFont("Helvetica", 10)
    for i, s in enumerate(SOROK + ["szemet szovegreteg a fejjel lefele allo lapon"] * 3):
        t.setTextOrigin(60, 120 + i * 25); t.textOut(re.sub(r"[A-Za-z]", "u", s.encode("ascii", "ignore").decode())[::-1])
    c.drawText(t); c.save()
    _cimkek(cimkek, dok, "PDF: fejjel lefelé álló szkennelés szövegréteggel")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 2. fektetve (270 fokkal elforgatva) szkennelt lap
    dok = "36_pdf_szkennelt_270"; cel = os.path.join(ki, "36_szkennelt_fektetve.pdf")
    c = canvas.Canvas(cel, pagesize=(A4[1], A4[0]))
    c.drawImage(ImageReader(_lapkep(betu).rotate(270, expand=True).convert("L")), 0, 0, width=A4[1], height=A4[0]); c.save()
    _cimkek(cimkek, dok, "PDF: fektetve szkennelt oldal")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 3. több címke egy sorban, iratszám-címkék; megmaradó sorszám, tervszám, tervlapszám
    dok = "37_txt_cimkek"; cel = os.path.join(ki, "37_cimkek.txt")
    open(cel, "w", encoding="utf-8").write(
        "TELJESÍTÉSIGAZOLÁS\nSorszám: TIG-2026/031\n"
        "Szerződésszám: KNI-VSZ-2026/0388; Munkaszám: M-77/2026; Iktatószám: IK-2026-00412.\n"
        "Jegyzőkönyv száma: MTA-2026-0092, kelt: 2026. május 12.\n\n"
        "Sorszám: 3. Tervszám: É-01. Az S-12/A számú terv szerinti megrendelés teljesült.\n"
        "A Zsályaliget Építő Kft. és a Baumit Kft. megállapodott; a Baumit MPI 25 vakolatot a Zsályaliget hordja fel.\n")
    for k, e, sz in (("AZONOSÍTÓ", "T1", "TIG-2026/031"), ("AZONOSÍTÓ", "T2", "KNI-VSZ-2026/0388"), ("AZONOSÍTÓ", "T3", "M-77/2026"),
                     ("AZONOSÍTÓ", "T4", "IK-2026-00412"), ("AZONOSÍTÓ", "T5", "MTA-2026-0092"),
                     ("CÉG", "T6", "Zsályaliget Építő Kft"), ("CÉG", "T6", "Zsályaliget"), ("CÉG", "T7", "Baumit Kft")):
        cimkek.append({"dok": dok, "kategoria": k, "entitas": e, "szoveg": sz})
    for sz in ("Sorszám: 3", "É-01", "S-12/A", "Baumit MPI 25", "2026. május 12"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "txt"})
    # 4. költségvetés: név a megjegyzés oszlopban (magányos névcella)
    import openpyxl
    dok = "38_excel_megjegyzes_nev"; cel = os.path.join(ki, "38_megjegyzes_nev.xlsx")
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Tételek"
    ws.append(["Ssz.", "Tételszám", "Tétel szövege", "Menny.", "Egység", "Egységár", "Megjegyzés"])
    for sor in ((1, "33-002-1.3", "Lábazati vakolat Baumit MPA 35", 184.4, "m2", 28300, "tervező jóváhagyásával"),
                (2, "33-003-1.4", "Falazat Porotherm 38 téglából", 260.1, "m2", 1600, "Vattamány Rudolf intézi"),
                (3, "33-005-1.1", "Vasbeton pillér készítése C30/37 betonból", 218.7, "m3", 18300, "Kereki Ödön"),
                (4, "33-006-1.2", "Zsaluzás fa zsaluzattal", 48, "m2", 25300, "2 rétegben"),
                (5, "33-007-1.3", "Betonacél szerelése B500B", 40.6, "t", 61400, "egyeztetni: Hrabovszki Tódor, +36 30 907 2214")): ws.append(list(sor))
    wb.save(cel)
    for k, e, sz in (("SZEMÉLY", "T8", "Vattamány Rudolf"), ("SZEMÉLY", "T9", "Kereki Ödön"), ("SZEMÉLY", "T10", "Hrabovszki Tódor"),
                     ("ELÉRHETŐSÉG", "TE1", "+36 30 907 2214")):
        _cimke(cimkek, dok, k, e, sz, "Excel-költségvetés: név a megjegyzés oszlopban")
    for sz in ("33-005-1.1", "Baumit MPA 35", "Porotherm 38", "C30/37", "B500B", "tervező jóváhagyásával", "2 rétegben", "28300"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "xlsx"})
    return fajlok

"""A második független átvizsgálás (2026. december) által talált hibák tesztesetei. Minden adat kitalált.
PDF hibás szövegréteggel kis kép mellett, illetve görbévé alakított (körvonalazott) betűkkel; Word legördülő
lista, űrlapmező, mezőkód és egyenlet; Excel űrlapcímke, terméklista „Név” fejléccel, táblázat alatti számok;
köznévi vezetéknevek ragozva és megszólítással."""
import os, re

from audit import ADATOK, SOROK
from rejtett import _cimke, _kep_szoveggel, _zip_atir


def _cimkek(cimkek, dok, hely):
    for k, e, sz in ADATOK: _cimke(cimkek, dok, k, e, sz, hely)


def mind4(ki, cimkek, betu):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("U", betu))
    fajlok = []
    # 1. a lap felső harmadában kép (a szöveg képként), fölötte hibás láthatatlan szövegréteg; alatta rendes szöveg
    dok = "25_pdf_reszkep_hibas_reteg"; cel = os.path.join(ki, "25_reszkep_hibas_reteg.pdf")
    from PIL import Image, ImageDraw, ImageFont
    kep = Image.new("RGB", (1654, 700), "white"); d = ImageDraw.Draw(kep); f = ImageFont.truetype(betu, 26)
    for i, s in enumerate(SOROK): d.text((30, 30 + i * 60), s, fill="black", font=f)
    c = canvas.Canvas(cel, pagesize=A4); c.drawImage(ImageReader(kep), 0, 842 - 252, 595, 252)
    t = c.beginText(); t.setTextRenderMode(3); t.setFont("Helvetica", 9)
    for i, s in enumerate(SOROK): t.setTextOrigin(11, 842 - (30 + i * 60 + 24) * 252 / 700); t.textOut(re.sub(r"\S", "x", s))
    c.drawText(t); c.setFont("U", 11)
    c.drawString(50, 300, "Az oldal alján rendes szöveg áll, amely semmilyen adatot nem tartalmaz, csak kitölti a lapot.")
    c.save()
    _cimkek(cimkek, dok, "PDF: kis kép hibás szövegréteggel (a lap kevesebb mint fele kép)")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 2. görbévé alakított betűk (nincs kép, nincs valódi szöveg), fölöttük hibás láthatatlan szövegréteg
    from fontTools.pens.reportLabPen import ReportLabPen
    from fontTools.ttLib import TTFont as FT
    from reportlab.graphics import renderPDF
    from reportlab.graphics.shapes import Drawing, Group, Path
    from reportlab.lib import colors
    ft = FT(betu); gs = ft.getGlyphSet(); cmap = ft.getBestCmap(); sk = 11 / ft["head"].unitsPerEm
    dok = "26_pdf_gorbe_betuk"; cel = os.path.join(ki, "26_gorbe_betuk.pdf")
    c = canvas.Canvas(cel, pagesize=A4)
    for i, s in enumerate(SOROK):
        x = 40
        for ch in s:
            g = gs[cmap.get(ord(ch), ".notdef")]; pen = ReportLabPen(gs, Path(fillColor=colors.black, strokeColor=None)); g.draw(pen)
            dr = Drawing(1, 1); grp = Group(pen.path); grp.transform = (sk, 0, 0, sk, 0, 0); dr.add(grp)
            renderPDF.draw(dr, c, x, 760 - i * 22); x += g.width * sk
    t = c.beginText(); t.setTextRenderMode(3); t.setFont("Helvetica", 11)
    for i, s in enumerate(SOROK): t.setTextOrigin(40, 760 - i * 22); t.textOut(re.sub(r"\S", "x", s))
    c.drawText(t); c.save()
    _cimkek(cimkek, dok, "PDF: görbévé alakított betűk hibás szövegréteggel")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 3. Word: legördülő lista elemei, régi űrlapmező adatai, mezőkódba és egyenletbe írt szöveg
    import docx
    dok = "27_word_mezok"; cel = os.path.join(ki, "27_mezok.docx")
    doc = docx.Document(); doc.add_paragraph("Feladatkiosztás"); doc.save(cel)
    r = lambda s: f'<w:r><w:t xml:space="preserve">{s}</w:t></w:r>'
    fc = lambda tip, belso="": f'<w:r><w:fldChar w:fldCharType="{tip}">{belso}</w:fldChar></w:r>'
    extra = (
        f'<w:p>{r("Felelős: ")}<w:sdt><w:sdtPr><w:alias w:val="Felelős"/><w:dropDownList>'
        '<w:listItem w:displayText="Bánlaki Ottó" w:value="banlaki.otto@pelda.example"/>'
        '<w:listItem w:displayText="Fenyvesi Ramóna" w:value="fenyvesi.ramona@pelda.example"/></w:dropDownList></w:sdtPr>'
        f'<w:sdtContent>{r("Bánlaki Ottó")}</w:sdtContent></w:sdt></w:p>'
        f'<w:p>{r("Űrlap: ")}' + fc("begin", '<w:ffData><w:name w:val="Szoveg1"/><w:enabled/>'
        '<w:helpText w:type="text" w:val="Kérdés esetén hívd Pásztélyi Gedeont: 06 30 229 6614"/>'
        '<w:statusText w:type="text" w:val="Pásztélyi Gedeon tölti ki"/><w:textInput><w:default w:val="Pásztélyi Gedeon"/></w:textInput></w:ffData>')
        + '<w:r><w:instrText xml:space="preserve"> FORMTEXT </w:instrText></w:r>' + fc("separate") + r("kitöltendő") + fc("end") + '</w:p>'
        f'<w:p>{r("Szerző: ")}' + fc("begin") + '<w:r><w:instrText xml:space="preserve"> QUOTE "Zsigrai Tivadar" </w:instrText></w:r>'
        + fc("separate") + r("(mező)") + fc("end") + '</w:p>'
        f'<w:p>{r("Képletben: ")}<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        '<m:r><m:t>Szentgyörgyvári Kolos</m:t></m:r></m:oMath></w:p>')
    _zip_atir(cel, {"word/document.xml": lambda x: x.replace("<w:sectPr", extra + "<w:sectPr", 1)})
    for k, e, sz, h in (("SZEMÉLY", "R1", "Bánlaki Ottó", "legördülő lista eleme"), ("SZEMÉLY", "R2", "Fenyvesi Ramóna", "legördülő lista eleme"),
                        ("ELÉRHETŐSÉG", "RE1", "banlaki.otto@pelda.example", "legördülő lista értéke"),
                        ("ELÉRHETŐSÉG", "RE2", "fenyvesi.ramona@pelda.example", "legördülő lista értéke"),
                        ("SZEMÉLY", "R3", "Pásztélyi Gedeon", "űrlapmező alapértéke és súgószövege"),
                        ("ELÉRHETŐSÉG", "RE3", "06 30 229 6614", "űrlapmező súgószövege"),
                        ("SZEMÉLY", "R4", "Zsigrai Tivadar", "mezőkódba írt szöveg"),
                        ("SZEMÉLY", "R5", "Szentgyörgyvári Kolos", "egyenletbe írt szöveg")):
        _cimke(cimkek, dok, k, e, sz, "Word: " + h)
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "docx"})
    # 4. Excel: terméklista „Név” és „Cím” fejléccel (marad), űrlapcímke mellett álló adat, táblázat alatti összegek (maradnak)
    import openpyxl
    dok = "28_excel_fejlecek"; cel = os.path.join(ki, "28_fejlecek.xlsx")
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Anyaglista"
    ws.append(["Név", "Megnevezés", "Cím", "Mennyiség"])
    for sor in (("Porotherm 30 N+F", "falazóelem", "Teherhordó falak", 1200), ("Baumit Klima vakolat", "vakolat", "Belső vakolás", 85),
                ("Rigips RB 12,5", "gipszkarton", "Álmennyezet", 640)): ws.append(list(sor))
    a = wb.create_sheet("Adatlap")
    for cim, ert in (("Név:", "Vizkeleti Ambrus"), ("Telefon:", "06 30 771 2093"), ("Munkakör:", "Darukezelő"), ("Megjegyzés:", "Próbaidős")): a.append([cim, ert])
    k = wb.create_sheet("Két tábla")
    k.append(["Név", "Tel.", "Adószám"]); k.append(["Halmágyi Etelka", "06 20 418 5567", 8398765432])
    for _ in range(5): k.append([])
    k.append(["Tétel", "Nettó", "Bruttó"]); k.append(["Zsaluzás", 1250000, 1587500]); k.append(["Betonozás", 2480000, 3149600])
    k.append(["Számla végösszege", 125000000, None])
    wb.save(cel)
    for k_, e, sz, h in (("SZEMÉLY", "R6", "Vizkeleti Ambrus", "űrlapcímke melletti név"), ("ELÉRHETŐSÉG", "RE4", "06 30 771 2093", "űrlapcímke melletti telefon"),
                         ("SZEMÉLY", "R7", "Halmágyi Etelka", "névoszlop"), ("ELÉRHETŐSÉG", "RE5", "06 20 418 5567", "telefonoszlop"),
                         ("AZONOSÍTÓ", "RI1", "8398765432", "számként tárolt adóazonosító")):
        _cimke(cimkek, dok, k_, e, sz, "Excel: " + h)
    for sz in ("Porotherm 30 N+F", "Baumit Klima vakolat", "Teherhordó falak", "Anyaglista", "Darukezelő", "Zsaluzás", "Betonozás", "125000000", "1250000"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "xlsx"})
    # 5. nyelvi esetek: köznévi vezetéknév ragozva, megszólítással; család (-ék); özvegy, ifjabb
    dok = "29_txt_nyelvi2"; cel = os.path.join(ki, "29_nyelvi_esetek2.txt")
    open(cel, "w", encoding="utf-8").write(
        "Jelen volt Fehér Hajnal és Kis Vendel. Hajnalnak péntekig kell jegyzőkönyvet küldenie. Hajnal öt órakor indul a betonozás.\n"
        "Nagy úr ismertette az ütemtervet. Nagy gondot okoz a daru késése. Az anyagot Lakatoséknál tároljuk.\n"
        "A levelet özv. Tar Benedekné kapta, Tarné jelezte a hibát. A számla összege 123456789 Ft volt.\n"
        "Lakatos szerkezetek: a korlátot Bíró úr rendelte meg.\n")
    for e, sz in (("R8", "Fehér Hajnal"), ("R9", "Kis Vendel"), ("R8", "Hajnalnak"), ("R10", "Nagy úr"), ("R11", "Lakatoséknál"),
                  ("R12", "Tar Benedekné"), ("R12", "Tarné"), ("R13", "Bíró úr")):
        cimkek.append({"dok": dok, "kategoria": "SZEMÉLY", "entitas": e, "szoveg": sz})
    for sz in ("Hajnal öt órakor", "Nagy gondot", "Lakatos szerkezetek", "123456789"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "txt"})
    return fajlok

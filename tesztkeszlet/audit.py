"""A független átvizsgálás (2026. december) által talált hibák tesztesetei. Minden adat kitalált.
Elforgatott és eltolt lapméretű PDF, képalapú PDF hibás szövegréteggel, Word tartalomvezérlő és mező,
Excel névoszlop / dátumcella / képletszöveg, UTF-16 szövegfájl, ragozási és továbbterjesztési esetek."""
import io, os, re

from rejtett import _cimke, _kep_szoveggel, _zip_atir

SOROK = ["ADÁSVÉTELI SZERZŐDÉS",
         "Eladó: Ördögh Jácint (an.: Pleskó Franciska), lakcíme: 5540 Szarvas, Vajda Péter utca 19.",
         "Vevő: Wágner Őzike, tel.: +36 66 441 902, e-mail: wagner.ozike@pelda.example",
         "A vételárat a Vevő az Eladó 11733003-20114558 számú számlájára utalja.",
         "Ördögh Jácintnak a birtokbaadáskor Wágner Őzikével közösen kell a mérőórákat leolvasnia."]
ADATOK = [("SZEMÉLY", "Q3", "Wágner Őzikével"), ("SZEMÉLY", "Q1", "Ördögh Jácint"), ("SZEMÉLY", "Q2", "Pleskó Franciska"), ("SZEMÉLY", "Q3", "Wágner Őzike"),
          ("ELÉRHETŐSÉG", "QE1", "+36 66 441 902"), ("ELÉRHETŐSÉG", "QE2", "wagner.ozike@pelda.example"),
          ("AZONOSÍTÓ", "QI1", "11733003-20114558"), ("CÍM", "QA1", "Vajda Péter utca 19")]


def _pdf(cel, betu, forgatas=0):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("U", betu))
    c = canvas.Canvas(cel, pagesize=A4); c.setFont("U", 10)
    if forgatas: c.setPageRotation(forgatas)
    for i, s in enumerate(SOROK): c.drawString(40, 780 - i * 18, s)
    c.save()


def _cimkek(cimkek, dok, hely):
    for k, e, sz in ADATOK: _cimke(cimkek, dok, k, e, sz, hely)


def mind3(ki, cimkek, betu):
    import pypdfium2 as pdfium
    fajlok = []
    # 1–2. elforgatott oldalak
    for fok in (90, 180):
        dok = f"18_pdf_forgatott_{fok}"; cel = os.path.join(ki, f"18_forgatott_{fok}.pdf")
        _pdf(cel, betu, fok); _cimkek(cimkek, dok, f"PDF: elforgatott oldal ({fok}°)")
        fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 3. eltolt lapméret (MediaBox nem a 0,0 pontból indul)
    dok = "19_pdf_eltolt_lap"; cel = os.path.join(ki, "19_eltolt_lap.pdf"); tmp = cel + ".tmp.pdf"
    _pdf(tmp, betu)
    d = pdfium.PdfDocument(tmp); d[0].set_mediabox(-80, -60, 515.28, 781.89); d.save(cel); d.close(); os.remove(tmp)
    _cimkek(cimkek, dok, "PDF: eltolt lapméret (MediaBox)")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 4. képalapú oldal hibás (láthatatlan) szövegréteggel
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    dok = "20_pdf_hibas_szovegreteg"; cel = os.path.join(ki, "20_hibas_szovegreteg.pdf"); tmp = cel + ".tmp.pdf"
    _pdf(tmp, betu)
    d = pdfium.PdfDocument(tmp); kep = d[0].render(scale=200 / 72).to_pil().convert("L"); d.close(); os.remove(tmp)
    c = canvas.Canvas(cel, pagesize=A4); c.drawImage(ImageReader(kep), 0, 0, width=A4[0], height=A4[1])
    t = c.beginText(40, 780); t.setTextRenderMode(3); t.setFont("Helvetica", 10)
    for s in SOROK: t.textLine(re.sub(r"\S", "x", s))
    c.drawText(t); c.save()
    _cimkek(cimkek, dok, "PDF: képalapú oldal hibás szövegréteggel")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 5. Word: tartalomvezérlő, egyszerű mező, smartTag; kép egy találatos bekezdésben
    import docx
    from docx.shared import Cm
    dok = "21_word_urlap"; cel = os.path.join(ki, "21_urlap.docx")
    doc = docx.Document(); doc.add_paragraph("Megbízási szerződés")
    p = doc.add_paragraph("Megbízó: Zombori Ignác ügyvezető. ")
    b = io.BytesIO(); _kep_szoveggel(["ábra"], betu, (200, 80)).save(b, "PNG"); b.seek(0)
    p.add_run().add_picture(b, width=Cm(3))
    doc.save(cel)
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    extra = ('<w:p><w:r><w:t xml:space="preserve">Kapcsolattartó: </w:t></w:r><w:sdt><w:sdtPr><w:tag w:val="kt"/></w:sdtPr>'
             '<w:sdtContent><w:r><w:t>Vízvári Emőke</w:t></w:r></w:sdtContent></w:sdt></w:p>'
             '<w:p><w:r><w:t xml:space="preserve">Szerző: </w:t></w:r><w:fldSimple w:instr=" AUTHOR "><w:r><w:t>Bencsik Nándor</w:t></w:r></w:fldSimple></w:p>'
             '<w:p><w:r><w:t xml:space="preserve">Tanú: </w:t></w:r><w:smartTag w:uri="urn:x" w:element="PersonName"><w:r><w:t>Gyarmati Lőrinc</w:t></w:r></w:smartTag></w:p>')
    _zip_atir(cel, {"word/document.xml": lambda x: x.replace("<w:sectPr", extra + "<w:sectPr", 1)})
    _cimke(cimkek, dok, "SZEMÉLY", "Q4", "Zombori Ignác", "Word: szöveg képet tartalmazó bekezdésben")
    _cimke(cimkek, dok, "SZEMÉLY", "Q5", "Vízvári Emőke", "Word: tartalomvezérlő szövege")
    _cimke(cimkek, dok, "SZEMÉLY", "Q6", "Bencsik Nándor", "Word: egyszerű mező szövege")
    _cimke(cimkek, dok, "SZEMÉLY", "Q7", "Gyarmati Lőrinc", "Word: smartTag szövege")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "docx", "kep_megmarad": True})
    # 6. Excel: névoszlopok, dátumcella, számként tárolt telefon, képletszöveg, fejléc nélküli névlista
    import openpyxl
    from datetime import date
    dok = "22_excel_berlista"; cel = os.path.join(ki, "22_berlista.xlsx")
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Bérlista"
    ws.append(["Vezetéknév", "Keresztnév", "Születési dátum", "Telefon", "Bruttó bér"])
    ws.append(["Őri", "Hajna", date(1984, 5, 17), 301234567, 612000])
    ws.append(["Pelyhe", "Zalán", date(1979, 11, 2), 205557788, 580000])
    ws.append(["Összesen", None, None, None, "=SUM(E2:E3)"])
    ws["G1"] = '="Készítette: "&"Lestyán Dénes"'
    l2 = wb.create_sheet("Lista")
    for n in ["Csorba Tihamér", "Rigó Boglárka", "Őri", "Bakos Levente", "Pelyhe"]: l2.append([n])
    wb.save(cel)
    for e, sz, h in (("Q8", "Őri", "Excel: névoszlop, egyszavas név"), ("Q9", "Pelyhe", "Excel: névoszlop, egyszavas név"),
                     ("Q8", "Hajna", "Excel: névoszlop, keresztnév"), ("Q10", "Lestyán Dénes", "Excel: képletbe írt szöveg"),
                     ("Q11", "Csorba Tihamér", "Excel: névlista fejléc nélkül")):
        _cimke(cimkek, dok, "SZEMÉLY", e, sz, h)
    _cimke(cimkek, dok, "AZONOSÍTÓ", "QI2", "30819", "Excel: dátumcella (születési dátum, sorszámként tárolva)")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "QE3", "301234567", "Excel: számként tárolt telefonszám")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "QE6", "205557788", "Excel: számként tárolt telefonszám")
    for e, sz in (("Q9", "Zalán"), ("Q23", "Rigó Boglárka"), ("Q24", "Bakos Levente")):
        _cimke(cimkek, dok, "SZEMÉLY", e, sz, "Excel: névoszlop / névlista")
    for sz in ("1984.05.17.", "1979.11.02."):
        _cimke(cimkek, dok, "AZONOSÍTÓ", "QI2", sz, "Excel: dátumcella (megjelenített alak)")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "xlsx"})
    # 7. UTF-16 szövegfájl
    dok = "23_txt_utf16"; cel = os.path.join(ki, "23_level_utf16.txt")
    open(cel, "w", encoding="utf-16").write("Tisztelt Kecskés Otília!\r\nKérjük, hívja Bódis Vencelt a +36 30 611 2040 számon.\r\n"
                                            "E-mail: otilia.kecskes@pelda.example\r\n")
    for k, e, sz in (("SZEMÉLY", "Q12", "Kecskés Otília"), ("SZEMÉLY", "Q13", "Bódis Vencelt"),
                     ("ELÉRHETŐSÉG", "QE4", "+36 30 611 2040"), ("ELÉRHETŐSÉG", "QE5", "otilia.kecskes@pelda.example")):
        _cimke(cimkek, dok, k, e, sz, "TXT: UTF-16 kódolás")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "txt"})
    # 8. nyelvi esetek: nem kitakarandó köznevek (a „MARAD” címke azt jelzi, hogy a szónak a kimenetben meg kell maradnia)
    dok = "24_txt_nyelvi"; cel = os.path.join(ki, "24_nyelvi_esetek.txt")
    open(cel, "w", encoding="utf-8").write(
        "Vas István művezető szerint a Vasbeton szerkezet kész. Lakatos Gergő felel a lakatosmunkákért.\n"
        "Tárgy: Lakatosmunkák és Asztalosmunkák ütemezése. Asztalos Kristóf jelen volt.\n"
        "Kis János és Nagy Ágnes jelen volt. Kis értékű tételek. Nagy örömmel fogadták.\n"
        "A kutya megharapta a postást, Postás Jánost. Szabó Kornél és Fazekas Gellért aláírta.\n"
        "Ungvári Benedeket kerestük. Benedek nem vette fel.\n")
    for e, sz in (("Q14", "Vas István"), ("Q15", "Lakatos Gergő"), ("Q16", "Asztalos Kristóf"), ("Q17", "Kis János"),
                  ("Q18", "Nagy Ágnes"), ("Q19", "Postás Jánost"), ("Q20", "Szabó Kornél"), ("Q21", "Fazekas Gellért"),
                  ("Q22", "Ungvári Benedeket"), ("Q22", "Benedek")):
        cimkek.append({"dok": dok, "kategoria": "SZEMÉLY", "entitas": e, "szoveg": sz})
    for sz in ("Vasbeton", "Lakatosmunkák", "Asztalosmunkák", "Kis értékű", "Nagy örömmel"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "txt"})
    return fajlok

"""Rejtett adatokat tartalmazó tesztfájlok: metaadat, megjegyzés, követett változás, lábjegyzet,
szövegdoboz, előnézeti kép, EXIF, rejtett munkalap stb. Minden adat kitalált.

A címkék "hely" mezője mondja meg, hol van az adat; a mérés ezeket külön összesíti.
"""
import io, os, re, shutil, zipfile
from datetime import datetime

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _cimke(cimkek, dok, kat, ent, szoveg, hely):
    cimkek.append({"dok": dok, "kategoria": kat, "entitas": ent, "szoveg": szoveg, "hely": hely})


def _kep_szoveggel(sorok, betu, meret=(900, 300)):
    from PIL import Image, ImageDraw, ImageFont
    k = Image.new("RGB", meret, "white"); d = ImageDraw.Draw(k)
    f = ImageFont.truetype(betu, 34)
    for i, s in enumerate(sorok): d.text((30, 30 + i * 60), s, fill="black", font=f)
    return k


def _exif(artist, leiras):
    """EXIF: szerző, leírás, eszköz, sorozatszám, dátum, GPS."""
    from PIL import Image
    e = Image.Exif()
    e[0x013B] = artist                 # Artist
    e[0x010E] = leiras                 # ImageDescription
    e[0x010F] = "Példa Kamera Zrt."    # Make
    e[0x0110] = "PK-100"               # Model
    e[0x8298] = artist                 # Copyright
    e[0x0132] = "2026:03:14 09:12:00"  # DateTime
    ifd = e.get_ifd(0x8769); ifd[0xA431] = "SN-4417-0099"   # BodySerialNumber
    gps = e.get_ifd(0x8825)
    gps.update({1: "N", 2: (47.0, 51.0, 30.0), 3: "E", 4: (21.0, 25.0, 12.0)})
    return e


def _zip_atir(ut, cserek, uj=None):
    """OOXML-csomag részeinek cseréje/hozzáadása: cserek = {rész: függvény(szöveg)->szöveg}, uj = {rész: bájtok}."""
    tmp = ut + ".tmp"
    with zipfile.ZipFile(ut) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            b = zi.read(it.filename)
            if it.filename in cserek:
                b = cserek[it.filename](b.decode("utf-8")).encode("utf-8")
            if uj and it.filename in uj:
                b = uj.pop(it.filename)
            zo.writestr(it, b)
        for n, b in (uj or {}).items(): zo.writestr(n, b)
    os.replace(tmp, ut)


# ---------------------------------------------------------------- Word
def word(cel, cimkek, betu):
    import docx
    from docx.shared import Cm
    dok = "08_word_rejtett"
    doc = docx.Document()
    doc.add_paragraph("Ajánlatkérés – belső egyeztetés")
    p = doc.add_paragraph("A műszaki tartalmat a mellékelt fotó alapján egyeztettük.")
    # megjegyzés
    doc.add_comment(p.runs[0], text="Molnár Gábor szerint ez így drága lesz.", author="Horváth-Nagy Réka", initials="HNR")
    _cimke(cimkek, dok, "SZEMÉLY", "P3", "Molnár Gábor", "Word: megjegyzés szövege")
    _cimke(cimkek, dok, "SZEMÉLY", "P5", "Horváth-Nagy Réka", "Word: megjegyzés szerzője")
    # rejtett formázású szöveg
    r = doc.add_paragraph("Megjegyzés: ").add_run("Kiss Éva visszahívást kér.")
    r.font.hidden = True
    _cimke(cimkek, dok, "SZEMÉLY", "P13", "Kiss Éva", "Word: rejtett formázású szöveg")
    # kép EXIF-fel
    kep = _kep_szoveggel(["Helyszíni fotó"], betu, (400, 200))
    bio = io.BytesIO(); kep.save(bio, "JPEG", exif=_exif("Lakatos Zoltán", "Hajdúnánás, 2215/4 hrsz."))
    bio.seek(0); doc.add_picture(bio, width=Cm(6))
    _cimke(cimkek, dok, "SZEMÉLY", "P11", "Lakatos Zoltán", "Word: beágyazott kép EXIF-adata")
    _cimke(cimkek, dok, "AZONOSÍTÓ", "X1", "SN-4417-0099", "Word: beágyazott kép EXIF (sorozatszám)")
    # tulajdonságok
    cp = doc.core_properties
    cp.author = "Varga Bence"; cp.last_modified_by = "Fekete Lilla"; cp.title = "Kovács Péter ajánlata"
    cp.comments = "Egyeztetve: Szabó Anna"; cp.keywords = "Omega Ingatlan Kft."
    cp.created = datetime(2026, 3, 14, 9, 0, 0)
    _cimke(cimkek, dok, "SZEMÉLY", "P8", "Varga Bence", "Word: szerző (tulajdonság)")
    _cimke(cimkek, dok, "SZEMÉLY", "P7", "Fekete Lilla", "Word: utolsó módosító (tulajdonság)")
    _cimke(cimkek, dok, "SZEMÉLY", "P2", "Kovács Péter", "Word: cím (tulajdonság)")
    doc.save(cel)

    # XML-szintű kiegészítések
    alap_szoveg = ('<w:p><w:ins w:id="901" w:author="Kovács Péter" w:date="2026-03-14T09:00:00Z"><w:r>'
                   '<w:t xml:space="preserve">Beszúrva: Takács Eszter jóváhagyta.</w:t></w:r></w:ins>'
                   '<w:del w:id="902" w:author="Kovács Péter" w:date="2026-03-14T09:00:00Z"><w:r>'
                   '<w:delText xml:space="preserve">Törölve: Varga Bence telefonja 06 30 222 3344.</w:delText></w:r></w:del></w:p>'
                   '<w:p><w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml" style="width:200pt;height:40pt">'
                   '<v:textbox><w:txbxContent><w:p><w:r><w:t>Szövegdoboz: Fekete Lilla ellenőrizte.</w:t></w:r></w:p>'
                   '</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>'
                   '<w:p><w:r><w:t xml:space="preserve">Lásd a lábjegyzetet</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
                   '<w:footnoteReference w:id="1"/></w:r><w:r><w:t xml:space="preserve">, illetve </w:t></w:r>'
                   '<w:hyperlink r:id="rIdMail"><w:r><w:t>írjon nekünk</w:t></w:r></w:hyperlink>'
                   '<w:r><w:t xml:space="preserve">. </w:t></w:r>'
                   '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> HYPERLINK "mailto:varga.bence88@pelda.hu" </w:instrText></w:r>'
                   '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>kapcsolat</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    _cimke(cimkek, dok, "SZEMÉLY", "P4", "Takács Eszter", "Word: követett változás (beszúrt)")
    _cimke(cimkek, dok, "SZEMÉLY", "P8", "Varga Bence", "Word: követett változás (törölt)")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E9", "06 30 222 3344", "Word: követett változás (törölt)")
    _cimke(cimkek, dok, "SZEMÉLY", "P2", "Kovács Péter", "Word: követett változás szerzője")
    _cimke(cimkek, dok, "SZEMÉLY", "P7", "Fekete Lilla", "Word: szövegdoboz")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E13", "lakatos.zoltan@omega-ingatlan.hu", "Word: hivatkozás címe (mailto)")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E10", "varga.bence88@pelda.hu", "Word: mezőkód")
    labjegyzet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  f'<w:footnotes xmlns:w="{W}">'
                  '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
                  '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
                  '<w:footnote w:id="1"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> Balogh Henrietta közlése alapján.</w:t></w:r></w:p></w:footnote>'
                  '</w:footnotes>')
    _cimke(cimkek, dok, "SZEMÉLY", "P12", "Balogh Henrietta", "Word: lábjegyzet")
    emberek = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<w15:people xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml">'
               '<w15:person w15:author="Horváth-Nagy Réka"><w15:presenceInfo w15:providerId="AD" '
               'w15:userId="reka.hn@gammagepeszet.hu"/></w15:person></w15:people>')
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E8", "reka.hn@gammagepeszet.hu", "Word: szerzők listája (people.xml)")
    egyedi = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
              'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
              '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" name="Ügyfél"><vt:lpwstr>Omega Ingatlan Kft.</vt:lpwstr></property>'
              '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="3" name="Kapcsolattartó"><vt:lpwstr>Lakatos Zoltán</vt:lpwstr></property>'
              '</Properties>')
    _cimke(cimkek, dok, "CÉG", "C6", "Omega Ingatlan Kft.", "Word: egyedi tulajdonság")
    _cimke(cimkek, dok, "SZEMÉLY", "P11", "Lakatos Zoltán", "Word: egyedi tulajdonság")
    _cimke(cimkek, dok, "CÉG", "C1", "Alfa Építő Kft.", "Word: cég (app.xml)")
    _cimke(cimkek, dok, "SZEMÉLY", "P1", "Szabó Anna", "Word: felettes (app.xml)")
    _cimke(cimkek, dok, "SZEMÉLY", "P2", "Kovacs_Peter", "Word: sablon útvonala (settings)")
    _cimke(cimkek, dok, "CÉG", "C6", "Omega Ingatlan", "Word: dokumentumváltozó (settings)")
    elonezet = io.BytesIO(); _kep_szoveggel(["Balogh Henrietta", "+36 52 123 456"], betu).save(elonezet, "JPEG")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E12", "+36 52 123 456", "Word: előnézeti kép (thumbnail)")

    def dokumentum(x):
        x = x.replace("<w:body>", "<w:body>" + alap_szoveg, 1)
        if "xmlns:r=" not in x[:2000]:
            x = x.replace("<w:document ", '<w:document xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ', 1)
        return x

    def doc_rels(x):
        return x.replace("</Relationships>",
                         '<Relationship Id="rIdMail" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                         'Target="mailto:lakatos.zoltan@omega-ingatlan.hu" TargetMode="External"/>'
                         '<Relationship Id="rIdFn" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>'
                         '<Relationship Id="rIdPpl" Type="http://schemas.microsoft.com/office/2011/relationships/people" Target="people.xml"/>'
                         "</Relationships>")

    def gyoker_rels(x):
        return x.replace("</Relationships>",
                         '<Relationship Id="rIdCust" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/>'
                         "</Relationships>")

    def tipusok(x):
        return x.replace("</Types>",
                         '<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
                         '<Override PartName="/word/people.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.people+xml"/>'
                         '<Override PartName="/docProps/custom.xml" ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml"/>'
                         "</Types>")

    def app(x):
        x = re.sub(r"<Template>.*?</Template>", "<Template>Alfa_levelsablon.dotx</Template>", x)
        return x.replace("</Properties>", "<Company>Alfa Építő Kft.</Company><Manager>Szabó Anna</Manager></Properties>")

    def beallitas(x):
        x = re.sub(r"(<w:settings[^>]*>)", r'\1<w:attachedTemplate r:id="rIdTpl"/>', x, count=1)
        if "xmlns:r=" not in x[:3000]:
            x = x.replace("<w:settings ", '<w:settings xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ', 1)
        return x.replace("</w:settings>", '<w:docVars><w:docVar w:name="Ugyfel" w:val="Omega Ingatlan"/></w:docVars></w:settings>')

    with zipfile.ZipFile(cel) as z: nevek = set(z.namelist())
    beall_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                  '<Relationship Id="rIdTpl" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" '
                  'Target="file:///\\\\alfa-srv\\sablonok\\Kovacs_Peter\\level.dotx" TargetMode="External"/></Relationships>')
    uj = {"word/footnotes.xml": labjegyzet.encode(), "word/people.xml": emberek.encode(),
          "docProps/custom.xml": egyedi.encode(), "docProps/thumbnail.jpeg": elonezet.getvalue()}
    if "word/_rels/settings.xml.rels" not in nevek: uj["word/_rels/settings.xml.rels"] = beall_rels.encode()
    _zip_atir(cel, {"word/document.xml": dokumentum, "word/_rels/document.xml.rels": doc_rels,
                    "_rels/.rels": gyoker_rels, "[Content_Types].xml": tipusok, "docProps/app.xml": app,
                    "word/settings.xml": beallitas}, uj)
    # a fájlnévben is név van
    _cimke(cimkek, dok, "SZEMÉLY", "P8", "Varga Bence", "fájlnév")
    return {"dok": dok, "fajl": os.path.basename(cel), "tipus": "docx"}


# ---------------------------------------------------------------- Excel
def excel(cel, cimkek):
    import openpyxl
    from openpyxl.comments import Comment
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation
    dok = "09_excel_rejtett"
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Összesítő"
    ws.append(["Tétel", "Összeg (Ft)", "Alvállalkozó"])
    ws.append(["Gépészet", 12500000, ""])
    ws["A2"].comment = Comment("Molnár Gábor szerint drága.", "Horváth-Nagy Réka")
    _cimke(cimkek, dok, "SZEMÉLY", "P3", "Molnár Gábor", "Excel: cellamegjegyzés szövege")
    _cimke(cimkek, dok, "SZEMÉLY", "P5", "Horváth-Nagy Réka", "Excel: cellamegjegyzés szerzője")
    dv = DataValidation(type="list", formula1='"Gamma Gépészet Bt.,Epszilon Acél Kft."')
    ws.add_data_validation(dv); dv.add("C2")
    _cimke(cimkek, dok, "CÉG", "C3", "Gamma Gépészet Bt.", "Excel: legördülő lista eleme")
    _cimke(cimkek, dok, "CÉG", "C5", "Epszilon Acél Kft.", "Excel: legördülő lista eleme")
    ws.oddHeader.center.text = "Omega Ingatlan Kft. – bizalmas"
    _cimke(cimkek, dok, "CÉG", "C6", "Omega Ingatlan Kft.", "Excel: élőfej")
    rejt = wb.create_sheet("Belső"); rejt.sheet_state = "hidden"
    rejt.append(["Kapcsolattartó", "Balogh Henrietta"])
    _cimke(cimkek, dok, "SZEMÉLY", "P12", "Balogh Henrietta", "Excel: rejtett munkalap")
    nr = wb.create_sheet("Jóváhagyás"); nr.sheet_state = "veryHidden"
    nr.append(["Jóváhagyta", "Fekete Lilla"])
    _cimke(cimkek, dok, "SZEMÉLY", "P7", "Fekete Lilla", "Excel: nagyon rejtett munkalap")
    ws.row_dimensions[5].hidden = True
    ws["A5"] = "Kiss Éva"
    _cimke(cimkek, dok, "SZEMÉLY", "P13", "Kiss Éva", "Excel: rejtett sor")
    ws["B7"] = "Takács Eszter"; ws["B7"].number_format = ";;;"
    _cimke(cimkek, dok, "SZEMÉLY", "P4", "Takács Eszter", "Excel: láthatatlan formátumú cella")
    wb.defined_names["Kovacs_Peter_keret"] = DefinedName("Kovacs_Peter_keret", attr_text="'Összesítő'!$B$2")
    ws["D2"] = "=Kovacs_Peter_keret*1.27"
    _cimke(cimkek, dok, "SZEMÉLY", "P2", "Kovacs_Peter", "Excel: definiált név")
    wb.properties.creator = "Varga Bence"; wb.properties.title = "Szabó Anna költségkerete"
    _cimke(cimkek, dok, "SZEMÉLY", "P8", "Varga Bence", "Excel: szerző (tulajdonság)")
    _cimke(cimkek, dok, "SZEMÉLY", "P1", "Szabó Anna", "Excel: cím (tulajdonság)")
    wb.save(cel)
    _zip_atir(cel, {"docProps/app.xml": lambda x: x.replace("</Properties>", "<Company>Alfa Építő Kft.</Company></Properties>")})
    _cimke(cimkek, dok, "CÉG", "C1", "Alfa Építő Kft.", "Excel: cég (app.xml)")
    _cimke(cimkek, dok, "CÉG", "C6", "Omega", "fájlnév")
    return {"dok": dok, "fajl": os.path.basename(cel), "tipus": "xlsx"}


# ---------------------------------------------------------------- PDF
def pdf(cel, cimkek, betu):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    dok = "10_pdf_rejtett"
    pdfmetrics.registerFont(TTFont("U", betu))
    c = canvas.Canvas(cel, pagesize=A4)
    c.setAuthor("Lakatos Zoltán"); c.setTitle("Omega Ingatlan – Balogh Henrietta levele")
    c.setSubject("Kovács Péter részére"); c.setKeywords("Hajdúnánás 2215/4 hrsz.")
    _cimke(cimkek, dok, "SZEMÉLY", "P11", "Lakatos Zoltán", "PDF: szerző (metaadat)")
    _cimke(cimkek, dok, "SZEMÉLY", "P12", "Balogh Henrietta", "PDF: cím (metaadat)")
    _cimke(cimkek, dok, "SZEMÉLY", "P2", "Kovács Péter", "PDF: tárgy (metaadat)")
    c.setFont("U", 11)
    c.drawString(50, 780, "Tájékoztató a hiánypótlásról.")
    c.drawString(50, 760, "A kért dokumentumokat a jövő héten küldjük.")
    c.setFillColorRGB(1, 1, 1)
    c.drawString(50, 740, "Rejtett megjegyzés: Fehér Ernő nem értett egyet.")
    _cimke(cimkek, dok, "SZEMÉLY", "P14", "Fehér Ernő", "PDF: fehér betűs szöveg")
    c.setFillColorRGB(0, 0, 0)
    c.textAnnotation("Kiss Éva hívja vissza a +36 20 333 4455 számon.", Rect=(50, 700, 80, 730), relative=0)
    _cimke(cimkek, dok, "SZEMÉLY", "P13", "Kiss Éva", "PDF: megjegyzés (annotáció)")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E14", "+36 20 333 4455", "PDF: megjegyzés (annotáció)")
    c.save()
    _cimke(cimkek, dok, "SZEMÉLY", "P12", "Balogh Henrietta", "fájlnév")
    return {"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"}


# ---------------------------------------------------------------- kép
def kep(cel, cimkek, betu):
    dok = "11_kep_rejtett"
    k = _kep_szoveggel(["Átvette: Fekete Lilla", "tel.: +36 30 444 2211", "Hajdúnánás, 2215/4 hrsz."], betu, (1000, 260))
    k.save(cel, "JPEG", quality=95, exif=_exif("Fekete Lilla", "Lakatos Zoltán fotója"))
    _cimke(cimkek, dok, "SZEMÉLY", "P7", "Fekete Lilla", "Kép: látható szöveg")
    _cimke(cimkek, dok, "ELÉRHETŐSÉG", "E7", "+36 30 444 2211", "Kép: látható szöveg")
    _cimke(cimkek, dok, "CÍM", "A3", "Hajdúnánás, 2215/4 hrsz.", "Kép: látható szöveg")
    _cimke(cimkek, dok, "SZEMÉLY", "P11", "Lakatos Zoltán", "Kép: EXIF leírás")
    _cimke(cimkek, dok, "AZONOSÍTÓ", "X1", "SN-4417-0099", "Kép: EXIF sorozatszám")
    _cimke(cimkek, dok, "CÍM", "G1", "47/1 51/1 30/1", "Kép: EXIF GPS-koordináta")
    _cimke(cimkek, dok, "SZEMÉLY", "P7", "Fekete Lilla", "fájlnév")
    return {"dok": dok, "fajl": os.path.basename(cel), "tipus": "kep"}


def mind(ki, cimkek, betu):
    return [word(os.path.join(ki, "08_ajanlat_Varga_Bence.docx"), cimkek, betu),
            excel(os.path.join(ki, "09_Omega_koltsegkeret.xlsx"), cimkek),
            pdf(os.path.join(ki, "10_level_Balogh_Henrietta.pdf"), cimkek, betu),
            kep(os.path.join(ki, "11_helyszin_Fekete_Lilla.jpg"), cimkek, betu)]

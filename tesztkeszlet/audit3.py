"""A harmadik független átvizsgálás (2026. december) által talált hibák tesztesetei. Minden adat kitalált.
Fejjel lefelé és ferdén szkennelt oldal, szöveges oldalba ferdén illesztett kép; szerződés iratszámmal, a cég
rövid nevével, szakmaszó-vezetéknévvel, gyártónevekkel; költségvetés Excelben."""
import os

from audit import ADATOK, SOROK
from rejtett import _cimke


def _cimkek(cimkek, dok, hely):
    for k, e, sz in ADATOK: _cimke(cimkek, dok, k, e, sz, hely)


def _lapkep(betu, meret=(1654, 2339)):
    from PIL import Image, ImageDraw, ImageFont
    kep = Image.new("RGB", meret, "white"); d = ImageDraw.Draw(kep); f = ImageFont.truetype(betu, 30)
    for i, s in enumerate(SOROK): d.text((120, 200 + i * 70), s, fill="black", font=f)
    d.text((120, 200 + len(SOROK) * 70 + 60), "A felek a szerződést elolvasás és értelmezés után, mint akaratukkal", fill="black", font=f)
    d.text((120, 200 + len(SOROK) * 70 + 130), "mindenben megegyezőt, jóváhagyólag írták alá.", fill="black", font=f)
    return kep


def mind5(ki, cimkek, betu):
    from PIL import Image
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    pdfmetrics.registerFont(TTFont("U", betu))
    fajlok = []
    # 1–2. fejjel lefelé, illetve 3 fokkal ferdén szkennelt oldal (szövegréteg nélkül)
    for dok, nev, kep, hely in (
            ("30_pdf_szkennelt_180", "30_szkennelt_fejjel_lefele.pdf", _lapkep(betu).rotate(180), "PDF: fejjel lefelé szkennelt oldal"),
            ("31_pdf_szkennelt_ferde", "31_szkennelt_ferde.pdf", _lapkep(betu).rotate(3, resample=Image.BICUBIC, fillcolor="white"), "PDF: 3 fokkal ferdén szkennelt oldal")):
        cel = os.path.join(ki, nev)
        c = canvas.Canvas(cel, pagesize=A4); c.drawImage(ImageReader(kep.convert("L")), 0, 0, width=A4[0], height=A4[1]); c.save()
        _cimkek(cimkek, dok, hely)
        fajlok.append({"dok": dok, "fajl": nev, "tipus": "pdf"})
    # 3. szöveges oldalba 7 fokkal döntve beillesztett kép
    dok = "32_pdf_dolt_kep"; cel = os.path.join(ki, "32_dolt_kep.pdf")
    kep = _lapkep(betu, (1654, 760)).rotate(7, resample=Image.BICUBIC, fillcolor="white", expand=True)
    c = canvas.Canvas(cel, pagesize=A4); c.setFont("U", 11)
    c.drawString(50, 790, "Mellékeljük a beszkennelt igazolást. Az alábbi kép a papíralapú eredetiről készült.")
    c.drawImage(ImageReader(kep), 40, 380, width=515, height=515 * kep.height / kep.width)
    c.drawString(50, 340, "A fenti igazolás a szerződés elválaszthatatlan részét képezi.")
    c.save()
    _cimkek(cimkek, dok, "PDF: szöveges oldalba döntve beillesztett kép")
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "pdf"})
    # 4. szerződés: iratszám több helyen, cég rövid neve, szakmaszó-vezetéknév, megmaradó szakmai kifejezések
    dok = "33_txt_szerzodes"; cel = os.path.join(ki, "33_szerzodes.txt")
    open(cel, "w", encoding="utf-8").write(
        "VÁLLALKOZÁSI SZERZŐDÉS\nSzerződésszám: KSZ-2026/0584\n\n"
        "amely létrejött egyrészről a Borókás Generál Zrt. (székhely: 3525 Miskolc, Hunyadi utca 44.; adószám: 25917346-2-05), "
        "mint megrendelő (a továbbiakban: Megrendelő), másrészről a Cserhát Építő Kft. (képviseli: Lakatos Vendel ügyvezető), "
        "mint vállalkozó (a továbbiakban: Vállalkozó) között.\n\n"
        "1. A Borókás a Munkaterületet 2026. március 2-án adja át. A vasbeton szerkezetek C25/30-XC1-16-F3 betonból, az "
        "MSZ EN 13670 szabvány szerint készülnek, a falazat Porotherm 30 Klíma téglából, Baumit vakolattal, az S-12 tervlap szerint.\n"
        "2. A Lakatos munkák és az Ács munkák ütemezése változatlan. Lakatos úr távollétében Ács Boglárka jár el; Ácsnak "
        "bejegyzési joga van az építési naplóba. A kőműves szakmunkákat a Cserhát végzi.\n"
        "3. A KSZ-2026/0584 számú szerződés szerinti részszámlát a Megrendelő befogadta. Ajánlatszám: RA-2026/0331, "
        "kamarai szám: MMK 09-1234.\n")
    for k, e, sz in (("CÉG", "S1", "Borókás Generál Zrt"), ("CÉG", "S1", "Borókás"), ("CÉG", "S2", "Cserhát Építő Kft"), ("CÉG", "S2", "Cserhát"),
                     ("SZEMÉLY", "S3", "Lakatos Vendel"), ("SZEMÉLY", "S3", "Lakatos úr"), ("SZEMÉLY", "S4", "Ács Boglárka"), ("SZEMÉLY", "S4", "Ácsnak"),
                     ("AZONOSÍTÓ", "SI1", "KSZ-2026/0584"), ("AZONOSÍTÓ", "SI2", "25917346-2-05"), ("AZONOSÍTÓ", "SI3", "RA-2026/0331"),
                     ("AZONOSÍTÓ", "SI4", "MMK 09-1234"), ("CÍM", "SA1", "Hunyadi utca 44")):
        cimkek.append({"dok": dok, "kategoria": k, "entitas": e, "szoveg": sz})
    for sz in ("C25/30-XC1-16-F3", "MSZ EN 13670", "Porotherm 30 Klíma", "Baumit", "S-12", "Lakatos munkák", "Ács munkák",
               "kőműves szakmunkákat", "Megrendelő", "Vállalkozó", "Munkaterületet"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "txt"})
    # 5. költségvetés: fejlécszavak, gyártónevek, nagy összegek és tételszámok megmaradnak; az ajánlatszám eltűnik
    import openpyxl
    dok = "34_excel_koltsegvetes"; cel = os.path.join(ki, "34_koltsegvetes.xlsx")
    wb = openpyxl.Workbook(); f = wb.active; f.title = "Fedlap"
    for sor in (["ÁRAZOTT KÖLTSÉGVETÉS"], ["Ajánlat száma:", "TE-AJ-2026/233"], ["Ajánlattevő:", "Cserhát Építő Kft."],
                ["Készítette:", "Uzonyi Kristóf"], ["Telefon:", "+36 46 512 884"]): f.append(sor)
    o = wb.create_sheet("Összesítő")
    o.append(["Munkanem", "Anyag (Ft)", "Díj (Ft)", "Összesen (Ft)"]); o.append(["Építőmester", 268400000, 144250000, "=B2+C2"])
    o.append(["Acélszerkezet", 41150000, 18900000, "=B3+C3"]); o.append(["Mindösszesen nettó", "=SUM(B2:B3)", "=SUM(C2:C3)", 412650000])
    t = wb.create_sheet("Építőmester")
    t.append(["Ssz.", "Tételszám", "Megnevezés", "Me.", "Mennyiség", "Anyag egységár", "Díj egységár"])
    for sor in ((1, "15-001-1.1", "Zsaluzás sávalapokhoz, fa zsaluzattal", "m2", 186.5, 3200, 4100),
                (2, "23-003-1.2.1", "Monolit Vasbeton Födém C25/30 betonból", "m3", 142, 38500, 14200),
                (3, "33-001-1.1.1", "Teherhordó falazat Porotherm 30 Klíma téglából", "m2", 1240, 9800, 5600),
                (4, "33-011-2.4", "Válaszfal Ytong Pve 10 elemből, Xella ragasztóval", "m2", 860, 6400, 4300),
                (5, "36-002-1.1", "Belső vakolat Baumit MPI 25 gépi vakolattal", "m2", 5200, 1150, 2250)): t.append(list(sor))
    wb.save(cel)
    for k, e, sz, h in (("AZONOSÍTÓ", "SI5", "TE-AJ-2026/233", "ajánlatszám címke melletti cellában"), ("CÉG", "S2", "Cserhát Építő Kft", "cégnév"),
                        ("SZEMÉLY", "S5", "Uzonyi Kristóf", "név"), ("ELÉRHETŐSÉG", "SE1", "+36 46 512 884", "telefon")):
        _cimke(cimkek, dok, k, e, sz, "Excel-költségvetés: " + h)
    for sz in ("Munkanem", "Anyag (Ft)", "Díj (Ft)", "Acélszerkezet", "268400000", "41150000", "412650000", "23-003-1.2.1", "Monolit Vasbeton Födém",
               "Porotherm 30 Klíma", "Ytong Pve 10", "Xella", "Baumit MPI 25", "Zsaluzás", "Építőmester"):
        cimkek.append({"dok": dok, "kategoria": "MARAD", "entitas": "-", "szoveg": sz, "marad": True})
    fajlok.append({"dok": dok, "fajl": os.path.basename(cel), "tipus": "xlsx"})
    return fajlok

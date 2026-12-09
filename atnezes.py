"""Átnézés: az eredeti és a kitakart dokumentum egymás mellé állítása a felületen.
Szöveges formátumnál (Word, Excel, TXT/CSV) bekezdésenként / celláként párosít, és szavanként jelöli, mi változott;
PDF-nél és képnél oldalképeket ad. Minden a gépen marad; az eredeti az átnézés végéig az ideiglenes mappában van."""
import difflib, io, re, zipfile

from lxml import etree

import dokumentumok as D

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_SOR = 6000
SZOVEGES = (".docx", ".xlsx", ".xlsm", ".txt", ".md", ".csv")


def _docx_bekezdesek(ut):
    with zipfile.ZipFile(ut) as z:
        gyoker = etree.fromstring(z.read("word/document.xml"))
    ki = []
    for p in gyoker.iter(W + "p"):
        r = []
        for e in p.iter():
            if e.tag == W + "t": r.append(e.text or "")
            elif e.tag == W + "tab": r.append("\t")
            elif e.tag in (W + "br", W + "cr"): r.append(" ")
        ki.append(("", "".join(r)))
    return ki


def _xlsx_cellak(ut):
    import openpyxl
    from openpyxl.utils import get_column_letter
    wb = openpyxl.load_workbook(ut, read_only=True, data_only=False)
    ki = {}
    try:
        for si, ws in enumerate(wb.worksheets):
            for ri, sor in enumerate(ws.iter_rows(values_only=True), 1):
                for ci, v in enumerate(sor, 1):
                    if v is None or (isinstance(v, str) and not v.strip()): continue
                    ki[(si, ri, ci)] = (f"{si + 1}. lap {get_column_letter(ci)}{ri}", str(v))
                if len(ki) > 60000: break
    finally:
        wb.close()
    return ki


def _szegmensek(a, b):
    """Szavankénti különbség: mindkét oldalra [[szöveg, változott], …]."""
    ta, tb = re.findall(r"\s+|\S+", a), re.findall(r"\s+|\S+", b)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    sa, sb = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        x, y = "".join(ta[i1:i2]), "".join(tb[j1:j2])
        if op == "equal":
            sa.append([x, 0]); sb.append([y, 0])
        else:
            if x: sa.append([x, 1])
            if y: sb.append([y, 1])
    return sa, sb


def _sor(hely, a, b):
    sa, sb = _szegmensek(a, b)
    return {"h": hely, "a": sa, "b": sb, "v": a != b}


def szoveg_parok(eredeti, kimenet, kit):
    """[{h, a, b, v}] – az eredeti és a kimenet megfelelő bekezdése / cellája. (sorok, figyelmeztetés)"""
    if kit == ".docx":
        pa, pb = _docx_bekezdesek(eredeti), _docx_bekezdesek(kimenet)
        fig = "" if len(pa) == len(pb) else "A két dokumentum bekezdésszáma eltér, a párosítás hozzávetőleges."
        sorok = [_sor(f"{i + 1}.", x[1], y[1]) for i, (x, y) in enumerate(zip(pa, pb)) if x[1].strip() or y[1].strip()]
    elif kit in (".xlsx", ".xlsm"):
        ea, kb = _xlsx_cellak(eredeti), _xlsx_cellak(kimenet)
        fig = ""
        sorok = [_sor(h, v, kb.get(k, (h, ""))[1]) for k, (h, v) in ea.items()]
    else:
        ta = D.szoveg_olvas(eredeti)[0].splitlines(); tb = D.szoveg_olvas(kimenet)[0].splitlines()
        fig = "" if len(ta) == len(tb) else "A sorok száma eltér, a párosítás hozzávetőleges."
        sorok = [_sor(f"{i + 1}.", x, y) for i, (x, y) in enumerate(zip(ta, tb)) if x.strip() or y.strip()]
    if len(sorok) > MAX_SOR:
        fig = (fig + " " if fig else "") + f"Csak az első {MAX_SOR} sor látszik."
        sorok = sorok[:MAX_SOR]
    return sorok, fig


def oldalszam(ut, kit):
    if kit == ".pdf":
        import pypdfium2 as pdfium
        p = pdfium.PdfDocument(ut)
        try: return len(p)
        finally: p.close()
    return 1


def oldal_png(ut, n, kit, szelesseg=900):
    from PIL import Image
    if kit == ".pdf":
        import pypdfium2 as pdfium
        p = pdfium.PdfDocument(ut)
        try:
            lap = p[n]; sz = max(lap.get_size()[0], 1)
            kep = lap.render(scale=szelesseg / sz).to_pil().convert("RGB")
        finally: p.close()
    else:
        kep = Image.open(ut)
        try: kep.seek(n)
        except EOFError: pass
        kep = kep.convert("RGB")
        if kep.width > szelesseg: kep = kep.resize((szelesseg, int(kep.height * szelesseg / kep.width)))
    b = io.BytesIO(); kep.save(b, "PNG"); return b.getvalue()

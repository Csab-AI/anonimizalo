"""Fájltípusonkénti kezelés: szöveg kinyerése szegmensekre, majd a kitakarás visszaírása."""
import html, io, os, re, shutil, subprocess, tempfile
from datetime import datetime

from motor import KATEGORIAK, alap, helyettesito

TAMOGATOTT = (".pdf", ".docx", ".xlsx", ".xlsm", ".txt", ".md", ".csv")


# ---------------------------------------------------------------- Tesseract (szkennelt PDF)
def tesseract_utvonal():
    jeloltek = [os.environ.get("TESSERACT", ""), r"C:\AI\OCR\tesseract\tesseract.exe",
                r"C:\Program Files\Tesseract-OCR\tesseract.exe", shutil.which("tesseract") or ""]
    for j in jeloltek:
        if j and os.path.exists(j): return j
    return None


def ocr_szavak(kep, tess, psm=3):
    """Tesseract TSV → [(szó, (x0,y0,x1,y1), blokk, sor)] képpontban."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "o.png"); kep.save(p)
        env = dict(os.environ)
        td = os.path.join(os.path.dirname(tess), "tessdata")
        if os.path.isdir(td): env["TESSDATA_PREFIX"] = td
        nyelv = "hun" if not os.path.isdir(td) or os.path.exists(os.path.join(td, "hun.traineddata")) else "eng"
        r = subprocess.run([tess, p, "stdout", "-l", nyelv, "--psm", str(psm), "-c", "tessedit_create_tsv=1"], capture_output=True, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        sorok = r.stdout.decode("utf-8", "replace").splitlines()[1:]
    ki = []
    for l in sorok:
        c = l.split("\t")
        if len(c) < 12 or not c[11].strip(): continue
        x, y, w, h = map(int, c[6:10])
        ki.append((c[11], (x, y, x + w, y + h), (int(c[1]), int(c[2]), int(c[3])), int(c[4])))
    return ki


def tablavonal_torles(kep):
    """Táblázatvonalak eltávolítása OCR előtt (a vonalak között a Tesseract sok cellát kihagy)."""
    try:
        import cv2, numpy as np
        from PIL import Image
    except ImportError:
        return kep
    g = cv2.cvtColor(np.array(kep), cv2.COLOR_RGB2GRAY)
    bw = cv2.adaptiveThreshold(~g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -2)
    h = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(10, g.shape[1] // 30), 1)))
    v = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(10, g.shape[0] // 40))))
    g[cv2.dilate(h | v, np.ones((3, 3), np.uint8)) > 0] = 255
    return Image.fromarray(g).convert("RGB")


def kek_tinta(kep):
    """Kék tollal írt aláírás / kék bélyegző területei (színes szkennelésnél): [(x0,y0,x1,y1)]."""
    try:
        import cv2, numpy as np
    except ImportError:
        return []
    hsv = cv2.cvtColor(np.array(kep), cv2.COLOR_RGB2HSV)
    nyers = cv2.inRange(hsv, (95, 60, 40), (135, 255, 235))
    maszk = cv2.morphologyEx(nyers, cv2.MORPH_CLOSE, np.ones((35, 35), np.uint8))
    n, _, stat, _ = cv2.connectedComponentsWithStats(maszk)
    W, H = kep.size; ki = []
    for i in range(1, n):
        x, y, w, h, terulet = stat[i]
        kitoltes = (nyers[y:y + h, x:x + w] > 0).mean()   # tollvonás ritka, kitöltött diagramsáv tömör
        if terulet > W * H * 0.0008 and w < W * 0.6 and h < H * 0.4 and kitoltes < 0.4:
            ki.append((x - 14, y - 14, x + w + 14, y + h + 14))
    return ki


def szavakbol_szoveg(szavak):
    """Szavakból szöveg + karakterenkénti doboz-index (None = szóköz/sortörés)."""
    szoveg, dobozok, elozo = [], [], None
    for i, (w, bb, blokk, sor) in enumerate(szavak):
        if elozo is not None:
            sep = " " if (blokk, sor) == elozo else ("\n" if blokk == szavak[i - 1][2] else "\n\n")
            szoveg.append(sep); dobozok += [None] * len(sep)
        szoveg.append(w); dobozok += [bb] * len(w)
        elozo = (blokk, sor)
    return "".join(szoveg), dobozok


# ---------------------------------------------------------------- PDF
def pdf_oldalak(ut, naplo, dpi=200):
    """Oldalanként: (szöveg, karakter-dobozok képpontban, oldalkép, szkennelt?)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(ut)
    tess = None
    ki = []
    for i in range(len(doc)):
        lap = doc[i]
        kep = lap.render(scale=dpi / 72).to_pil().convert("RGB")
        tp = lap.get_textpage()
        n = tp.count_chars()
        sz = tp.get_text_range() if n else ""
        if len(sz.strip()) >= 30:
            H = lap.get_height(); k = dpi / 72
            dobozok = []
            for ci in range(n):
                ch = sz[ci] if ci < len(sz) else " "
                if ch.isspace(): dobozok.append(None); continue
                l, b, r, t = tp.get_charbox(ci)
                dobozok.append((l * k, (H - t) * k, r * k, (H - b) * k))
            sz = sz[:len(dobozok)]
            ki.append(([sz], [dobozok], kep, False))
        else:
            if tess is None:
                tess = tesseract_utvonal()
                if not tess:
                    raise RuntimeError("Szkennelt PDF-hez Tesseract kell: telepítsd, vagy add meg az útvonalát a TESSERACT környezeti változóban.")
            naplo(f"  {i + 1}. oldal: szkennelt, szövegfelismerés…")
            ocr_kep = tablavonal_torles(lap.render(scale=300 / 72).to_pil().convert("RGB"))
            arany = dpi / 300
            # két menet: normál oldalelrendezés (psm 3) + szórt szöveg (psm 11), ez utóbbi a táblázatcellákat jobban fogja
            szk, dbk = [], []
            for psm in (3, 11):
                szavak = [(w, tuple(v * arany for v in bb), bl, so) for w, bb, bl, so in ocr_szavak(ocr_kep, tess, psm)]
                sz, dobozok = szavakbol_szoveg(szavak)
                szk.append(sz); dbk.append(dobozok)
            ki.append((szk, dbk, kep, True))
    return ki


def pdf_kitakar(oldalak, talalatok, tabla, cel, dpi=200, kek=True):
    from PIL import ImageDraw, ImageFont
    kepek = []
    try: font = ImageFont.truetype("arial.ttf", int(dpi / 9))
    except Exception: font = ImageFont.load_default()
    ti = 0
    for szk, dbk, kep, _ in oldalak:
        kep = kep.copy(); d = ImageDraw.Draw(kep)
        menetek = []
        for sz, dobozok in zip(szk, dbk):
            menetek += [(sz, dobozok, t) for t in talalatok[ti]]; ti += 1
        for sz, dobozok, (a, b, k, f, sc) in menetek:
            # soronként egy téglalap
            sorok = []
            for ci in range(a, min(b, len(dobozok))):
                bb = dobozok[ci]
                if bb is None: continue
                if sorok and abs(sorok[-1][1] - bb[1]) < (bb[3] - bb[1]) * 0.6 and bb[0] >= sorok[-1][0] - 2:
                    s = sorok[-1]; sorok[-1] = [min(s[0], bb[0]), min(s[1], bb[1]), max(s[2], bb[2]), max(s[3], bb[3])]
                else:
                    sorok.append(list(bb))
            al = helyettesito(tabla[(k, alap(sz[a:b]).strip(" .,:;"))])
            for x0, y0, x1, y1 in sorok:
                p = 2
                d.rectangle([x0 - p, y0 - p, x1 + p, y1 + p], fill="black")
                if x1 - x0 > 40:
                    d.text((x0 + 2, y0), al, fill="white", font=font)
        if kek:
            for x0, y0, x1, y1 in kek_tinta(kep):
                d.rectangle([x0, y0, x1, y1], fill="black")
                d.text((x0 + 4, y0 + 2), "[ALÁÍRÁS/BÉLYEGZŐ]", fill="white", font=font)
        kepek.append(kep)
    kepek[0].save(cel, save_all=True, append_images=kepek[1:], resolution=dpi)


# ---------------------------------------------------------------- DOCX
def _docx_bekezdesek(doc):
    def tabla_bek(t):
        for sor in t.rows:
            for c in sor.cells:
                yield from c.paragraphs
                for bt in c.tables: yield from tabla_bek(bt)
    yield from doc.paragraphs
    for t in doc.tables: yield from tabla_bek(t)
    for s in doc.sections:
        for hf in (s.header, s.footer, s.first_page_header, s.first_page_footer):
            try:
                yield from hf.paragraphs
                for t in hf.tables: yield from tabla_bek(t)
            except Exception:
                pass


def _csere(szoveg, tl, tabla):
    ki, ut = [], 0
    for a, b, k, f, sc in tl:
        ki += [szoveg[ut:a], helyettesito(tabla[(k, alap(szoveg[a:b]).strip(" .,:;"))])]; ut = b
    return "".join(ki + [szoveg[ut:]])


def docx_szegmensek(ut):
    import docx
    doc = docx.Document(ut)
    bek = []
    latott = set()
    for p in _docx_bekezdesek(doc):
        if id(p._p) in latott: continue
        latott.add(id(p._p)); bek.append(p)
    return doc, bek, [p.text for p in bek]


def docx_kitakar(doc, bek, talalatok, tabla, cel):
    for p, tl in zip(bek, talalatok):
        if not tl: continue
        runs = p.runs
        if not runs: continue
        szoveg = "".join(r.text for r in runs)
        if szoveg != p.text:                   # hiperhivatkozás stb.: az egész bekezdést egy futamba írjuk
            uj_sz = _csere(p.text, tl, tabla)
            for el in list(p._p):
                if el.tag.endswith("}r") or el.tag.endswith("}hyperlink"): p._p.remove(el)
            r0 = p.add_run(uj_sz)
            if runs: r0.style = runs[0].style; r0.bold = runs[0].bold; r0.italic = runs[0].italic
            continue
        uj = [list(r.text) for r in runs]
        hatar = []; pos = 0
        for ri, r in enumerate(runs):
            for ci in range(len(r.text)): hatar.append((ri, ci))
        for a, b, k, f, sc in sorted(tl, reverse=True):
            al = helyettesito(tabla[(k, alap(szoveg[a:b]).strip(" .,:;"))])
            for pi in range(a, b):
                ri, ci = hatar[pi]; uj[ri][ci] = ""
            ri, ci = hatar[a]; uj[ri][ci] = al
        for r, u in zip(runs, uj): r.text = "".join(u)
    cp = doc.core_properties
    for attr in ("author", "last_modified_by", "comments", "title", "subject", "keywords", "category"):
        try: setattr(cp, attr, "")
        except Exception: pass
    doc.save(cel)


# ---------------------------------------------------------------- XLSX
def xlsx_szegmensek(ut):
    """Szövegcellák soronként, a 8+ jegyű egész számcellák szövegként (számként tárolt azonosító),
    valamint a munkalapnevek külön szegmensként."""
    import openpyxl
    wb = openpyxl.load_workbook(ut)
    szeg, terkep = [], []
    for ws in wb.worksheets:
        szeg.append(ws.title); terkep.append([(("LAP", ws), 0, len(ws.title))])
        for sor in ws.iter_rows():
            darabok, cellak, pos = [], [], 0
            for c in sor:
                v = c.value
                if isinstance(v, bool): continue
                if isinstance(v, int) and len(str(abs(v))) >= 8: v = str(v)
                if isinstance(v, str) and v.strip():
                    if darabok: darabok.append(" | "); pos += 3
                    cellak.append((c, pos, pos + len(v))); darabok.append(v); pos += len(v)
            if cellak:
                szeg.append("".join(darabok)); terkep.append(cellak)
    return wb, szeg, terkep


_LAPNEV_TILOS = re.compile(r"[\[\]:*?/\\]")


def xlsx_kitakar(wb, szeg, terkep, talalatok, tabla, cel):
    atnevezes = {}
    for s, cellak, tl in zip(szeg, terkep, talalatok):
        for c, ca, cb in cellak:
            belso = [(max(a, ca) - ca, min(b, cb) - ca, k, alap(s[a:b]).strip(" .,:;"))
                     for a, b, k, f, sc in tl if a < cb and b > ca]
            if not belso: continue
            v = c[1].title if isinstance(c, tuple) else str(c.value); ki, ut = [], 0
            for a, b, k, kulcs in sorted(belso):
                ki += [v[ut:a], helyettesito(tabla[(k, kulcs)])]; ut = b
            uj = "".join(ki + [v[ut:]])
            if isinstance(c, tuple):                       # munkalapnév: tiltott karakterek nélkül, max. 31 jel
                ws = c[1]; uj = _LAPNEV_TILOS.sub("", uj)[:31].strip() or "Munkalap"
                n, alapnev = 2, uj
                while uj in wb.sheetnames and uj != ws.title: uj = f"{alapnev[:28]} {n}"; n += 1
                atnevezes[ws.title] = uj; ws.title = uj
            else:
                c.value = uj
    if atnevezes:                                          # képletekben a régi munkalapnév cseréje
        for ws in wb.worksheets:
            for sor in ws.iter_rows():
                for c in sor:
                    if isinstance(c.value, str) and c.value.startswith("="):
                        for regi, uj in atnevezes.items():
                            c.value = c.value.replace(f"'{regi}'!", f"'{uj}'!").replace(f"{regi}!", f"'{uj}'!")
    try:
        wb.properties.creator = ""; wb.properties.lastModifiedBy = ""
    except Exception:
        pass
    wb.save(cel)


# ---------------------------------------------------------------- szöveg
def szoveg_olvas(ut):
    raw = open(ut, "rb").read()
    for kod in ("utf-8-sig", "cp1250", "latin-1"):
        try: return raw.decode(kod), kod
        except UnicodeDecodeError: continue


# ---------------------------------------------------------------- lista (belső)
FORRAS = {"A": "EU-PII modell", "B": "magyar névfelismerő", "R": "szabály", "C": "címke (pl. „név:”)", "T": "továbbterjesztés", "L": "saját lista",
          "K": "névkiegészítés (a név utáni nagybetűs szó)"}


def lista_html(fajlnev, tabla, megjegyzesek, cel):
    sorok = []
    egysor = lambda t: re.sub(r"\s+", " ", t)
    for (k, _), e in sorted(tabla.items(), key=lambda x: (list(KATEGORIAK).index(x[0][0]), x[1]["alnev"])):
        f = e["forras"]
        nezd = []
        if f <= {"A"} or f <= {"B"}: nezd.append("Csak az egyik modell találta")
        if f == {"T"}: nezd.append("Csak egy máshol talált név ismétlődése alapján")
        if e["min_pont"] < 0.7 and not (f & {"R", "L", "C"}): nezd.append(f"Bizonytalan ({e['min_pont']:.2f})")
        sorok.append(
            f"<tr><td>{html.escape(e['alnev'])}</td><td>{html.escape(KATEGORIAK[k])}</td>"
            f"<td>{html.escape(egysor(e['eredeti']))}</td><td>{e['db']}</td>"
            f"<td>{', '.join(FORRAS[x] for x in sorted(f))}</td><td>{html.escape('; '.join(nezd))}</td></tr>")
    mj = "".join(f"<li>{html.escape(m)}</li>" for m in megjegyzesek)
    open(cel, "w", encoding="utf-8").write(f"""<!DOCTYPE html><html lang="hu"><meta charset="utf-8">
<title>Kitakarási lista – {html.escape(fajlnev)}</title>
<style>body{{font:14px Segoe UI,Arial,sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top}}th{{background:#eee}}
.fig{{background:#fff3cd;border:1px solid #e0c060;padding:8px 12px;margin:12px 0}}</style>
<h2>Kitakarási lista – {html.escape(fajlnev)}</h2>
<div class="fig"><b>BELSŐ – ne add tovább.</b> Ez a lista az eredeti (kitakart) adatokat tartalmazza.
Készült: {datetime.now():%Y.%m.%d %H:%M}, helyben, a gépről semmi nem ment ki.</div>
<p>{len(tabla)} különböző kitakart elem. A „Mit érdemes megnézni” oszlop jelzi, hol bizonytalan a felismerés;
a döntés a tiéd.</p>
<table><tr><th>Álnév</th><th>Kategória</th><th>Eredeti</th><th>Db</th><th>Ki találta</th><th>Mit érdemes megnézni</th></tr>
{''.join(sorok)}</table>
<h3>Amit a program nem vizsgált</h3><ul>{mj}</ul></html>""")

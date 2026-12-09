"""Fájltípusonkénti kezelés: szöveg kinyerése szegmensekre, majd a kitakarás visszaírása."""
import html, io, os, re, shutil, subprocess, tempfile
from datetime import datetime

from motor import KATEGORIAK, alap, helyettesito

TAMOGATOTT = (".pdf", ".docx", ".xlsx", ".xlsm", ".txt", ".md", ".csv", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")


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
def pdf_oldalak(ut, naplo, dpi=200, jelentes=None):
    """Oldalanként: (szövegek, karakter-dobozok képpontban, oldalkép, szkennelt?, védendő területek).
    Szöveges oldalon a szövegréteg mellé szövegfelismerés is fut: a képekben lévő és a körvonalazott
    (nem kijelölhető) szöveg külön szegmensként kerül a felismerésbe. QR-kódot minden oldalon,
    arcot a szkennelt oldalakon és a beágyazott képeken keres."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from kepvedelem import vedendo_teruletek
    jelentes = jelentes if jelentes is not None else []
    doc = pdfium.PdfDocument(ut)
    tess = tesseract_utvonal()
    ki = []
    for i in range(len(doc)):
        lap = doc[i]
        kep = lap.render(scale=dpi / 72).to_pil().convert("RGB")
        tp = lap.get_textpage()
        n = tp.count_chars()
        sz = tp.get_text_range() if n else ""
        H = lap.get_height(); k = dpi / 72
        vedett, jel = vedendo_teruletek(kep, arc=False)            # QR-kód az egész oldalon
        if len(sz.strip()) >= 30:
            dobozok = []
            for ci in range(n):
                ch = sz[ci] if ci < len(sz) else " "
                if ch.isspace(): dobozok.append(None); continue
                l, b, r, t = tp.get_charbox(ci)
                dobozok.append((l * k, (H - t) * k, r * k, (H - b) * k))
            sz = sz[:len(dobozok)]
            szk, dbk = [sz], [dobozok]
            # beágyazott képek: arc
            try:
                for obj in lap.get_objects(filter=(raw.FPDF_PAGEOBJ_IMAGE,), max_depth=3):
                    l, b, r, t = obj.get_pos()
                    v, j = vedendo_teruletek(kep, arc=True, terulet=(l * k, (H - t) * k, r * k, (H - b) * k))
                    vedett += [x for x in v if x[4] == "[ARC]"]; jel += [x for x in j if x.startswith("Arc")]
            except Exception:
                pass
            # szövegfelismerés a szövegrétegen kívüli szövegre (kép, körvonalazott betű)
            if tess:
                ocr_kep = lap.render(scale=300 / 72).to_pil().convert("RGB")
                arany = dpi / 300
                meglevo = [d for d in dobozok if d]
                def fedett(bb):
                    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
                    return any(d[0] - 2 <= cx <= d[2] + 2 and d[1] - 2 <= cy <= d[3] + 2 for d in meglevo)
                szavak = [(w, tuple(v * arany for v in bb), bl, so) for w, bb, bl, so in ocr_szavak(ocr_kep, tess, 11)]
                szavak = [x for x in szavak if len(x[0].strip()) > 1 and not fedett(x[1])]
                if szavak:
                    s2, d2 = szavakbol_szoveg(szavak); szk.append(s2); dbk.append(d2)
            ki.append((szk, dbk, kep, False, vedett))
        else:
            if not tess:
                raise RuntimeError("Szkennelt PDF-hez Tesseract kell: telepítsd, vagy add meg az útvonalát a TESSERACT környezeti változóban.")
            naplo(f"  {i + 1}. oldal: szkennelt, szövegfelismerés…")
            v, j = vedendo_teruletek(kep, arc=True)
            vedett += [x for x in v if x[4] == "[ARC]"]; jel += [x for x in j if x.startswith("Arc")]
            ocr_kep = tablavonal_torles(lap.render(scale=300 / 72).to_pil().convert("RGB"))
            arany = dpi / 300
            # két menet: normál oldalelrendezés (psm 3) + szórt szöveg (psm 11), ez utóbbi a táblázatcellákat jobban fogja
            szk, dbk = [], []
            for psm in (3, 11):
                szavak = [(w, tuple(v * arany for v in bb), bl, so) for w, bb, bl, so in ocr_szavak(ocr_kep, tess, psm)]
                sz, dobozok = szavakbol_szoveg(szavak)
                szk.append(sz); dbk.append(dobozok)
            ki.append((szk, dbk, kep, True, vedett))
        jelentes += [f"{i + 1}. oldal: {x}" for x in jel]
    return ki


def _betu(meret):
    from PIL import ImageFont
    for b in ("arial.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try: return ImageFont.truetype(b, meret)
        except Exception: pass
    return ImageFont.load_default()


def pdf_kitakar(oldalak, talalatok, tabla, cel, dpi=200, kek=True):
    kepek = oldalak_kitakar(oldalak, talalatok, tabla, _betu(int(dpi / 9)), kek)
    ures = dict(title="Anonimizált dokumentum", author="", subject="", keywords="", creator="", producer="")
    kepek[0].save(cel, save_all=True, append_images=kepek[1:], resolution=dpi, **ures)


def pdf_rejtett(ut, jelentes):
    """A bemeneti PDF rejtett elemeinek jelzése (a képalapú kimenetből ezek mind kimaradnak)."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    d = pdfium.PdfDocument(ut); volt = []
    meta = [k for k, v in d.get_metadata_dict().items() if v and k not in ("CreationDate", "ModDate")]
    if meta: volt.append("metaadat (" + ", ".join(meta) + ")")
    try:
        n = raw.FPDFDoc_GetAttachmentCount(d.raw)
        if n: volt.append(f"csatolt fájl ({n})")
    except Exception: pass
    annot = 0
    for lap in d:
        try: annot += raw.FPDFPage_GetAnnotCount(lap.raw)
        except Exception: pass
    if annot: volt.append(f"megjegyzés/űrlapmező/hivatkozás ({annot})")
    try:
        if raw.FPDF_GetSignatureCount(d.raw): volt.append("digitális aláírás")
    except Exception: pass
    d.close()
    if volt: jelentes.append("Kimaradt a képalapú kimenetből: " + ", ".join(volt))


def oldalak_kitakar(oldalak, talalatok, tabla, font, kek=True):
    from PIL import ImageDraw
    kepek = []
    ti = 0
    for o in oldalak:
        szk, dbk, kep = o[0], o[1], o[2]
        kep = kep.copy(); d = ImageDraw.Draw(kep)
        for x0, y0, x1, y1, felirat in (o[4] if len(o) > 4 else []):     # QR-kód, arc
            d.rectangle([x0, y0, x1, y1], fill="black")
            d.text((x0 + 4, y0 + 2), felirat, fill="white", font=font)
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
    return kepek


# ---------------------------------------------------------------- kép
KEPEK = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")


def kep_oldalak(ut, naplo, jelentes=None):
    """Képfájl egy szkennelt oldalként: (szövegek, dobozok, kép, True), mint a pdf_oldalak."""
    from PIL import Image, ImageOps
    kep = ImageOps.exif_transpose(Image.open(ut)).convert("RGB")
    tess = tesseract_utvonal()
    if not tess:
        raise RuntimeError("Képfájlhoz Tesseract kell: telepítsd, vagy add meg az útvonalát a TESSERACT környezeti változóban.")
    naplo("Szövegfelismerés a képen…")
    nagyitas = max(1.0, 2400 / max(kep.size))         # kis képeken nagyítva pontosabb az OCR
    ocr_kep = kep.resize((int(kep.width * nagyitas), int(kep.height * nagyitas))) if nagyitas > 1 else kep
    szk, dbk = [], []
    for psm in (3, 11):
        szavak = [(w, tuple(v / nagyitas for v in bb), bl, so) for w, bb, bl, so in ocr_szavak(ocr_kep, tess, psm)]
        sz, dobozok = szavakbol_szoveg(szavak)
        szk.append(sz); dbk.append(dobozok)
    from kepvedelem import vedendo_teruletek
    vedett, jel = vedendo_teruletek(kep, arc=True)
    if jelentes is not None: jelentes += jel
    return [(szk, dbk, kep, True, vedett)]


def kep_kitakar(oldalak, talalatok, tabla, cel):
    """A kitakart kép mentése ugyanabban a formátumban, metaadat nélkül."""
    kep = oldalak[0][2]
    kepek = oldalak_kitakar(oldalak, talalatok, tabla, _betu(max(12, kep.height // 30)), kek=False)
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".tif": "TIFF", ".tiff": "TIFF", ".bmp": "BMP",
           ".webp": "WEBP"}[os.path.splitext(cel)[1].lower()]
    kepek[0].save(cel, fmt, **({"quality": 95} if fmt in ("JPEG", "WEBP") else {}))


# ---------------------------------------------------------------- DOCX
def _docx_bekezdesek(doc):
    """Minden bekezdés: törzs (táblázatok, szövegdobozok is), élőfej, élőláb, lábjegyzet, végjegyzet."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    for el in doc.element.body.iter(qn("w:p")):
        yield Paragraph(el, doc._body)
    for s in doc.sections:
        for hf in (s.header, s.footer, s.first_page_header, s.first_page_footer, s.even_page_header, s.even_page_footer):
            try:
                if hf.is_linked_to_previous: continue
                for el in hf._element.iter(qn("w:p")): yield Paragraph(el, hf)
            except Exception:
                pass
    doc._anon_reszek = []
    for part in doc.part.package.iter_parts():
        if str(part.partname) in ("/word/footnotes.xml", "/word/endnotes.xml"):
            el = getattr(part, "_element", None)
            if el is None:
                el = parse_xml(part.blob); doc._anon_reszek.append((part, el))
            for p in el.iter(qn("w:p")): yield Paragraph(p, None)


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
    from lxml import etree
    for part, el in getattr(doc, "_anon_reszek", []):        # lábjegyzet/végjegyzet visszaírása
        part._blob = etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)
    cp = doc.core_properties
    for attr in ("author", "last_modified_by", "comments", "title", "subject", "keywords", "category"):
        try: setattr(cp, attr, "")
        except Exception: pass
    doc.save(cel)


# ---------------------------------------------------------------- XLSX
def xlsx_szegmensek(ut):
    """Szövegcellák soronként, a 8+ jegyű egész számcellák szövegként (számként tárolt azonosító),
    valamint külön szegmensként: munkalapnevek, élőfej/élőláb, legördülő listák elemei, definiált nevek."""
    import openpyxl
    wb = openpyxl.load_workbook(ut)
    szeg, terkep = [], []

    def kulon(fajta, obj, szoveg):
        if szoveg and szoveg.strip():
            szeg.append(szoveg); terkep.append([((fajta, obj), 0, len(szoveg))])

    szamformak = set()
    for nev in list(wb.defined_names):
        kulon("NEV", ("wb", nev), nev.replace("_", " "))
    for ws in wb.worksheets:
        kulon("LAP", ws, ws.title)
        for hf in (ws.oddHeader, ws.oddFooter, ws.evenHeader, ws.evenFooter, ws.firstHeader, ws.firstFooter):
            for resz in (hf.left, hf.center, hf.right):
                kulon("HF", resz, resz.text)
        for dv in ws.data_validations.dataValidation:
            f1 = dv.formula1 or ""
            if f1.startswith('"') and f1.endswith('"'):
                kulon("DV", dv, f1[1:-1].replace(",", " | "))
            for attr in ("prompt", "promptTitle", "error", "errorTitle"):
                kulon("DVT", (dv, attr), getattr(dv, attr, None))
        for tnev in list(ws.tables.keys()):
            kulon("TBL", (ws, tnev), tnev.replace("_", " "))
        for nev in list(getattr(ws, "defined_names", {}) or {}):
            kulon("NEV", (ws, nev), nev.replace("_", " "))
        for sor in ws.iter_rows():
            darabok, cellak, pos = [], [], 0
            for c in sor:
                if c.hyperlink is not None and c.hyperlink.tooltip:
                    kulon("HLT", c, c.hyperlink.tooltip)
                if c.number_format and '"' in c.number_format and c.number_format not in szamformak:
                    szamformak.add(c.number_format)
                    for lit in re.findall(r'"([^"]{3,})"', c.number_format): kulon("NF", (c.number_format, lit), lit)
                v = c.value
                if isinstance(v, bool): continue
                if isinstance(v, int) and len(str(abs(v))) >= 8: v = str(v)
                if isinstance(v, str) and v.strip() and not v.startswith("="):
                    if darabok: darabok.append(" | "); pos += 3
                    cellak.append((c, pos, pos + len(v))); darabok.append(v); pos += len(v)
            if cellak:
                szeg.append("".join(darabok)); terkep.append(cellak)
    return wb, szeg, terkep


_LAPNEV_TILOS = re.compile(r"[\[\]:*?/\\]")


def _nev_azonosito(s):
    """Excel-ben érvényes definiált név: betűk, számok, aláhúzás."""
    s = re.sub(r"[^\w.]+", "_", s).strip("_")
    return s if s and (s[0].isalpha() or s[0] == "_") else "N_" + s


def xlsx_kitakar(wb, szeg, terkep, talalatok, tabla, cel, jelentes=None, csere_szoveg=None):
    jelentes = jelentes if jelentes is not None else []
    atnevezes, nevcsere, szamforma = {}, {}, {}
    for s, cellak, tl in zip(szeg, terkep, talalatok):
        for c, ca, cb in cellak:
            belso = [(max(a, ca) - ca, min(b, cb) - ca, k, alap(s[a:b]).strip(" .,:;"))
                     for a, b, k, f, sc in tl if a < cb and b > ca]
            if not belso: continue
            v = s[ca:cb]; ki, ut = [], 0
            for a, b, k, kulcs in sorted(belso):
                ki += [v[ut:a], helyettesito(tabla[(k, kulcs)])]; ut = b
            uj = "".join(ki + [v[ut:]])
            if not isinstance(c, tuple):
                c.value = uj; continue
            fajta, obj = c
            if fajta == "LAP":                      # munkalapnév: tiltott karakterek nélkül, max. 31 jel
                ws = obj; uj = _LAPNEV_TILOS.sub("", uj)[:31].strip() or "Munkalap"
                n, alapnev = 2, uj
                while uj in wb.sheetnames and uj != ws.title: uj = f"{alapnev[:28]} {n}"; n += 1
                atnevezes[ws.title] = uj; ws.title = uj
            elif fajta == "HF":
                obj.text = uj
            elif fajta == "DV":
                obj.formula1 = '"' + uj.replace(" | ", ",") + '"'
            elif fajta == "DVT":
                setattr(obj[0], obj[1], uj)
            elif fajta == "HLT":
                obj.hyperlink.tooltip = uj
            elif fajta == "NF":
                forma, lit = obj; szamforma[forma] = szamforma.get(forma, forma).replace(f'"{lit}"', f'"{uj}"')
            elif fajta == "TBL":
                ws, regi = obj; t = ws.tables[regi]; ujnev = _nev_azonosito(uj)
                del ws.tables[regi]; t.name = t.displayName = ujnev; ws.tables[ujnev] = t
                nevcsere[regi] = ujnev
            elif fajta == "NEV":
                hol, regi = obj
                ujnev = _nev_azonosito(uj)
                tar = wb.defined_names if hol == "wb" else hol.defined_names
                dn = tar[regi]; del tar[regi]; dn.name = ujnev; tar[ujnev] = dn
                nevcsere[regi] = ujnev
    if atnevezes or nevcsere:                      # képletekben a régi munkalap- és definiált nevek cseréje
        def kepletcsere(x):
            for regi, uj in atnevezes.items():
                x = x.replace(f"'{regi}'!", f"'{uj}'!").replace(f"{regi}!", f"'{uj}'!")
            for regi, uj in nevcsere.items():
                x = re.sub(r"(?<![\w.])" + re.escape(regi) + r"(?![\w.])", uj, x)
            return x
        for ws in wb.worksheets:
            for sor in ws.iter_rows():
                for c in sor:
                    if isinstance(c.value, str) and c.value.startswith("="): c.value = kepletcsere(c.value)
            for dv in ws.data_validations.dataValidation:
                if dv.formula1 and not dv.formula1.startswith('"'): dv.formula1 = kepletcsere(dv.formula1)
        for dn in wb.defined_names.values():
            if dn.attr_text: dn.attr_text = kepletcsere(dn.attr_text)
    nf = getattr(wb, "_number_formats", None)       # a stílustárban is (különben a régi formátum bent marad)
    if nf is not None:
        for i, f_ in enumerate(list(nf)):
            if f_ in szamforma: nf[i] = szamforma[f_]
    hiv = 0
    for ws in wb.worksheets:                       # számformátumok, cellahivatkozások címe
        for sor in ws.iter_rows():
            for c in sor:
                if c.number_format in szamforma: c.number_format = szamforma[c.number_format]
                h = c.hyperlink
                if h is not None and h.target:
                    t = h.target
                    if t.lower().startswith("mailto:"): uj = "mailto:anonim@example.invalid"
                    elif re.search(r"[\w.+-]+@[\w-]+\.", t) or (csere_szoveg and csere_szoveg(t) != t): uj = "https://example.invalid/"
                    else: uj = t
                    if uj != t: h.target = uj; hiv += 1
    if hiv: jelentes.append(f"Anonimizálva: cellahivatkozás címe – {hiv} db")
    xlsx_rejtett(wb, jelentes)
    wb.save(cel)


def xlsx_rejtett(wb, jelentes):
    """Megjegyzések, tulajdonságok, kimutatás-gyorsítótár, külső hivatkozások tisztítása; rejtett elemek jelzése."""
    from datetime import datetime
    megj = rejtett_sor = lathatatlan = 0
    for ws in wb.worksheets:
        for sor in ws.iter_rows():
            for c in sor:
                if c.comment is not None: c.comment = None; megj += 1
                if c.value is not None and (c.number_format == ";;;" or
                                            (c.font and c.font.color is not None and str(c.font.color.rgb).upper().endswith("FFFFFF"))):
                    lathatatlan += 1
        rejtett_sor += sum(1 for d in ws.row_dimensions.values() if d.hidden)
        rejtett_sor += sum(1 for d in ws.column_dimensions.values() if d.hidden)
    if megj: jelentes.append(f"Eltávolítva: cellamegjegyzés (szerzővel együtt) – {megj} db")
    rejtett_lap = [ws.title for ws in wb.worksheets if ws.sheet_state != "visible"]
    if rejtett_lap: jelentes.append("Rejtett munkalap (tartalma anonimizálva, de rejtve maradt): " + ", ".join(rejtett_lap))
    if rejtett_sor: jelentes.append(f"Rejtett sor/oszlop (tartalma anonimizálva): {rejtett_sor} db")
    if lathatatlan: jelentes.append(f"Láthatatlan cella (;;; formátum vagy fehér betű, tartalma anonimizálva): {lathatatlan} db")
    # kimutatás-gyorsítótár: az eredeti forrásadatok másolata
    pv = 0
    for ws in wb.worksheets:
        for p in getattr(ws, "_pivots", []):
            try:
                c = p.cache; c.records = None; c.saveData = False; c.refreshOnLoad = True
                from openpyxl.pivot.cache import SharedItems
                for cf in c.cacheFields: cf.sharedItems = SharedItems()
                pv += 1
            except Exception:
                pass
    if pv: jelentes.append(f"Kiürítve: kimutatás-gyorsítótár (megnyitáskor frissül) – {pv} db")
    kulso = 0
    for el in getattr(wb, "_external_links", []):
        try:
            el.file_link.Target = "kulso_forras.xlsx"; el.externalBook.sheetDataSet = None; kulso += 1
        except Exception:
            pass
    if kulso: jelentes.append(f"Kiürítve: külső hivatkozás útvonala és gyorsítótárazott adatai – {kulso} db")
    p = wb.properties
    volt = [n for a, n in (("creator", "szerző"), ("lastModifiedBy", "utolsó módosító"), ("title", "cím"),
                           ("subject", "tárgy"), ("keywords", "kulcsszavak"), ("description", "megjegyzés"),
                           ("category", "kategória")) if getattr(p, a, None)]
    if volt: jelentes.append("Eltávolítva: dokumentumtulajdonságok (" + ", ".join(volt) + ")")
    for a in ("creator", "lastModifiedBy", "title", "subject", "description", "keywords", "category",
              "identifier", "contentStatus", "version", "revision", "language"):
        try: setattr(p, a, None)
        except Exception: pass
    p.created = p.modified = datetime(2000, 1, 1)
    try:
        if len(wb.custom_doc_props): wb.custom_doc_props.props = []; jelentes.append("Eltávolítva: egyedi tulajdonságok")
    except Exception:
        pass


# ---------------------------------------------------------------- szöveg
def szoveg_olvas(ut):
    raw = open(ut, "rb").read()
    for kod in ("utf-8-sig", "cp1250", "latin-1"):
        try: return raw.decode(kod), kod
        except UnicodeDecodeError: continue


# ---------------------------------------------------------------- lista (belső)
FORRAS = {"A": "EU-PII modell", "B": "magyar névfelismerő", "R": "szabály", "C": "címke (pl. „név:”)", "T": "továbbterjesztés", "L": "saját lista",
          "K": "névkiegészítés (a név utáni nagybetűs szó)", "F": "fájlnév"}


def lista_html(fajlnev, tabla, megjegyzesek, cel, rejtett=()):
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
    rj = "".join(f"<li>{html.escape(m)}</li>" for m in rejtett) or "<li>Nem találtunk rejtett adatot.</li>"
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
<h3>Rejtett adatok (metaadat, megjegyzés, követett változás stb.)</h3><ul>{rj}</ul>
<h3>Amit a program nem vizsgált</h3><ul>{mj}</ul></html>""")

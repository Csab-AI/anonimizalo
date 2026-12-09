"""Rejtett adatok eltávolítása Office-fájlokból és képekből (helyben, semmi nem megy ki a gépről).

Word (.docx):
  - előtte: követett változások elfogadása, megjegyzések törlése (különben a törölt szöveg és a
    megjegyzések az anonimizálás után is bent maradnának)
  - utána: tulajdonságok és dátumok, cég/felettes/sablon (app.xml), egyedi tulajdonságok, előnézeti kép,
    szerzők listája, SharePoint-metaadat (customXml), csatolt sablon útvonala, dokumentumváltozók,
    körlevél-adatforrás, szerkesztési azonosítók, mezőkódokban és hivatkozásokban lévő e-mail-címek és nevek,
    beágyazott objektumok, a képek EXIF-adatai
Excel (.xlsx): a tulajdonságok, előnézeti kép, egyedi tulajdonságok, customXml, a képek EXIF-adatai
  (a cellaszintű tisztítás a dokumentumok.py-ban van)
Kép: EXIF, XMP, IPTC, PNG-szövegmezők, beágyazott előnézet – a képpontok maradnak.

Minden eltávolításról bejegyzés kerül a jelentésbe (a belső kitakarási listába).
"""
import io, os, re, zipfile
from collections import Counter

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS = {"w": W}
KEP_KIT = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".gif")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
SEMLEGES_EMAIL = "anonim@example.invalid"
MAX_KICSOMAGOLT = 200 * 1024 * 1024


def _w(tag): return f"{{{W}}}{tag}"


# ---------------------------------------------------------------- csomagkezelés
class Csomag:
    """Egy OOXML-csomag a memóriában: részek olvasása, írása, törlése (a hivatkozásokkal együtt)."""

    def __init__(self, ut):
        with zipfile.ZipFile(ut) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_KICSOMAGOLT:
                raise ValueError("A fájl kicsomagolva túl nagy (200 MB felett) – nem dolgozzuk fel.")
            self.infok = {i.filename: i for i in z.infolist()}
            self.reszek = {n: z.read(n) for n in z.namelist()}

    def van(self, n): return n in self.reszek

    def xml(self, n): return etree.fromstring(self.reszek[n])

    def ir(self, n, el):
        self.reszek[n] = etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)

    def torol(self, nev_minta):
        """Részek törlése (regex a részek nevére), a rájuk mutató kapcsolatokkal és tartalomtípusokkal."""
        torlendo = [n for n in self.reszek if re.fullmatch(nev_minta, n)]
        for n in torlendo:
            self.reszek.pop(n, None)
            rels = os.path.join(os.path.dirname(n), "_rels", os.path.basename(n) + ".rels").replace("\\", "/")
            self.reszek.pop(rels, None)
        if not torlendo: return []
        for rn in [x for x in self.reszek if x.endswith(".rels")]:
            gyoker = rn.replace("_rels/", "").rsplit(".rels", 1)[0]
            alap = os.path.dirname(gyoker)
            el = self.xml(rn); valt = False
            for rel in list(el):
                if rel.get("TargetMode") == "External": continue
                cel = os.path.normpath(os.path.join(alap, rel.get("Target", ""))).replace("\\", "/").lstrip("/")
                if rel.get("Target", "").startswith("/"): cel = rel.get("Target").lstrip("/")
                if cel in torlendo: el.remove(rel); valt = True
            if valt: self.ir(rn, el)
        if "[Content_Types].xml" in self.reszek:
            el = self.xml("[Content_Types].xml")
            for o in list(el):
                if o.get("PartName", "").lstrip("/") in torlendo: el.remove(o)
            self.ir("[Content_Types].xml", el)
        return torlendo

    def ment(self, ut):
        tmp = ut + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for n, b in self.reszek.items():
                i = self.infok.get(n)
                z.writestr(i if i else n, b)
        os.replace(tmp, ut)


# ---------------------------------------------------------------- Word: előkészítés
_VALTOZAS_TOROL = ("del", "moveFrom", "rPrChange", "pPrChange", "sectPrChange", "tblPrChange", "trPrChange",
                   "tcPrChange", "tblGridChange", "numberingChange", "moveFromRangeStart", "moveFromRangeEnd",
                   "moveToRangeStart", "moveToRangeEnd", "customXmlDelRangeStart", "customXmlDelRangeEnd",
                   "customXmlInsRangeStart", "customXmlInsRangeEnd")
_VALTOZAS_KIBONT = ("ins", "moveTo")
_MEGJEGYZES_TOROL = ("commentRangeStart", "commentRangeEnd")
WORD_TORZS = r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml"


def _kibont(el):
    szulo = el.getparent(); i = szulo.index(el)
    for gy in list(el): szulo.insert(i, gy); i += 1
    szulo.remove(el)


def docx_elokeszit(ut, cel, jelentes):
    """Követett változások elfogadása és megjegyzések törlése; a tisztított másolatot a cel-be írja."""
    cs = Csomag(ut); db = Counter()
    for n in [x for x in cs.reszek if re.fullmatch(WORD_TORZS, x)]:
        el = cs.xml(n)
        for t in _VALTOZAS_TOROL:
            for x in list(el.iter(_w(t))):
                if x.getparent() is not None:
                    if t in ("del", "moveFrom") and x.getparent().tag != _w("rPr"):
                        db["törölt szövegrész (követett változás)"] += 1
                    x.getparent().remove(x)
        for t in _VALTOZAS_KIBONT:
            for x in list(el.iter(_w(t))):
                if x.tag == _w("ins") and x.getparent() is not None and x.getparent().tag == _w("rPr"):
                    x.getparent().remove(x); continue          # bekezdésjel-beszúrás jelölése
                db["beszúrt szövegrész (követett változás)"] += 1; _kibont(x)
        for t in _MEGJEGYZES_TOROL:
            for x in list(el.iter(_w(t))): x.getparent().remove(x)
        for x in list(el.iter(_w("commentReference"))):
            db["megjegyzés"] += 1
            r = x.getparent()
            (r.getparent().remove(r) if r.tag == _w("r") else r.remove(x))
        cs.ir(n, el)
    # dokumentumtulajdonságok: itt jegyezzük fel és töröljük (a Word-feldolgozó üresen hozza létre újra).
    # Így a más programmal (pl. LibreOffice) készült, eltérő hivatkozású tulajdonságrész sem duplikálódik.
    if cs.van("docProps/core.xml"):
        nevek = {"creator": "szerző", "lastModifiedBy": "utolsó módosító", "title": "cím", "subject": "tárgy",
                 "keywords": "kulcsszavak", "description": "megjegyzés", "category": "kategória"}
        volt = [nevek[etree.QName(x).localname] for x in cs.xml("docProps/core.xml")
                if etree.QName(x).localname in nevek and (x.text or "").strip()]
        if volt: jelentes.append("Eltávolítva: dokumentumtulajdonságok (" + ", ".join(volt) + ")")
        cs.torol(r"docProps/core\.xml")
    torolt = cs.torol(r"word/(comments|commentsExtended|commentsIds|commentsExtensible|people)\.xml")
    if "word/people.xml" in torolt: db["szerzők listája (people.xml)"] += 1
    if "word/settings.xml" in cs.reszek:                       # a „változások követése” kapcsoló is ki
        el = cs.xml("word/settings.xml")
        for x in list(el.iter(_w("trackRevisions"))): x.getparent().remove(x)
        cs.ir("word/settings.xml", el)
    _mentes(cs, cel)
    for k, v in db.items(): jelentes.append(f"Eltávolítva: {k} – {v} db")
    return cel


def _mentes(cs, cel):
    with zipfile.ZipFile(cel, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in cs.reszek.items():
            i = cs.infok.get(n); z.writestr(i if i else n, b)


# ---------------------------------------------------------------- közös utófeldolgozás
_APP_MINIMAL = {
    "docx": "Microsoft Office Word", "xlsx": "Microsoft Excel",
}


def _tulajdonsagok(cs, tipus, jelentes):
    if cs.van("docProps/core.xml"):
        el = cs.xml("docProps/core.xml"); volt = []
        for x in list(el):
            nev = etree.QName(x).localname
            if (x.text or "").strip() and nev not in ("created", "modified", "revision"): volt.append(nev)
            if nev in ("created", "modified"): x.text = "2000-01-01T00:00:00Z"
            elif nev in ("lastPrinted", "revision", "identifier", "version", "contentStatus", "language"):
                el.remove(x)
            else:
                x.text = ""
        cs.ir("docProps/core.xml", el)
        if volt: jelentes.append("Eltávolítva: további dokumentumtulajdonságok (" + ", ".join(sorted(set(volt))) + ")")
        jelentes.append("Létrehozási és módosítási dátum nullázva, revíziószám törölve")
    if cs.van("docProps/app.xml"):
        el = cs.xml("docProps/app.xml")
        volt = [etree.QName(x).localname for x in el if etree.QName(x).localname in
                ("Company", "Manager", "Template", "HyperlinkBase", "TotalTime") and (x.text or "").strip() not in ("", "0")]
        for x in list(el):
            if etree.QName(x).localname != "Application": el.remove(x)
        cs.ir("docProps/app.xml", el)
        if volt: jelentes.append("Eltávolítva: alkalmazásadatok (" + ", ".join(volt) + ")")
    for minta, nev in ((r"docProps/custom\.xml", "egyedi tulajdonságok"),
                       (r"docProps/thumbnail\.\w+", "előnézeti kép (az eredeti első oldal képe lehet)"),
                       (r"customXml/.*", "SharePoint/Office-metaadat (customXml)")):
        if cs.torol(minta): jelentes.append(f"Eltávolítva: {nev}")


def _fajlvegi_adat(adat):
    """A kép végére fűzött adat mérete (JPEG: utolsó FFD9 után, PNG: IEND után)."""
    if adat[:3] == b"\xff\xd8\xff":
        v = adat.rfind(b"\xff\xd9"); return len(adat) - v - 2 if v > 0 else 0
    if adat[:8] == b"\x89PNG\r\n\x1a\n":
        v = adat.rfind(b"IEND"); return len(adat) - v - 8 if v > 0 else 0
    return 0


def kep_metaadat_nelkul(adat, kit):
    """Kép újrakódolása metaadat nélkül: EXIF (benne GPS, gyártói jegyzet, előnézeti kép), XMP, IPTC,
    ICC-profil, PNG-szövegmezők, C2PA/tartalomhitelesítés, fájl végére fűzött adat. A képpontok maradnak.
    Visszaad: (új bájtok, eltávolított adatok listája)."""
    from PIL import Image, ImageOps
    k = Image.open(io.BytesIO(adat))
    volt = []
    ex = k.getexif()
    if ex:
        nevek = {0x013B: "szerző", 0x8298: "szerzői jog", 0x010E: "leírás", 0x010F: "gyártó", 0x0110: "típus",
                 0x0132: "dátum", 0x0131: "szoftver", 0x013C: "számítógép neve"}
        volt += [v for t, v in nevek.items() if t in ex]
        if ex.get_ifd(0x8825): volt.append("GPS-koordináta")
        exif_ifd = ex.get_ifd(0x8769)
        if exif_ifd: volt.append("felvételi adatok (sorozatszám, időpont)")
        if 0x927C in exif_ifd: volt.append("gyártói jegyzet (MakerNote)")
        if not volt: volt.append("EXIF")
    if any(k_ in k.info for k_ in ("xmp", "XML:com.adobe.xmp")): volt.append("XMP")
    if "icc_profile" in k.info and k.info["icc_profile"]: volt.append("ICC-színprofil")
    if k.format == "PNG" and any(isinstance(v, str) for v in k.info.values()): volt.append("PNG-szövegmezők")
    if "photoshop" in k.info or "iptc" in str(k.info.keys()).lower(): volt.append("IPTC/Photoshop-adatok")
    if b"c2pa" in adat[:200000].lower() or b"jumb" in adat[:200000]: volt.append("C2PA tartalomhitelesítés")
    if _fajlvegi_adat(adat) > 16: volt.append("fájl végére fűzött adat")
    k = ImageOps.exif_transpose(k)
    fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "tif": "TIFF", "tiff": "TIFF", "bmp": "BMP",
           "webp": "WEBP", "gif": "GIF"}.get(kit.lower().lstrip("."), k.format or "PNG")
    if fmt == "JPEG" and k.mode not in ("RGB", "L"): k = k.convert("RGB")
    ki = io.BytesIO()
    k.save(ki, fmt, **({"quality": 95} if fmt in ("JPEG", "WEBP") else {}))   # mindig újrakódolva
    return ki.getvalue(), volt


def _beagyazott_kepek(cs, jelentes):
    """Beágyazott képek: metaadat nélkül újrakódolva, QR-kód és arc kitakarva."""
    from PIL import Image, ImageDraw
    from kepvedelem import vedendo_teruletek
    db, vedett = Counter(), []
    for n in list(cs.reszek):
        if re.match(r"(word|xl|ppt)/media/", n) and n.lower().endswith(KEP_KIT):
            kit = os.path.splitext(n)[1]
            try:
                k = Image.open(io.BytesIO(cs.reszek[n])); k.load()
                dobozok, jel = vedendo_teruletek(k.convert("RGB"), arc=True)
                if dobozok:
                    k = k.convert("RGB"); d = ImageDraw.Draw(k)
                    for x0, y0, x1, y1, _ in dobozok: d.rectangle([x0, y0, x1, y1], fill="black")
                    b = io.BytesIO(); k.save(b, "PNG"); cs.reszek[n] = b.getvalue(); vedett += jel
                uj, volt = kep_metaadat_nelkul(cs.reszek[n], kit)
            except Exception:
                continue
            cs.reszek[n] = uj
            for v in volt: db[v] += 1
    if db: jelentes.append("Eltávolítva a beágyazott képekből: " + ", ".join(f"{k} ({v})" for k, v in db.items()))
    jelentes += [f"Beágyazott kép: {j}" for j in vedett]


def _url_csere(url, csere_szoveg):
    if url.lower().startswith("mailto:"): return "mailto:" + SEMLEGES_EMAIL
    uj = EMAIL.sub(SEMLEGES_EMAIL, url)
    return uj if uj == url and csere_szoveg(url) == url else "https://example.invalid/"


A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WORD_RAJZ = r"word/(charts/chart\d+|diagrams/(data|drawing)\d+)\.xml"


_MT = "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"
_URLAP_ELEMEK = ("default", "statusText", "helpText", "listEntry")


def _urlapban(x):
    p = x.getparent()
    while p is not None:
        if p.tag == _w("ffData"): return True
        p = p.getparent()
    return False


def docx_extra_szovegek(ut):
    """A törzsszövegen kívüli, de szöveget hordozó helyek – ezek is bekerülnek a felismerésbe:
    képek neve és leírása, könyvjelzőnevek, tartalomvezérlők címe, hivatkozások tooltipje,
    diagramok és SmartArt-ábrák szövege."""
    cs = Csomag(ut); ki = []
    for n in [x for x in cs.reszek if re.fullmatch(WORD_TORZS, x)]:
        el = cs.xml(n)
        for x in el.iter():
            ln = etree.QName(x).localname if isinstance(x.tag, str) else ""
            if ln in ("docPr", "cNvPr"):
                ki += [x.get(a_) for a_ in ("name", "descr", "title") if x.get(a_)]
            elif ln == "bookmarkStart" and x.get(_w("name"), "").lower() not in ("_gobback",) \
                    and not x.get(_w("name"), "").startswith("_"):
                ki.append(x.get(_w("name")))
            elif ln in ("alias", "tag") and x.get(_w("val")):
                ki.append(x.get(_w("val")))
            elif ln == "hyperlink" and x.get(_w("tooltip")):
                ki.append(x.get(_w("tooltip")))
            elif ln == "listItem":                            # legördülő lista elemei (tartalomvezérlő)
                ki += [x.get(_w(a_)) for a_ in ("displayText", "value") if x.get(_w(a_))]
            elif ln in _URLAP_ELEMEK and x.get(_w("val")) and _urlapban(x):   # régi űrlapmezők adatai
                ki.append(x.get(_w("val")))
            elif ln == "instrText" and x.text and x.text.strip():             # mezőkódba írt szöveg
                ki += re.findall(r'"([^"]{3,})"', x.text)
            elif ln == "t" and x.tag == _MT and x.text and x.text.strip():   # egyenletbe írt szöveg
                ki.append(x.text)
    for n in [x for x in cs.reszek if re.fullmatch(WORD_RAJZ, x)]:
        el = cs.xml(n)
        ki += [x.text for x in el.iter() if isinstance(x.tag, str) and etree.QName(x).localname in ("t", "v") and x.text]
    if cs.van("word/styles.xml"):                            # csak az egyéni stílusok neve
        for st in cs.xml("word/styles.xml").iter(_w("style")):
            if st.get(_w("customStyle")) in ("1", "true"):
                nm = st.find(_w("name"))
                if nm is not None and nm.get(_w("val")): ki.append(nm.get(_w("val")))
    return [re.sub(r"[_]+", " ", x) for x in ki if x and x.strip()]


def _azonosito(x):
    x = re.sub(r"[^\w]+", "_", x).strip("_")
    return (x if x[:1].isalpha() else "K_" + x)[:40]


def _docx_extra_csere(cs, csere_szoveg, jelentes):
    db = Counter()
    def cs_(v): return csere_szoveg(v) if v else v
    for n in [x for x in cs.reszek if re.fullmatch(WORD_TORZS, x)]:
        el = cs.xml(n); valt = False
        konyvjelzo = {}
        for x in el.iter():
            if not isinstance(x.tag, str): continue
            ln = etree.QName(x).localname
            if ln in ("docPr", "cNvPr"):
                for a_ in ("name", "descr", "title"):
                    v = x.get(a_)
                    if v and cs_(v.replace("_", " ")) != v.replace("_", " "):
                        x.set(a_, cs_(v.replace("_", " ")).replace(" ", "_") if a_ == "name" else cs_(v))
                        db["kép neve/leírása"] += 1; valt = True
            elif ln == "bookmarkStart":
                v = x.get(_w("name"), "")
                if v and not v.startswith("_") and cs_(v.replace("_", " ")) != v.replace("_", " "):
                    uj = _azonosito(cs_(v.replace("_", " ")))
                    konyvjelzo[v] = uj; x.set(_w("name"), uj); db["könyvjelzőnév"] += 1; valt = True
            elif ln in ("alias", "tag") and x.get(_w("val")):
                v = x.get(_w("val"))
                if cs_(v) != v: x.set(_w("val"), cs_(v)); db["tartalomvezérlő címe"] += 1; valt = True
            elif ln == "hyperlink" and x.get(_w("tooltip")):
                v = x.get(_w("tooltip"))
                if cs_(v) != v: x.set(_w("tooltip"), cs_(v)); db["hivatkozás tooltipje"] += 1; valt = True
            elif ln == "listItem":
                for a_ in ("displayText", "value"):
                    v = x.get(_w(a_))
                    if v and cs_(v) != v: x.set(_w(a_), cs_(v)); db["legördülő lista eleme"] += 1; valt = True
            elif ln in _URLAP_ELEMEK and x.get(_w("val")) and _urlapban(x):
                v = x.get(_w("val"))
                if cs_(v) != v: x.set(_w("val"), cs_(v)); db["űrlapmező adata"] += 1; valt = True
            elif ln == "t" and x.tag == _MT and x.text:
                if cs_(x.text) != x.text: x.text = cs_(x.text); db["egyenlet szövege"] += 1; valt = True
        if konyvjelzo:                                    # a könyvjelzőre mutató hivatkozások is
            for x in el.iter(_w("hyperlink")):
                if x.get(_w("anchor")) in konyvjelzo: x.set(_w("anchor"), konyvjelzo[x.get(_w("anchor"))])
            for x in el.iter(_w("instrText")):
                for regi, uj in konyvjelzo.items():
                    if x.text and regi in x.text: x.text = x.text.replace(regi, uj)
        if valt: cs.ir(n, el)
    for n in [x for x in cs.reszek if re.fullmatch(WORD_RAJZ, x)]:
        el = cs.xml(n); valt = False
        for x in el.iter():
            if isinstance(x.tag, str) and etree.QName(x).localname in ("t", "v") and x.text:
                uj = cs_(x.text)
                if uj != x.text: x.text = uj; valt = True; db["diagram/SmartArt szövege"] += 1
        if valt: cs.ir(n, el)
    for k, v in db.items(): jelentes.append(f"Anonimizálva: {k} – {v} db")


def _kivagott_kepek(cs, jelentes):
    """Levágott (crop) képek: Word csak elrejti a levágott részt, a képfájlban megmarad – itt valóban levágjuk."""
    from PIL import Image
    hivatkozas = Counter(); munka = []
    for n in [x for x in cs.reszek if re.fullmatch(WORD_TORZS, x)]:
        rn = os.path.dirname(n) + "/_rels/" + os.path.basename(n) + ".rels"
        if rn not in cs.reszek: continue
        celok = {r.get("Id"): os.path.normpath(os.path.join(os.path.dirname(n), r.get("Target"))).replace("\\", "/")
                 for r in cs.xml(rn) if r.get("TargetMode") != "External"}
        el = cs.xml(n)
        for bf in el.iter():
            if not isinstance(bf.tag, str) or etree.QName(bf).localname != "blipFill": continue
            blip = bf.find(f"{{{A}}}blip"); sr = bf.find(f"{{{A}}}srcRect")
            if blip is None: continue
            m = celok.get(blip.get(f"{{{R}}}embed"))
            if m: hivatkozas[m] += 1
            if sr is not None and m: munka.append((n, m, {k: int(sr.get(k, "0")) for k in ("l", "t", "r", "b")}))
    db = 0; kihagyva = 0
    for n, m, v in munka:
        if hivatkozas[m] > 1 or m not in cs.reszek: kihagyva += 1; continue
        if max(v.values()) <= 0: continue
        k = Image.open(io.BytesIO(cs.reszek[m])); w, h = k.size
        l, t = w * max(0, v["l"]) / 100000, h * max(0, v["t"]) / 100000
        r, b = w * (1 - max(0, v["r"]) / 100000), h * (1 - max(0, v["b"]) / 100000)
        if r - l < 2 or b - t < 2: continue
        k = k.crop((int(l), int(t), int(r), int(b)))
        o = io.BytesIO(); k.save(o, k.format or "PNG" if k.format else "PNG"); cs.reszek[m] = o.getvalue()
        el = cs.xml(n)
        for sr in el.iter(f"{{{A}}}srcRect"):
            for kk in ("l", "t", "r", "b"):
                if sr.get(kk) and int(sr.get(kk)) > 0: del sr.attrib[kk]
        cs.ir(n, el); db += 1
    if db: jelentes.append(f"Levágott kép: a rejtett (levágott) rész ténylegesen eltávolítva – {db} db")
    if kihagyva: jelentes.append(f"Levágott kép, amelyet több helyen használnak – a levágott rész megmaradt, nézd át: {kihagyva} db")


def _mezo_csere(csere_szoveg, x):
    """Mezőkód: a névszavak külön is (MERGEFIELD Kovacs_Peter, C:\\Users\\kovacs.peter\\…), a felhasználói mappa neve mindig."""
    try: x = csere_szoveg(x, True)
    except TypeError: x = csere_szoveg(x)
    return re.sub(r"(?i)(\\+Users\\+)[^\\\"]+", lambda m: m.group(1) + "felhasznalo", x)


def docx_utofeldolgoz(ut, jelentes, csere_szoveg):
    """csere_szoveg(str)->str: a dokumentum kitakarási táblája szerinti csere (mezőkódokhoz, hivatkozásokhoz)."""
    cs = Csomag(ut)
    _tulajdonsagok(cs, "docx", jelentes)
    # beállítások: sablon útvonala, dokumentumváltozók, körlevél, szerkesztési azonosítók
    if cs.van("word/settings.xml"):
        el = cs.xml("word/settings.xml"); volt = []
        for t, nev in (("attachedTemplate", "csatolt sablon útvonala"), ("docVars", "dokumentumváltozók"),
                       ("mailMerge", "körlevél-adatforrás"), ("rsids", "szerkesztési azonosítók")):
            for x in list(el.iter(_w(t))):
                x.getparent().remove(x); volt.append(nev)
        cs.ir("word/settings.xml", el)
        if cs.torol(r"word/_rels/settings\.xml\.rels") or volt:
            jelentes.append("Eltávolítva: " + ", ".join(sorted(set(volt))))
    # mezőkódok és külső hivatkozások
    db = Counter()
    for n in [x for x in cs.reszek if re.fullmatch(WORD_TORZS, x)]:
        el = cs.xml(n); valt = False
        for x in el.iter(_w("instrText")):
            uj = EMAIL.sub(SEMLEGES_EMAIL, _mezo_csere(csere_szoveg, x.text or ""))
            if uj != x.text: x.text = uj; db["mezőkód"] += 1; valt = True
        for x in el.iter(_w("fldSimple")):
            v = x.get(_w("instr"), ""); uj = EMAIL.sub(SEMLEGES_EMAIL, _mezo_csere(csere_szoveg, v))
            if uj != v: x.set(_w("instr"), uj); db["mezőkód"] += 1; valt = True
        # beágyazott objektumok (OLE: teljes Excel-tábla, Word-dokumentum stb.)
        for x in list(el.iter(_w("object"))):
            r = x.getparent(); r.remove(x); db["beágyazott objektum"] += 1; valt = True
        if valt: cs.ir(n, el)
    for rn in [x for x in cs.reszek if x.endswith(".rels")]:
        el = cs.xml(rn); valt = False
        for rel in el:
            if rel.get("TargetMode") == "External" and "hyperlink" in rel.get("Type", ""):
                t = rel.get("Target", ""); uj = _url_csere(t, csere_szoveg)
                if uj != t: rel.set("Target", uj); db["hivatkozás címe"] += 1; valt = True
        if valt: cs.ir(rn, el)
    if cs.torol(r"word/embeddings/.*"): db["beágyazott fájl"] += 1
    cs.torol(r"word/glossary/.*")
    for minta, nev in ((r"word/printerSettings/.*", "nyomtatóbeállítás (nyomtató és szerver neve)"),
                       (r"(word/)?webextensions/.*", "Office-bővítmények adatai"),
                       (r"word/ink/.*", "kézírásos (tinta) jegyzetek"),
                       (r"word/vbaProject\.bin|word/vbaData\.xml", "makrók (VBA)")):
        if cs.torol(minta): jelentes.append(f"Eltávolítva: {nev}")
    if cs.van("word/settings.xml"):                         # dokumentumazonosítók
        el = cs.xml("word/settings.xml"); valt = False
        for x in list(el.iter()):
            if isinstance(x.tag, str) and etree.QName(x).localname == "docId":
                x.getparent().remove(x); valt = True
        if valt: cs.ir("word/settings.xml", el); jelentes.append("Eltávolítva: dokumentumazonosító (docId)")
    rs = 0                                                   # szerkesztési azonosítók (rsid) az összes részben
    for n in [x for x in cs.reszek if re.fullmatch(WORD_TORZS + r"|word/(styles|numbering)\.xml", x)]:
        el = cs.xml(n); valt = False
        for x in el.iter():
            for a_ in [a_ for a_ in x.attrib if "rsid" in a_.lower()]:
                del x.attrib[a_]; valt = True; rs += 1
        if valt: cs.ir(n, el)
    if cs.van("word/styles.xml"):                            # egyéni stílusnevekben lévő név
        el = cs.xml("word/styles.xml"); valt = 0
        for x in el.iter(_w("name"), _w("aliases")):
            v = x.get(_w("val"), ""); uj = csere_szoveg(v)
            if uj != v: x.set(_w("val"), uj); valt += 1
        if valt: cs.ir("word/styles.xml", el); jelentes.append(f"Anonimizálva: stílusnév – {valt} db")
    _docx_extra_csere(cs, csere_szoveg, jelentes)
    _kivagott_kepek(cs, jelentes)
    for k, v in db.items(): jelentes.append(f"Anonimizálva / eltávolítva: {k} – {v} db")
    _beagyazott_kepek(cs, jelentes)
    cs.ment(ut)


def xlsx_utofeldolgoz(ut, jelentes):
    cs = Csomag(ut)
    _tulajdonsagok(cs, "xlsx", jelentes)
    if cs.torol(r"xl/(persons/.*|threadedComments/.*)"):
        jelentes.append("Eltávolítva: szálas megjegyzések és szerzőik")
    _beagyazott_kepek(cs, jelentes)
    cs.ment(ut)

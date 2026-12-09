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


def _w(tag): return f"{{{W}}}{tag}"


# ---------------------------------------------------------------- csomagkezelés
class Csomag:
    """Egy OOXML-csomag a memóriában: részek olvasása, írása, törlése (a hivatkozásokkal együtt)."""

    def __init__(self, ut):
        with zipfile.ZipFile(ut) as z:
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


def kep_metaadat_nelkul(adat, kit):
    """Kép újrakódolása metaadat nélkül (EXIF, XMP, IPTC, PNG-szöveg, beágyazott előnézet).
    Visszaad: (új bájtok, eltávolított adatok listája)."""
    from PIL import Image, ImageOps
    k = Image.open(io.BytesIO(adat))
    volt = []
    ex = k.getexif()
    if ex:
        nevek = {0x013B: "szerző", 0x8298: "szerzői jog", 0x010E: "leírás", 0x010F: "gyártó", 0x0110: "típus",
                 0x0132: "dátum", 0x0131: "szoftver"}
        volt += [v for t, v in nevek.items() if t in ex]
        if ex.get_ifd(0x8825): volt.append("GPS-koordináta")
        if ex.get_ifd(0x8769): volt.append("felvételi adatok (sorozatszám, időpont)")
        if not volt: volt.append("EXIF")
    if any(k_ in k.info for k_ in ("xmp", "XML:com.adobe.xmp")): volt.append("XMP")
    if k.format == "PNG" and any(isinstance(v, str) for v in k.info.values()): volt.append("PNG-szövegmezők")
    if not volt: return adat, []
    k = ImageOps.exif_transpose(k)
    fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "tif": "TIFF", "tiff": "TIFF", "bmp": "BMP",
           "webp": "WEBP", "gif": "GIF"}.get(kit.lower().lstrip("."), k.format or "PNG")
    if fmt == "JPEG" and k.mode not in ("RGB", "L"): k = k.convert("RGB")
    ki = io.BytesIO()
    k.save(ki, fmt, **({"quality": 95} if fmt in ("JPEG", "WEBP") else {}))
    return ki.getvalue(), volt


def _beagyazott_kepek(cs, jelentes):
    db = Counter()
    for n in list(cs.reszek):
        if re.match(r"(word|xl|ppt)/media/", n) and n.lower().endswith(KEP_KIT):
            try:
                uj, volt = kep_metaadat_nelkul(cs.reszek[n], os.path.splitext(n)[1])
            except Exception:
                continue
            if volt:
                cs.reszek[n] = uj
                for v in volt: db[v] += 1
    if db: jelentes.append("Eltávolítva a beágyazott képekből: " + ", ".join(f"{k} ({v})" for k, v in db.items()))


def _url_csere(url, csere_szoveg):
    if url.lower().startswith("mailto:"): return "mailto:" + SEMLEGES_EMAIL
    uj = EMAIL.sub(SEMLEGES_EMAIL, url)
    return uj if uj == url and csere_szoveg(url) == url else "https://example.invalid/"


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
            uj = EMAIL.sub(SEMLEGES_EMAIL, csere_szoveg(x.text or ""))
            if uj != x.text: x.text = uj; db["mezőkód"] += 1; valt = True
        for x in el.iter(_w("fldSimple")):
            v = x.get(_w("instr"), ""); uj = EMAIL.sub(SEMLEGES_EMAIL, csere_szoveg(v))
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

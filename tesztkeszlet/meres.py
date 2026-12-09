"""Mérés a magyar tesztkészleten: kiszivárgás, felismerési arány, téves találat, álnév-következetesség.

Futtatás (a program mappájából):  python tesztkeszlet/meres.py
Előtte egyszer:                    python tesztkeszlet/generalo.py
Szkennelt PDF-hez Tesseract kell magyar nyelvi adattal (TESSDATA_PREFIX vagy TESSERACT).

A mérés a kész kimeneti fájlt olvassa vissza (PDF-nél szövegréteg + OCR), és abban keresi
a címkézett eredeti adatokat. Ami a kimenetben megtalálható, az kiszivárgott.
"""
import io, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata

ITT = os.path.dirname(os.path.abspath(__file__))
PROG = os.path.dirname(ITT)
sys.path.insert(0, PROG)

import dokumentumok as D  # noqa: E402
from feldolgozo import feldolgoz  # noqa: E402
from motor import ALAP_BE, ALTALANOS_A, Motor, alap  # noqa: E402

EREDM = os.path.join(ITT, "eredmenyek")


# ---------------------------------------------------------------- kimenet visszaolvasása
def qr_szoveg(kep):
    """QR-kódok tartalma a képen (OpenCV)."""
    try:
        import cv2, numpy as np
        ok, adat, _, _ = cv2.QRCodeDetector().detectAndDecodeMulti(np.array(kep.convert("RGB")))
        return " ".join(a for a in (adat or []) if a) if ok else ""
    except Exception:
        return ""


def ocr(kep):
    tess = D.tesseract_utvonal()
    if not tess: return qr_szoveg(kep)
    return " ".join(w for w, *_ in D.ocr_szavak(kep, tess)) + " " + qr_szoveg(kep)


def kep_adatok(kep_vagy_ut):
    """Egy kép minden olvasható adata: EXIF/XMP/PNG-szöveg + OCR. GPS esetén jelölő szó."""
    from PIL import Image
    nyers = open(kep_vagy_ut, "rb").read() if isinstance(kep_vagy_ut, str) else kep_vagy_ut.getvalue()
    k = Image.open(io.BytesIO(nyers))
    r = [nyers.decode("utf-8", "ignore"), nyers.decode("latin-1")]       # szövegmezők, fájlvégi adat
    r += [str(v) for v in k.info.values() if isinstance(v, (str, bytes))]
    ex = k.getexif()
    r += [str(v) for v in ex.values()]
    for ifd in (0x8769, 0x8825):
        try: r += [str(v) for v in ex.get_ifd(ifd).values()]
        except Exception: pass
    if ex.get_ifd(0x8825): r.append("GPSINFO_BENT")
    r.append(ocr(k.convert("RGB")))
    return "\n".join(r)


def csomag_szoveg(ut):
    """OOXML (docx/xlsx): minden XML-rész szövege és attribútumértéke, valamint a beágyazott képek adatai."""
    import html, zipfile
    r = []
    with zipfile.ZipFile(ut) as z:
        for n in z.namelist():
            b = z.read(n)
            if n.endswith((".xml", ".rels", ".vml")):
                x = b.decode("utf-8", "replace")
                x = re.sub(r"<[^>]*>", lambda m: " " + " ".join(re.findall(r'"([^"]*)"', m.group(0))) + " ", x)
                r.append(html.unescape(x))
            elif n.lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff")):
                try: r.append(kep_adatok(io.BytesIO(b)))
                except Exception: pass
            else:                                   # bináris rész (pl. nyomtatóbeállítás): UTF-16 és Latin-1 szöveg
                r.append(b.decode("utf-16-le", "ignore")); r.append(b.decode("latin-1"))
    return "\n".join(r)


def kimenet_szoveg(ut):
    kit = os.path.splitext(ut)[1].lower()
    fajlnev = os.path.splitext(os.path.basename(ut))[0].replace("_", " ")
    return fajlnev + "\n" + _kimenet_szoveg(ut, kit)


def _kimenet_szoveg(ut, kit):
    if kit in (".docx", ".xlsx", ".xlsm"):
        return csomag_szoveg(ut)
    if kit in (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"):
        return kep_adatok(ut)
    if kit == ".docx":
        import docx
        d = docx.Document(ut); r = [p.text for p in d.paragraphs]
        for t in d.tables:
            for sor in t.rows: r += [c.text for c in sor.cells]
        for s in d.sections:
            for hf in (s.header, s.footer, s.first_page_header, s.first_page_footer):
                r += [p.text for p in hf.paragraphs]
        return "\n".join(r)
    if kit in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(ut); r = []
        for ws in wb.worksheets:
            r.append(ws.title)
            for sor in ws.iter_rows(values_only=True):
                r += [str(c) for c in sor if c is not None]
        return "\n".join(r)
    if kit == ".pdf":
        import pypdfium2 as pdfium
        p = pdfium.PdfDocument(ut); r = [str(v) for v in p.get_metadata_dict().values()]
        nyers = open(ut, "rb").read()
        r.append(nyers.decode("latin-1"))
        r += [m.decode("utf-16-be", "ignore") for m in re.findall(rb"\xfe\xff((?:[\x00-\xff][\x00-\xff])+?)\)", nyers)]
        for o in p:
            r.append(o.get_textpage().get_text_range())
            r.append(ocr(o.render(scale=200 / 72).to_pil()))
        p.close()
        return "\n".join(r)
    return open(ut, encoding="utf-8-sig", errors="replace").read()


# ---------------------------------------------------------------- összevetés
def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip().lower()


def norm_atfed(s):
    return norm(s.replace("_", " "))


def szamjegyek(s):
    return re.sub(r"\D", "", s)


def kiszivargott(cimke, szoveg_n, szoveg_d, szoveg_eredeti=""):
    v = cimke["szoveg"]
    if "GPS" in cimke.get("hely", ""):
        return "gpsinfo_bent" in szoveg_n
    if "dátumcella" in cimke.get("hely", ""):
        return re.search(r"(?<!\d)" + re.escape(v) + r"(?!\d)", szoveg_n) is not None
    if cimke["kategoria"] in ("SZEMÉLY", "CÉG"):
        # névrészenként is: a „Molnár Gábortól” akkor is kiszivárgott, ha csak a „Gábortól” maradt meg;
        # cégnévnél a legalább 5 betűs, nem általános szavak számítanak
        minh = 3 if cimke["kategoria"] == "SZEMÉLY" else 5
        szavak = [w for w in re.findall(r"[^\s.,;:()_]+", v) if w[:1].isupper() and len(w) >= minh
                  and alap(w).strip(".") not in ALTALANOS_A]
        ered = re.sub(r"\s+", " ", unicodedata.normalize("NFC", szoveg_eredeti))
        if any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", ered) for w in szavak):
            return True
    if cimke["kategoria"] in ("AZONOSÍTÓ", "ELÉRHETŐSÉG") and len(szamjegyek(v)) >= 6 and "@" not in v:
        return szamjegyek(v) in szoveg_d
    if cimke.get("hely") and len(v) >= 6:      # rejtett helyen (útvonal, definiált név) részszóként is számít
        return norm(v) in szoveg_n
    return re.search(r"(?<!\w)" + re.escape(norm(v)) + r"(?!\w)", szoveg_n) is not None


def atfed(a, b):
    da, db = szamjegyek(a), szamjegyek(b)
    if len(da) >= 6 and len(db) >= 6 and (da in db or db in da):
        return True   # azonosító, telefonszám: a számjegyek döntenek (OCR-eltérés a jelekben)
    a, b = norm_atfed(a).strip(" .,:;"), norm_atfed(b).strip(" .,:;")
    return bool(a) and bool(b) and (a in b or b in a)


def legjobb_alnev(tabla, szoveg, kategoria):
    """A címke álneve: a pontosan egyező kitakarásé, ennek híján a leghosszabb átfedőé (azonos kategóriában)."""
    tabla = {k: e for k, e in tabla.items() if e["kategoria"] == kategoria} or tabla
    v = norm(szoveg).strip(" .,:;")
    pontos = [e["alnev"] for e in tabla.values() if norm(e["eredeti"]).strip(" .,:;") == v]
    if pontos: return sorted(set(pontos))
    atfedok = sorted((e for e in tabla.values() if atfed(e["eredeti"], szoveg)), key=lambda e: -len(e["eredeti"]))
    return [atfedok[0]["alnev"]] if atfedok else []


# ---------------------------------------------------------------- futtatás
def main():
    adat = json.load(open(os.path.join(ITT, "cimkek.json"), encoding="utf-8"))
    os.makedirs(EREDM, exist_ok=True)
    t0 = time.time()
    motor = Motor(naplo=lambda *a: None)
    betoltes = time.time() - t0

    elkapott = {}
    eredeti = Motor.dokumentum
    def figyelo(self, szeg, kat, naplo=print):
        tal, tabla = eredeti(self, szeg, kat, naplo); elkapott["tabla"] = tabla; return tal, tabla
    Motor.dokumentum = figyelo

    dokok, osszes, tultakart, egyeb = [], [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        for f in adat["fajlok"]:
            ut = os.path.join(ITT, "fajlok", f["fajl"])
            cimkek = [c for c in adat["cimkek"] if c["dok"] == f["dok"]]
            t = time.time(); elkapott.clear(); hiba = None
            try:
                cel, _, _ = feldolgoz(motor, ut, os.path.join(tmp, f["dok"]), set(ALAP_BE), lambda *a: None)
            except Exception as ex:              # nem támogatott vagy hibás: az eredeti fájl számít kimenetnek
                hiba, cel = str(ex), ut
            ido = time.time() - t
            ki = kimenet_szoveg(cel)
            marad = [c for c in cimkek if c.get("marad")]; cimkek = [c for c in cimkek if not c.get("marad")]
            for c in marad:                       # aminek meg kell maradnia: megvan-e, és a szivárgáskeresésből kivéve
                tultakart.append(f"{f['dok']}: {c['szoveg']}") if c["szoveg"] not in ki else None
                ki = ki.replace(c["szoveg"], " ")
            if f.get("kep_megmarad") and cel.endswith(".docx"):
                import zipfile
                if b"<w:drawing" not in zipfile.ZipFile(cel).read("word/document.xml"): egyeb.append(f"{f['dok']}: a kép eltűnt a dokumentumból")
            kin, kid = norm(ki), szamjegyek(ki)
            tabla = elkapott.get("tabla", {})
            # kiszivárgás címkénként
            for c in cimkek:
                c = dict(c); c["kiszivargott"] = kiszivargott(c, kin, kid, ki)
                c["alnevek"] = legjobb_alnev(tabla, c["szoveg"], c["kategoria"])
                osszes.append(c)
            # téves találat: olyan kitakarás, amely egyik címkével sem fed át
            teves = [e["eredeti"] for e in tabla.values() if not any(atfed(e["eredeti"], c["szoveg"]) for c in cimkek)]
            dokok.append({"dok": f["dok"], "tipus": f["tipus"], "ido_s": round(ido, 1), "kitakart_elem": len(tabla),
                          "teves": teves, "hiba": hiba})
            print(f"  {f['dok']}: {ido:.1f} s, {len(tabla)} elem, {len(teves)} téves" + (f"  HIBA: {hiba}" if hiba else ""))

    Motor.dokumentum = eredeti
    # összesítés
    ismert = [c for c in osszes if c.get("hely")]
    fo = [c for c in osszes if not c.get("hely")]
    kat = {}
    for c in fo:
        k = kat.setdefault(c["kategoria"], {"ossz": 0, "kiszivargott": 0})
        k["ossz"] += 1; k["kiszivargott"] += c["kiszivargott"]
    # következetesség: entitásonként (dokumentumon belül) egyetlen álnév
    ent = {}
    for c in fo:
        if c["kategoria"] != "SZEMÉLY" or c["kiszivargott"]: continue
        ent.setdefault((c["dok"], c["entitas"]), []).append(c)
    tobbalaku = {k: v for k, v in ent.items() if len({x["szoveg"] for x in v}) > 1}
    kovetkezetes = [k for k, v in tobbalaku.items() if len({a for x in v for a in x["alnevek"]}) == 1]
    teves_db = sum(len(d["teves"]) for d in dokok)
    kitakart_db = sum(d["kitakart_elem"] for d in dokok)
    eredmeny = {
        "datum": time.strftime("%Y-%m-%d %H:%M"),
        "modell_betoltes_s": round(betoltes, 1),
        "cimkek": len(fo),
        "kiszivargott": sum(c["kiszivargott"] for c in fo),
        "kategoriak": {k: {**v, "felismeres_%": round(100 * (1 - v["kiszivargott"] / v["ossz"]), 1)} for k, v in kat.items()},
        "teves_talalat": {"db": teves_db, "kitakart_elem": kitakart_db,
                          "arany_%": round(100 * teves_db / max(1, kitakart_db), 1)},
        "kovetkezetesseg": {"tobbalaku_szemely": len(tobbalaku), "egy_alnev": len(kovetkezetes),
                            "hibas": [f"{k[0]}/{k[1]}: " + " | ".join(f"{x['szoveg']}→{','.join(x['alnevek']) or '–'}" for x in v)
                                      for k, v in tobbalaku.items() if k not in kovetkezetes]},
        "tultakaras": tultakart, "egyeb_hiba": egyeb,
        "ismert_hianyossagok": [{"dok": c["dok"], "hely": c["hely"], "szoveg": c["szoveg"],
                                 "kiszivargott": c["kiszivargott"]} for c in ismert],
        "kiszivargott_reszletek": [f"{c['dok']}: [{c['kategoria']}] {c['szoveg']!r}" for c in fo if c["kiszivargott"]],
        "dokumentumok": dokok,
    }
    elozo_ut = os.path.join(EREDM, "utolso.json")
    elozo = json.load(open(elozo_ut, encoding="utf-8")) if os.path.exists(elozo_ut) else None
    nev = os.path.join(EREDM, "meres_" + time.strftime("%Y%m%d_%H%M") + ".json")
    for p in (nev, elozo_ut):
        json.dump(eredmeny, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    kiir(eredmeny, elozo)


def kiir(e, elozo):
    def valt(ut, ertek):
        if not elozo: return ""
        v = elozo
        for k in ut:
            v = v.get(k) if isinstance(v, dict) else None
        return "" if v is None or v == ertek else f" (előző: {v})"
    print(f"\nMérés {e['datum']} – {e['cimkek']} címke")
    print(f"Kiszivárgott a kimenetben: {e['kiszivargott']}{valt(['kiszivargott'], e['kiszivargott'])}")
    for k, v in sorted(e["kategoriak"].items()):
        print(f"  {k:12} {v['ossz'] - v['kiszivargott']:3}/{v['ossz']:<3} {v['felismeres_%']:5}%"
              f"{valt(['kategoriak', k, 'felismeres_%'], v['felismeres_%'])}")
    t = e["teves_talalat"]
    print(f"Téves találat: {t['db']}/{t['kitakart_elem']} ({t['arany_%']}%){valt(['teves_talalat', 'arany_%'], t['arany_%'])}")
    k = e["kovetkezetesseg"]
    print(f"Több alakban szereplő személy egy álnévvel: {k['egy_alnev']}/{k['tobbalaku_szemely']}"
          f"{valt(['kovetkezetesseg', 'egy_alnev'], k['egy_alnev'])}")
    for h in k["hibas"]: print("   ", h)
    print("Kiszivárgott:"); [print("   ", r) for r in e["kiszivargott_reszletek"]]
    print(f"Túltakarás (köznév, amelynek meg kellett volna maradnia): {len(e.get('tultakaras', []))}", *e.get("tultakaras", []), sep="\n    ")
    if e.get("egyeb_hiba"): print("Egyéb hiba:", *e["egyeb_hiba"], sep="\n    ")
    rh = e["ismert_hianyossagok"]
    print(f"Rejtett és különleges helyek: {sum(not i['kiszivargott'] for i in rh)}/{len(rh)} kitakarva")
    for i in rh:
        print(f"    {'KISZIVÁRGOTT' if i['kiszivargott'] else 'rendben     '}  {i['dok']} – {i['hely']}: {i['szoveg']}")


if __name__ == "__main__":
    main()

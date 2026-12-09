"""Mérés a magyar tesztkészleten: kiszivárgás, felismerési arány, téves találat, álnév-következetesség.

Futtatás (a program mappájából):  python tesztkeszlet/meres.py
Előtte egyszer:                    python tesztkeszlet/generalo.py
Szkennelt PDF-hez Tesseract kell magyar nyelvi adattal (TESSDATA_PREFIX vagy TESSERACT).

A mérés a kész kimeneti fájlt olvassa vissza (PDF-nél szövegréteg + OCR), és abban keresi
a címkézett eredeti adatokat. Ami a kimenetben megtalálható, az kiszivárgott.
"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata

ITT = os.path.dirname(os.path.abspath(__file__))
PROG = os.path.dirname(ITT)
sys.path.insert(0, PROG)

import dokumentumok as D  # noqa: E402
from feldolgozo import feldolgoz  # noqa: E402
from motor import ALAP_BE, Motor  # noqa: E402

EREDM = os.path.join(ITT, "eredmenyek")


# ---------------------------------------------------------------- kimenet visszaolvasása
def ocr(kep):
    tess = D.tesseract_utvonal()
    if not tess: return ""
    return " ".join(w for w, *_ in D.ocr_szavak(kep, tess))


def kimenet_szoveg(ut):
    kit = os.path.splitext(ut)[1].lower()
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
        p = pdfium.PdfDocument(ut); r = []
        for o in p:
            r.append(o.get_textpage().get_text_range())
            r.append(ocr(o.render(scale=200 / 72).to_pil()))
        p.close()
        return "\n".join(r)
    return open(ut, encoding="utf-8-sig", errors="replace").read()


# ---------------------------------------------------------------- összevetés
def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip().lower()


def szamjegyek(s):
    return re.sub(r"\D", "", s)


def kiszivargott(cimke, szoveg_n, szoveg_d, szoveg_eredeti=""):
    v = cimke["szoveg"]
    if cimke["kategoria"] == "SZEMÉLY":
        # névrészenként is: a „Molnár Gábortól” akkor is kiszivárgott, ha csak a „Gábortól” maradt meg
        szavak = [w for w in re.findall(r"[^\s.,;:()]+", v) if w[:1].isupper() and len(w) >= 3]
        ered = re.sub(r"\s+", " ", unicodedata.normalize("NFC", szoveg_eredeti))
        if any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", ered) for w in szavak):
            return True
    if cimke["kategoria"] in ("AZONOSÍTÓ", "ELÉRHETŐSÉG") and len(szamjegyek(v)) >= 6 and "@" not in v:
        return szamjegyek(v) in szoveg_d
    return re.search(r"(?<!\w)" + re.escape(norm(v)) + r"(?!\w)", szoveg_n) is not None


def atfed(a, b):
    da, db = szamjegyek(a), szamjegyek(b)
    if len(da) >= 6 and len(db) >= 6 and (da in db or db in da):
        return True   # azonosító, telefonszám: a számjegyek döntenek (OCR-eltérés a jelekben)
    a, b = norm(a).strip(" .,:;"), norm(b).strip(" .,:;")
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

    dokok, osszes = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for f in adat["fajlok"]:
            ut = os.path.join(ITT, "fajlok", f["fajl"])
            cimkek = [c for c in adat["cimkek"] if c["dok"] == f["dok"]]
            t = time.time()
            cel, _, _ = feldolgoz(motor, ut, os.path.join(tmp, f["dok"]), set(ALAP_BE), lambda *a: None)
            ido = time.time() - t
            ki = kimenet_szoveg(cel); kin, kid = norm(ki), szamjegyek(ki)
            tabla = elkapott.get("tabla", {})
            # kiszivárgás címkénként
            for c in cimkek:
                c = dict(c); c["kiszivargott"] = kiszivargott(c, kin, kid, ki)
                c["alnevek"] = legjobb_alnev(tabla, c["szoveg"], c["kategoria"])
                osszes.append(c)
            # téves találat: olyan kitakarás, amely egyik címkével sem fed át
            teves = [e["eredeti"] for e in tabla.values() if not any(atfed(e["eredeti"], c["szoveg"]) for c in cimkek)]
            dokok.append({"dok": f["dok"], "tipus": f["tipus"], "ido_s": round(ido, 1), "kitakart_elem": len(tabla),
                          "teves": teves})
            print(f"  {f['dok']}: {ido:.1f} s, {len(tabla)} elem, {len(teves)} téves")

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
    print("Excel különleges helyek (munkalapnév, számcella):"); [print(f"    {i['dok']} {i['hely']}: {'KISZIVÁRGOTT' if i['kiszivargott'] else 'kitakarva'}")
                                   for i in e["ismert_hianyossagok"]]


if __name__ == "__main__":
    main()

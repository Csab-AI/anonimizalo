"""Egy fájl teljes útja: beolvasás → rejtett adatok előkészítése → felismerés → kitakarás → rejtett adatok
tisztítása → a kimenet visszaolvasása (ellenőrzés) → kitakarási lista. A kimeneti fájl neve is anonimizált."""
import os, re, shutil, subprocess, tempfile, zipfile

import dokumentumok as D
import tisztito as T
import visszaallit as V
from motor import ALTALANOS_A, Motor, alap, helyettesito


# ---------------------------------------------------------------- ismert adatok keresése tetszőleges szövegben
def ismert_keres(tabla, x, szavankent=False):
    """A táblában lévő (már kitakart) adatok előfordulásai egy szövegben: [(a, b, helyettesítő)].
    Ékezet- és kisbetű-független; a szóközt aláhúzás, pont vagy sortörés is helyettesítheti (Kovacs_Peter).
    szavankent: a név- és cégnevek egyes nagybetűs szavai is (pl. fájlnévben csak „Omega”)."""
    if not x: return []
    parok, csak_nagy = {}, set()
    for e in tabla.values():
        h = helyettesito(dict(e, rag=""))
        for v in (e["eredeti"], e.get("alap", "")):
            v = alap(v).strip(" .,:;")
            if len(v) >= 4:
                parok.setdefault(v, h)
                if " " not in v and e["kategoria"] in ("SZEMÉLY", "CÉG", "CÍM") and e["eredeti"][:1].isupper(): csak_nagy.add(v)
        if szavankent and e["kategoria"] in ("SZEMÉLY", "CÉG"):   # csak a nagybetűs névszavak
            for w in re.findall(r"[^\W\d_]{4,}", e["eredeti"]):
                if w[0].isupper() and alap(w) not in ALTALANOS_A: parok.setdefault(alap(w), h)
    xa = alap(x); talalat = []
    for v in sorted(parok, key=len, reverse=True):
        rx = r"(?<![^\W_])" + r"[\s_.\-]+".join(re.escape(w) for w in v.split()) + r"(?![^\W_])"
        for m in re.finditer(rx, xa):
            if not szavankent and v in csak_nagy and not x[m.start()].isupper(): continue
            if not any(m.start() < b and m.end() > a for a, b, _ in talalat):
                talalat.append((m.start(), m.end(), parok[v]))
    return sorted(talalat)


def szoveg_csere(tabla, x, szavankent=False):
    """Fájlnévben, mezőkódban, hivatkozásban, képletben a dokumentumban már kitakart adatok cseréje."""
    for a, b, h in reversed(ismert_keres(tabla, x, szavankent)):
        x = x[:a] + h + x[b:]
    return x


def _fajlnev(motor, nev, tabla, kategoriak):
    """A kimeneti fájl neve: a dokumentumban talált adatok (és szavaik) kicserélve, valamint a fájlnévben
    talált személynevek és a szabállyal felismert adatok. Cég-, helynevet és azonosítót a fájlnévben a modellel
    nem keresünk, mert a rövid, tagolatlan nevekben sok a téves találat."""
    szoveg = nev.replace("_", " ")
    fogad = {"SZEMÉLY", "ELÉRHETŐSÉG", "AZONOSÍTÓ"} & set(kategoriak)
    tal = [j for j in motor.felismer(szoveg, fogad)[0] if "R" in j[3] or (j[2] == "SZEMÉLY" and j[4] >= 0.8)]
    ki, ut = [], 0
    for a, b, k, f, sc in tal:
        e = Motor.tabla_bovit(tabla, k, szoveg[a:b], "F", sc)
        ki += [szoveg[ut:a], helyettesito(dict(e, rag=""))]; ut = b
    uj = "".join(ki + [szoveg[ut:]])
    uj = szoveg_csere(tabla, uj, szavankent=True).replace(" ", "_")
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", uj).strip("._") or "dokumentum"


def _egyedi(ut):
    """Nem ír felül meglévő kimenetet: név, név_2, név_3 …"""
    if not os.path.exists(ut): return ut
    alapn, kit = os.path.splitext(ut); n = 2
    while os.path.exists(f"{alapn}_{n}{kit}"): n += 1
    return f"{alapn}_{n}{kit}"


# ---------------------------------------------------------------- régi formátumok
REGI = {".doc": "docx", ".rtf": "docx", ".odt": "docx", ".xls": "xlsx", ".ods": "xlsx"}


def libreoffice():
    for j in (shutil.which("soffice"), shutil.which("libreoffice"),
              r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if j and os.path.exists(j): return j
    return None


def regi_atalakit(ut, mappa, naplo):
    """Régi vagy más irodai formátum (.doc, .xls, .rtf, .odt, .ods) átalakítása .docx/.xlsx-re a helyben
    telepített LibreOffice-szal. A fájl nem hagyja el a gépet."""
    so = libreoffice()
    kit = os.path.splitext(ut)[1].lower()
    if not so:
        raise RuntimeError(f"A(z) {kit} formátumhoz LibreOffice kell (ingyenes), vagy mentsd el a fájlt "
                           f".{REGI[kit]} formátumban, és azt töltsd be.")
    naplo(f"{kit} átalakítása .{REGI[kit]} formátumra (LibreOffice, helyben)…")
    subprocess.run([so, "--headless", "--norestore", "--convert-to", REGI[kit], "--outdir", mappa, ut],
                   capture_output=True, timeout=300,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    cel = os.path.join(mappa, os.path.splitext(os.path.basename(ut))[0] + "." + REGI[kit])
    if not os.path.exists(cel): raise RuntimeError(f"Nem sikerült átalakítani: {os.path.basename(ut)}")
    return cel


# ---------------------------------------------------------------- kimenet visszaolvasása (PDF)
def _fedo_maszk(meret, dobozok, lepes=4, tagitas=3):
    import numpy as np
    W, H = meret
    m = np.zeros((H // lepes + 2, W // lepes + 2), dtype=bool)
    for x0, y0, x1, y1 in dobozok:
        m[max(0, int(y0 - tagitas)) // lepes:int(y1 + tagitas) // lepes + 1,
          max(0, int(x0 - tagitas)) // lepes:int(x1 + tagitas) // lepes + 1] = True
    return m


def _oldal_ellenorzes(motor, o, kep, takart, tabla, kategoriak):
    """A kitakart oldalkép visszaolvasása szövegfelismeréssel.
    1) Ha a táblában szereplő adat még olvasható, kitakarja (pl. rossz helyre került doboz).
    2) Szöveges oldalon a szövegrétegben nem szereplő szöveget (kép, körvonalazott betű) felismerteti.
    Visszaad: (utólag kitakart ismert adat db, új találat db) vagy None, ha nincs Tesseract."""
    from PIL import ImageDraw
    # Tervlapon a kép már eleve nagy felbontású (nagyítás nélkül is olvasható), és a rajz vonalait, méretszámait a
    # felismerő „szövegnek” olvassa: itt csak a már ismert adatok maradékát keressük, a szövegréteget nem vetjük össze.
    r = D.kep_ocr(kep, nagyitas=1.0 if o.get("rajzlap") else 1.5)
    if r is None: return None
    sz, dob = r
    ocr_pont = D.OCR_ALLAPOT["pont"]
    d = ImageDraw.Draw(kep); maradt = uj = 0
    def takar(a, b, felirat):
        for x0, y0, x1, y1 in D._sor_dobozok(dob, a, b):
            d.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill="black")
            D._felirat(d, x0 - 2, y0 - 2, x1 + 2, y1 + 2, felirat)
    for a, b, h in ismert_keres(tabla, sz):
        takar(a, b, h); maradt += 1
    # azonosítók, telefonszámok: a számjegyek sorozata alapján (az OCR a tagolást másképp adhatja vissza)
    for e in tabla.values():
        jegy = re.sub(r"\D", "", e["eredeti"])
        if e["kategoria"] in ("AZONOSÍTÓ", "ELÉRHETŐSÉG") and len(jegy) >= 7 and "@" not in e["eredeti"]:
            for m in re.finditer(r"(?<!\d)" + r"[\s\-/.()]{0,3}".join(jegy) + r"(?!\d)", sz):
                takar(m.start(), m.end(), e["alnev"]); maradt += 1
    if not o["szkennelt"] and not o.get("rajzlap"):
        # Ami a kitakarás után még olvasható, azt összevetjük a szövegréteggel. Ahol a látható szó nincs benne a
        # szövegrétegben (kép, görbévé alakított betű, hibás karaktertábla, a láthatótól eltérő rejtett réteg),
        # ott a szövegréteg alapján készült kitakarásban nem bízunk: a látott szöveget ismertetjük fel.
        norm = lambda w: re.sub(r"[\W_]+", "", alap(w))
        reteg = {norm(w) for w in re.findall(r"\S+", " ".join(o["szk"][:1]))} - {""}
        retegbetuk = "".join(sorted(reteg))
        tk = _fedo_maszk(kep.size, list(takart), tagitas=1)
        tm = _fedo_maszk(kep.size, list(o["szovegdobozok"]))
        lathato, idegen = [], set()
        for m in re.finditer(r"\S+", sz):
            bb = dob[m.start()]
            if bb is None: continue
            cx, cy = int((bb[0] + bb[2]) / 2) // 4, int((bb[1] + bb[3]) / 2) // 4
            if not (0 <= cy < tk.shape[0] and 0 <= cx < tk.shape[1]) or tk[cy, cx]: continue   # már kitakart helyen
            w = m.group(0); n = norm(w)
            lathato.append((w, bb, 0, sz.count("\n", 0, m.start())))
            if len(n) >= 2 and (not tm[cy, cx] or (len(n) >= 3 and n not in reteg and n not in retegbetuk)):
                idegen.add(len(lathato) - 1)
        erdemi = [i for i, x in enumerate(lathato) if len(norm(x[0])) >= 3]
        elteres = len([i for i in erdemi if i in idegen]) / max(1, len(erdemi))
        megbizhatatlan = len(erdemi) >= 8 and elteres >= 0.3 and ocr_pont >= 100   # olvashatatlan (pl. fejjel lefelé álló) szövegnél nem
        if megbizhatatlan: szavak = lathato          # az egész látható szöveg újra felismertetve
        else: szavak = [lathato[i] for i in sorted(idegen)]
        if szavak:
            s2, d2 = D.szavakbol_szoveg(szavak)
            dob_ment, dob = dob, d2
            for a, b, k, f, sc in motor.felismer(s2, kategoriak)[0]:
                if not megbizhatatlan and not set(f) & set("RLC") and sum(ch.isalpha() for ch in s2[a:b]) < 3:
                    continue                           # „Ø110”, „5%”: környezet nélküli szám, nem adat
                e = Motor.tabla_bovit(tabla, k, s2[a:b], f + "O", sc)
                takar(a, b, helyettesito(e)); uj += 1
            dob = dob_ment
        return maradt, uj, megbizhatatlan
    return maradt, uj, False


def _anonim_szoveg(oldalak, tal, tabla):
    """Az anonimizált szöveg oldalanként (a PDF/kép mellé külön .txt-nek, MI-szolgáltatásnak átadható formában).
    Szkennelt oldalnál az első (normál elrendezésű) olvasat; a visszaolvasáskor utólag talált adatok is cserélődnek."""
    ki, ti = [], 0
    for n, o in enumerate(oldalak, 1):
        db = len(o["szk"]); reszek = o["szk"][:1] if o.get("szkennelt") else o["szk"]
        sorok = []
        for j, sz in enumerate(reszek):
            s = Motor.csere(sz, tal[ti + j], tabla)
            for a, b, h in sorted(ismert_keres(tabla, s), reverse=True): s = s[:a] + h + s[b:]
            if s.strip(): sorok.append(s.strip())
        ti += db
        ki.append(f"=== {n}. oldal ===\n" + "\n".join(sorok))
    return "\n\n".join(ki) + "\n"


def _dolt_kepek(motor, o, kep, tabla, kategoriak):
    """Szöveges oldalba illesztett, ferdén álló kép (pl. beszkennelt, döntött igazolás): a képrészletet kiegyenesítve
    olvassuk el, és a találatokat a döntésnek megfelelő (elforgatott) dobozzal takarjuk ki. Visszaad: találatok száma."""
    import math
    from PIL import ImageDraw
    W, H = kep.size; db = 0; tiszta = None
    for x0, y0, x1, y1 in o.get("kepdobozok", []):
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if (x1 - x0) * (y1 - y0) < 0.02 * W * H or x1 - x0 < 80 or y1 - y0 < 40: continue
        if tiszta is None: tiszta = o["kep"]()
        resz = tiszta.crop((x0, y0, x1, y1))
        f = D._ferdeseg(resz)
        if abs(f) < 1.0: continue
        egyenes = D._elforgat(resz, 0, f)
        szk, dbk = D.ocr_szegmensek(egyenes.resize((int(egyenes.width * 1.5), int(egyenes.height * 1.5))), D.tesseract_onteszt(), 1.5)
        th = math.radians(f); cx, cy = resz.width / 2, resz.height / 2; d = ImageDraw.Draw(kep)
        def vissza(px, py):                       # a kiegyenesített részlet pontja az oldalképen
            return (x0 + cx + (px - cx) * math.cos(th) - (py - cy) * math.sin(th),
                    y0 + cy + (px - cx) * math.sin(th) + (py - cy) * math.cos(th))
        for sz, dob in zip(szk, dbk):
            tal = [(a, b, helyettesito(Motor.tabla_bovit(tabla, k, sz[a:b], f_ + "O", sc))) for a, b, k, f_, sc in motor.felismer(sz, kategoriak)[0]]
            db += len(tal)
            for a, b, h in tal + ismert_keres(tabla, sz):
                for bx0, by0, bx1, by1 in D._sor_dobozok(dob, a, b):
                    d.polygon([vissza(bx0 - 3, by0 - 3), vissza(bx1 + 3, by0 - 3), vissza(bx1 + 3, by1 + 3), vissza(bx0 - 3, by1 + 3)], fill="black")
    return db


def _ujra_szkenneltkent(motor, o, tabla, kategoriak):
    """Megbízhatatlan szövegrétegű oldal: a szövegréteg alapján készült kitakarást eldobjuk, és az eredeti oldalképet
    szkennelt lapként, csak szövegfelismerés alapján dolgozzuk fel. Visszaad: (kitakart kép, új találatok száma)."""
    from PIL import ImageDraw
    tess = D.tesseract_onteszt()
    kep = o["kep"]()
    szk, dbk = D.ocr_szegmensek(kep.resize((int(kep.width * 1.5), int(kep.height * 1.5))), tess, 1.5)
    d = ImageDraw.Draw(kep); db = 0
    def doboz(x0, y0, x1, y1, felirat):
        d.rectangle([x0, y0, x1, y1], fill="black"); D._felirat(d, x0, y0, x1, y1, felirat)
    for x0, y0, x1, y1, felirat in o["vedett"]: doboz(x0, y0, x1, y1, felirat)
    for sz, dob in zip(szk, dbk):
        tal = [(a, b, helyettesito(Motor.tabla_bovit(tabla, k, sz[a:b], f + "O", sc))) for a, b, k, f, sc in motor.felismer(sz, kategoriak)[0]]
        db += len(tal)
        for a, b, h in tal + ismert_keres(tabla, sz):
            for x0, y0, x1, y1 in D._sor_dobozok(dob, a, b): doboz(x0 - 2, y0 - 2, x1 + 2, y1 + 2, h)
    for x0, y0, x1, y1 in D.kek_tinta(kep): doboz(x0, y0, x1, y1, "[ALÁÍRÁS/BÉLYEGZŐ]")
    return kep, db


# ---------------------------------------------------------------- fő belépési pont
def feldolgoz(motor: Motor, ut, kimeneti_mappa, kategoriak, naplo=print, kimutatas=None):
    nev, kit = os.path.splitext(os.path.basename(ut))
    kit = kit.lower()
    if kit not in D.TAMOGATOTT and kit not in REGI:
        raise ValueError(f"Nem támogatott fájltípus: {kit} (támogatott: {', '.join(D.TAMOGATOTT + tuple(REGI))})")
    if os.path.getsize(ut) == 0:
        raise ValueError("A fájl üres.")
    atalakitas_tmp, elo = None, []
    if kit in REGI:
        atalakitas_tmp = tempfile.mkdtemp(prefix="anonimizalo_")
        try:
            ut = regi_atalakit(ut, atalakitas_tmp, naplo)
        except Exception:
            shutil.rmtree(atalakitas_tmp, ignore_errors=True); raise
        elo = [f"A {kit} fájl helyben .{REGI[kit]} formátumra alakítva, a kimenet .{REGI[kit]}."]
        kit = "." + REGI[kit]
    try:
        if kit in (".docx", ".xlsx", ".xlsm"):
            with zipfile.ZipFile(ut) as z:
                if sum(i.file_size for i in z.infolist()) > T.MAX_KICSOMAGOLT:
                    raise ValueError("A fájl kicsomagolva túl nagy (200 MB felett) – nem dolgozzuk fel.")
        return _feldolgoz(motor, ut, nev, kit, kimeneti_mappa, kategoriak, naplo, elo, kimutatas)
    except zipfile.BadZipFile:
        raise ValueError("A fájl sérült, vagy nem az a formátum, amit a kiterjesztése mutat (nem nyitható meg).")
    except Exception as e:
        u = str(e)
        if "password" in u.lower() or "encrypted" in u.lower():
            raise ValueError("A fájl jelszóval védett. Mentsd el jelszó nélkül, és azt töltsd be.")
        if "Failed to load document" in u or "Data format error" in u or "cannot identify image" in u:
            raise ValueError("A fájl sérült vagy nem nyitható meg.")
        raise
    finally:
        if atalakitas_tmp: shutil.rmtree(atalakitas_tmp, ignore_errors=True)


def _feldolgoz(motor, ut, nev, kit, kimeneti_mappa, kategoriak, naplo, rejtett_elo, kimutatas=None):
    motor.listak_betolt()
    os.makedirs(kimeneti_mappa, exist_ok=True)
    megj, rejtett = [], list(rejtett_elo)
    kategoriak = set(kategoriak)
    szoveg_fajl = None

    def felismer(szegmensek):
        return motor.dokumentum(list(szegmensek), kategoriak, naplo)

    def celfajl(uj_nev, kiterjesztes):
        return _egyedi(os.path.join(kimeneti_mappa, f"{uj_nev}_anonim{kiterjesztes}"))

    with tempfile.TemporaryDirectory(prefix="anonimizalo_") as tmp:
        motor.ocr_tures = kit == ".pdf" or kit in D.KEPEK
        if kit == ".pdf":
            naplo("PDF beolvasása…")
            D.pdf_rejtett(ut, rejtett)
            oldalak = D.pdf_oldalak(ut, naplo, jelentes=rejtett)
            szk = sum(1 for o in oldalak if o["szkennelt"])
            naplo(f"{len(oldalak)} oldal ({szk} szkennelt vagy képalapú). Felismerés…")
            tal, tabla = felismer([sz for o in oldalak for sz in o["szk"]])
            naplo("Kitakarás és a kimenet visszaolvasása…")
            fajlok, felbontas, maradt_ossz, uj_ossz, ellenorizve = [], [], 0, 0, True
            for i, (o, kep, takart) in enumerate(D.oldalak_kitakar(oldalak, tal, tabla)):
                if True:
                    if ellenorizve and o.get("kepdobozok") and D.tesseract_utvonal():
                        dk = _dolt_kepek(motor, o, kep, tabla, kategoriak)
                        if dk: rejtett.append(f"{i + 1}. oldal: {dk} adat ferdén beillesztett képben – kitakarva"); uj_ossz += dk
                    er = _oldal_ellenorzes(motor, o, kep, takart, tabla, kategoriak)
                    if er is None: ellenorizve = False
                    else:
                        if er[2]:
                            rejtett.append(f"{i + 1}. oldal: FIGYELEM – a PDF szövegrétege eltér a látható szövegtől "
                                           "(hibás vagy rejtett szövegréteg); az oldalt szkennelt lapként, csak "
                                           "szövegfelismerés alapján dolgoztuk fel újra – ezt az oldalt nézd át")
                            kep, ujdb = _ujra_szkenneltkent(motor, o, tabla, kategoriak)
                            if o.get("kepdobozok"): _dolt_kepek(motor, o, kep, tabla, kategoriak)
                            er2 = _oldal_ellenorzes(motor, dict(o, szkennelt=True), kep, [], tabla, kategoriak) or (0, 0, False)
                            er = (er[0] + er2[0], er[1] + ujdb, True)
                        if er[0]: rejtett.append(f"{i + 1}. oldal: az ellenőrzés {er[0]} helyen talált még olvasható, "
                                                 "már ismert adatot – utólag kitakarva")
                        if er[1]: rejtett.append(f"{i + 1}. oldal: {er[1]} adat képben vagy nem kijelölhető szövegben – kitakarva")
                        maradt_ossz += er[0]; uj_ossz += er[1]
                p = os.path.join(tmp, f"o{i:05d}.png"); kep.save(p, "PNG", compress_level=1); fajlok.append(p)
                felbontas.append(o.get("dpi", 200))
                del kep
                if (i + 1) % 10 == 0: naplo(f"  kitakarás: {i + 1}/{len(oldalak)} oldal")
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = celfajl(uj_nev, ".pdf")
            D.pdf_ment(fajlok, cel, felbontas)
            szoveg_fajl = _egyedi(os.path.join(kimeneti_mappa, f"{uj_nev}_anonim_szoveg.txt"))
            with open(szoveg_fajl, "w", encoding="utf-8") as f_: f_.write(_anonim_szoveg(oldalak, tal, tabla))
            naplo(f"Az anonimizált szöveg külön fájlban: {os.path.basename(szoveg_fajl)}")
            megj.append("A kimeneti PDF képalapú (a kitakart szöveg nem nyerhető vissza belőle); szövege nem kijelölhető. "
                        "A metaadatok, megjegyzések, csatolmányok, űrlapmezők, rejtett rétegek és korábbi változatok "
                        "nem kerülnek át a kimenetbe.")
            megj.append("A kék tintás aláírásokat és bélyegzőket kitakarja; a fekete tintás aláírást, a fekete-fehér "
                        "szkennelésű bélyegzőt, a logókat és a fényképeket nem ismeri fel – ezeket nézd át.")
            if not ellenorizve:
                megj.append("FIGYELEM: Tesseract nélkül a kimenet visszaolvasása (ellenőrzés) és a képekben lévő szöveg "
                            "vizsgálata nem futott le. Telepítsd a Tesseractot, vagy nézd át különösen gondosan a kimenetet.")
            if szk: megj.append(f"{szk} szkennelt vagy képalapú oldal: a felismerés a szövegfelismerés minőségén múlik; "
                                "elmosódott, kézírásos részek kimaradhatnak.")
        elif kit in D.KEPEK:
            naplo("Kép beolvasása…")
            with open(ut, "rb") as f: _, volt = T.kep_metaadat_nelkul(f.read(), kit)
            if volt: rejtett.append("Eltávolítva a képből: " + ", ".join(volt))
            oldalak = D.kep_oldalak(ut, naplo, rejtett)
            tal, tabla = felismer(oldalak[0]["szk"])
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = celfajl(uj_nev, kit)
            for o, kep, takart in D.oldalak_kitakar(oldalak, tal, tabla, kek=False):
                D.kep_ment(kep, cel)
            szoveg_fajl = _egyedi(os.path.join(kimeneti_mappa, f"{uj_nev}_anonim_szoveg.txt"))
            with open(szoveg_fajl, "w", encoding="utf-8") as f_: f_.write(_anonim_szoveg(oldalak, tal, tabla))
            megj.append("A képen a felismert szöveget, a QR-kódokat és az arcokat takarja ki. Rendszámot, logót, "
                        "aláírást, vonalkódot nem ismer fel – ezeket nézd át.")
        elif kit == ".docx":
            elokeszitett = T.docx_elokeszit(ut, os.path.join(tmp, "elo.docx"), rejtett)
            doc, bek, szeg = D.docx_szegmensek(elokeszitett)
            extra = T.docx_extra_szovegek(elokeszitett)       # kép leírása, könyvjelző, diagram stb.
            naplo(f"{len(szeg)} bekezdés. Felismerés…")
            tal, tabla = felismer(szeg + extra)
            tal = tal[:len(szeg)]
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = celfajl(uj_nev, ".docx")
            D.docx_kitakar(doc, bek, tal, tabla, cel)
            T.docx_utofeldolgoz(cel, rejtett, lambda x, sz=False: szoveg_csere(tabla, x, sz))
            megj.append("A beágyazott képeken lévő szöveget a program nem olvassa (csak QR-kódot és arcot takar ki rajtuk).")
        elif kit in (".xlsx", ".xlsm"):
            wb, szeg, terkep, kenyszer = D.xlsx_szegmensek(ut)
            naplo(f"{len(szeg)} szegmens. Felismerés…")
            motor.szigoru = True                 # táblázatcella: környezet nélkül csak a megerősített találat számít
            motor.csak_megerositett = {i for i, t_ in enumerate(terkep) if isinstance(t_[0][0], tuple) and t_[0][0][0] == "CELLA"}
            try: tal, tabla = felismer(szeg)
            finally: motor.szigoru = False; motor.csak_megerositett = set()
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = celfajl(uj_nev, ".xlsx")
            if kit == ".xlsm": rejtett.append("A makrók eltávolítva; a kimenet makró nélküli .xlsx.")
            D.xlsx_kitakar(wb, szeg, terkep, tal, tabla, cel, rejtett, lambda x: szoveg_csere(tabla, x), kenyszer, osszeg="ÖSSZEG" in kategoriak)
            T.xlsx_utofeldolgoz(cel, rejtett)
            megj.append("A cellák, munkalapnevek, élőfejek, legördülő listák, definiált nevek, a képletekbe írt szövegek és a "
                        "8+ jegyű egész számcellák szövegét vizsgálta; a név, születési adat, telefon, azonosító és cím "
                        "fejlécű oszlopokat teljes egészében kitakarta. Képek és alakzatok a mentéskor kimaradhatnak.")
        else:
            szoveg, kod, bom = D.szoveg_olvas(ut)
            tal, tabla = felismer([szoveg])
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = celfajl(uj_nev, kit)
            with open(cel, "wb") as f:
                f.write(bom + Motor.csere(szoveg, tal[0], tabla).encode(kod, "replace"))

    if uj_nev != nev: rejtett.append("A kimeneti fájl nevéből is kitakarva a felismert adat.")
    if "KÜLÖNLEGES" in kategoriak:
        megj.append("A „különleges személyes adat” (egészség, vallás, származás stb.) felismerése kísérleti és hiányos: "
                    "az ilyen adatokat kézzel keresd meg és takard ki.")
    lista = _egyedi(os.path.join(kimeneti_mappa, f"{uj_nev}_{kit[1:]}_kitakarasi_lista_BELSO.html"))
    D.lista_html(os.path.basename(ut), tabla, megj, lista, rejtett)
    kulcs_fajl = _egyedi(os.path.join(kimeneti_mappa, f"{uj_nev}_{kit[1:]}_kulcs_BELSO.json"))
    with open(kulcs_fajl, "w", encoding="utf-8") as f_: f_.write(V.kulcs_epit(tabla))
    if kimutatas is not None:                      # az átnézéshez: a találatok, a rejtett adatok és a megjegyzések
        kimutatas.update(tabla=tabla, rejtett=list(rejtett), megj=list(megj), kit=kit, kulcs=kulcs_fajl, szoveg=szoveg_fajl)
    for f_ in [x for x in megj + rejtett if "FIGYELEM" in x]: naplo(f_)
    naplo(f"Kész: {len(tabla)} különböző elem kitakarva" + (f", {len(rejtett)} rejtett-adat bejegyzés." if rejtett else "."))
    return cel, lista, len(tabla)

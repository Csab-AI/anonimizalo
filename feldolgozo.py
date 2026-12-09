"""Egy fájl teljes útja: beolvasás → rejtett adatok előkészítése → felismerés → kitakarás → rejtett adatok
tisztítása → kitakarási lista. A kimeneti fájl neve is anonimizált."""
import os, re, tempfile

import dokumentumok as D
import tisztito as T
from motor import ALTALANOS_A, Motor, alap, helyettesito


def szoveg_csere(tabla, x, szavankent=False):
    """Tetszőleges szövegben (fájlnév, mezőkód, hivatkozás) a dokumentumban már kitakart adatok cseréje.
    Ékezet- és kisbetű-független; a szóközt aláhúzás vagy pont is helyettesítheti (Kovacs_Peter).
    szavankent: a név- és cégnevek egyes szavai is (pl. fájlnévben csak „Omega”)."""
    if not x: return x
    parok = {}
    for e in tabla.values():
        h = helyettesito(dict(e, rag=""))
        for v in (e["eredeti"], e.get("alap", "")):
            v = alap(v).strip(" .,:;")
            if len(v) >= 4: parok.setdefault(v, h)
            if szavankent and e["kategoria"] in ("SZEMÉLY", "CÉG"):
                for w in re.findall(r"[^\W\d_]{4,}", v):
                    if w not in ALTALANOS_A: parok.setdefault(w, h)
    xa = alap(x); talalat = []
    for v in sorted(parok, key=len, reverse=True):
        rx = r"(?<![^\W_])" + r"[\s_.\-]+".join(re.escape(w) for w in v.split()) + r"(?![^\W_])"
        for m in re.finditer(rx, xa):
            if not any(m.start() < b and m.end() > a for a, b, _ in talalat):
                talalat.append((m.start(), m.end(), parok[v]))
    for a, b, h in sorted(talalat, reverse=True):
        x = x[:a] + h + x[b:]
    return x


def _fajlnev(motor, nev, tabla, kategoriak):
    """A kimeneti fájl neve: a dokumentumban talált adatok (és szavaik) kicserélve, valamint a fájlnévben
    talált személynevek, elérhetőségek és azonosítók. Cég- és helyneveket a fájlnévben nem keresünk a modellel,
    mert a rövid, tagolatlan nevekben (pl. „09 Omega költségkeret”) sok a téves találat."""
    szoveg = nev.replace("_", " ")
    fogad = {"SZEMÉLY", "ELÉRHETŐSÉG", "AZONOSÍTÓ"} & set(kategoriak)
    tal = [j for j in motor.felismer(szoveg, fogad)[0] if "R" in j[3] or j[4] >= 0.8]
    ki, ut = [], 0
    for a, b, k, f, sc in tal:
        kulcs = (k, alap(szoveg[a:b]).strip(" .,:;"))
        if kulcs not in tabla:
            n = len({e["alnev"] for e in tabla.values() if e["kategoria"] == k}) + 1
            tabla[kulcs] = {"alnev": f"[{k}-{n}]", "rag": "", "alap": kulcs[1], "kategoria": k,
                            "eredeti": szoveg[a:b], "forras": {"F"}, "db": 1, "min_pont": sc}
        ki += [szoveg[ut:a], helyettesito(dict(tabla[kulcs], rag=""))]; ut = b
    uj = "".join(ki + [szoveg[ut:]])
    uj = szoveg_csere(tabla, uj, szavankent=True).replace(" ", "_")
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", uj).strip("._") or "dokumentum"


def feldolgoz(motor: Motor, ut, kimeneti_mappa, kategoriak, naplo=print):
    nev, kit = os.path.splitext(os.path.basename(ut))
    kit = kit.lower()
    if kit not in D.TAMOGATOTT:
        raise ValueError(f"Nem támogatott fájltípus: {kit} (támogatott: {', '.join(D.TAMOGATOTT)})")
    motor.listak_betolt()
    os.makedirs(kimeneti_mappa, exist_ok=True)
    megj, rejtett = [], []

    def felismer(szegmensek):
        return motor.dokumentum(list(szegmensek), kategoriak, naplo)

    with tempfile.TemporaryDirectory() as tmp:
        if kit == ".pdf":
            naplo("PDF beolvasása…")
            D.pdf_rejtett(ut, rejtett)
            oldalak = D.pdf_oldalak(ut, naplo)
            szk = sum(1 for o in oldalak if o[3])
            naplo(f"{len(oldalak)} oldal ({szk} szkennelt). Felismerés…")
            tal, tabla = felismer([sz for o in oldalak for sz in o[0]])
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = os.path.join(kimeneti_mappa, f"{uj_nev}_anonim.pdf")
            naplo("Kitakarás, új PDF készítése…")
            D.pdf_kitakar(oldalak, tal, tabla, cel)
            megj.append("A kimeneti PDF képalapú (a kitakart szöveg nem nyerhető vissza belőle); szövege nem kijelölhető. "
                        "A metaadatok, megjegyzések, csatolmányok, űrlapmezők, rejtett rétegek és korábbi változatok "
                        "nem kerülnek át a kimenetbe.")
            megj.append("A kék tintás aláírásokat és bélyegzőket kitakarja; a fekete tintás aláírást, a fekete-fehér "
                        "szkennelésű bélyegzőt, a logókat és a fényképeket nem ismeri fel – ezeket nézd át.")
            if szk: megj.append(f"{szk} szkennelt oldal: a felismerés a szövegfelismerés minőségén múlik; "
                                "elmosódott, kézírásos részek kimaradhatnak.")
        elif kit in D.KEPEK:
            naplo("Kép beolvasása…")
            with open(ut, "rb") as f: _, volt = T.kep_metaadat_nelkul(f.read(), kit)
            if volt: rejtett.append("Eltávolítva a képből: " + ", ".join(volt))
            oldalak = D.kep_oldalak(ut, naplo)
            tal, tabla = felismer(oldalak[0][0])
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = os.path.join(kimeneti_mappa, f"{uj_nev}_anonim{kit}")
            D.kep_kitakar(oldalak, tal, tabla, cel)
            megj.append("A képen a felismert szöveget takarja ki. Arcot, rendszámot, logót, aláírást nem ismer fel – "
                        "ezeket nézd át.")
        elif kit == ".docx":
            elo = T.docx_elokeszit(ut, os.path.join(tmp, "elo.docx"), rejtett)
            doc, bek, szeg = D.docx_szegmensek(elo)
            naplo(f"{len(szeg)} bekezdés. Felismerés…")
            tal, tabla = felismer(szeg)
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = os.path.join(kimeneti_mappa, f"{uj_nev}_anonim.docx")
            cp = doc.core_properties
            volt = [n for a, n in (("author", "szerző"), ("last_modified_by", "utolsó módosító"), ("title", "cím"),
                                   ("subject", "tárgy"), ("keywords", "kulcsszavak"), ("comments", "megjegyzés"),
                                   ("category", "kategória")) if getattr(cp, a, None)]
            if volt: rejtett.append("Eltávolítva: dokumentumtulajdonságok (" + ", ".join(volt) + ")")
            D.docx_kitakar(doc, bek, tal, tabla, cel)
            T.docx_utofeldolgoz(cel, rejtett, lambda x: szoveg_csere(tabla, x))
            megj.append("A diagramok feliratait és a SmartArt-ábrák szövegét a program nem vizsgálta; "
                        "a képeken lévő szöveget sem.")
        elif kit in (".xlsx", ".xlsm"):
            wb, szeg, terkep = D.xlsx_szegmensek(ut)
            naplo(f"{len(szeg)} szegmens. Felismerés…")
            tal, tabla = felismer(szeg)
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = os.path.join(kimeneti_mappa, f"{uj_nev}_anonim{kit}")
            D.xlsx_kitakar(wb, szeg, terkep, tal, tabla, cel, rejtett)
            T.xlsx_utofeldolgoz(cel, rejtett)
            megj.append("A cellák, munkalapnevek, élőfejek, legördülő listák, definiált nevek és a 8+ jegyű egész "
                        "számcellák szövegét vizsgálta. A képletek belsejét, a diagramokat és a képeket nem; "
                        "a diagramok és képek a mentéskor kimaradhatnak a fájlból.")
        else:
            szoveg, kod = D.szoveg_olvas(ut)
            tal, tabla = felismer([szoveg])
            uj_nev = _fajlnev(motor, nev, tabla, kategoriak)
            cel = os.path.join(kimeneti_mappa, f"{uj_nev}_anonim{kit}")
            open(cel, "w", encoding=kod if kod != "latin-1" else "utf-8").write(Motor.csere(szoveg, tal[0], tabla))

    if uj_nev != nev: rejtett.append("A kimeneti fájl nevéből is kitakarva a felismert adat.")
    lista = os.path.join(kimeneti_mappa, f"{uj_nev}_{kit[1:]}_kitakarasi_lista_BELSO.html")
    D.lista_html(os.path.basename(ut), tabla, megj, lista, rejtett)
    naplo(f"Kész: {len(tabla)} különböző elem kitakarva" + (f", {len(rejtett)} rejtett-adat bejegyzés." if rejtett else "."))
    return cel, lista, len(tabla)

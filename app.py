"""Anonimizáló – helyi webes felület (csak ezen a gépen érhető el: http://127.0.0.1:8765).

Védelem: a kiszolgáló csak a 127.0.0.1 címen figyel; csak a saját címére érkező kérést fogadja el (Host-ellenőrzés,
DNS-rebinding ellen); más oldalról indított kérést elutasít (Origin-ellenőrzés); minden műveletehez az induláskor
generált, csak a saját lapjába írt véletlen kulcs kell. A feltöltött eredeti fájl ideiglenes mappába kerül, és a
feldolgozás után törlődik."""
import os, re, secrets, shutil, tempfile, threading, time, webbrowser

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from feldolgozo import REGI, feldolgoz
import atnezes
import visszaallit
from dokumentumok import KEPEK as D_KEPEK
from modell_letolto import ellenoriz
from motor import ALAP_BE, KATEGORIAK, Motor

ITT = os.path.dirname(os.path.abspath(__file__))
KIMENET = os.path.join(ITT, "kimenet")
PORT = 8765
KULCS = secrets.token_urlsafe(24)
SAJAT_CIMEK = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
MAX_FELTOLTES = 300 * 1024 * 1024          # fájlonként

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_motor = {"m": None, "hiba": None, "uzenet": "Modellek betöltése…"}
_munkak = {}
_ZAR = threading.Lock()               # a motor egyszerre egy fájlt dolgoz fel (a kézi felülírások a motoron vannak)
ATNEZES_LEJAR = 3 * 3600                 # az átnézésre megtartott eredeti ennyi idő után törlődik


@app.middleware("http")
async def vedelem(request: Request, call_next):
    if request.headers.get("host", "") not in SAJAT_CIMEK:
        return JSONResponse({"hiba": "ismeretlen cím"}, 403)
    origin = request.headers.get("origin")
    if origin and origin not in {"http://" + c for c in SAJAT_CIMEK}:
        return JSONResponse({"hiba": "idegen oldalról érkező kérés"}, 403)
    if request.url.path != "/":
        kulcs = request.headers.get("x-anon-kulcs") or request.query_params.get("k", "")
        if not secrets.compare_digest(kulcs.encode("utf-8", "replace"), KULCS.encode()):
            return JSONResponse({"hiba": "hiányzó vagy hibás kulcs"}, 403)
    valasz = await call_next(request)
    valasz.headers["Cache-Control"] = "no-store"
    valasz.headers["X-Content-Type-Options"] = "nosniff"
    valasz.headers["Content-Security-Policy"] = "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return valasz


def motor_betolt():
    def jelez(u): _motor["uzenet"] = u
    try:
        ellenoriz(jelez)                     # első indításkor letölti a hiányzó modelleket, és ellenőrzi az épségüket
        jelez("Modellek betöltése…")
        _motor["m"] = Motor(naplo=lambda *a: None)
    except Exception as e: _motor["hiba"] = str(e); return
    try:
        import dokumentumok
        if not dokumentumok.tesseract_onteszt():
            _motor["figyelem"] = ("Nincs Tesseract (szövegfelismerő): szkennelt PDF és kép nem dolgozható fel, és a "
                                  "PDF-kimenet visszaolvasó ellenőrzése sem fut.")
    except Exception as e: _motor["figyelem"] = str(e).replace(" A feldolgozás leállt, kimenet nem készült.", "") + \
        " Szkennelt PDF és kép feldolgozása hibával megáll, amíg ez nincs rendben."


@app.get("/", response_class=HTMLResponse)
def fooldal():
    return open(os.path.join(ITT, "felulet.html"), encoding="utf-8").read().replace("__KULCS__", KULCS)


@app.get("/kategoriak")
def kategoriak():
    return {"kategoriak": [{"kod": k, "nev": v, "be": k in ALAP_BE} for k, v in KATEGORIAK.items()],
            "kesz": _motor["m"] is not None, "hiba": _motor["hiba"], "uzenet": _motor["uzenet"],
            "figyelem": _motor.get("figyelem")}


def _torol_eredeti(m):
    """Az átnézésre megtartott eredeti fájlok törlése."""
    if m.get("ideiglenes"):
        shutil.rmtree(m["ideiglenes"], ignore_errors=True); m["ideiglenes"] = None


def _egy_fajl(m, e, kat, log):
    """Egy fájl feldolgozása (először, vagy az átnézés után a kézi módosításokkal újra)."""
    belso = os.path.join(m["mappa"], "BELSO_ne_add_tovabb")
    for regi in (e.get("cel"), e.get("lista"), e.get("kulcs"), e.get("szoveg")):   # az előző változat törlése
        if regi and os.path.exists(regi): os.remove(regi)
        if regi: m["fajlok"].pop(os.path.basename(regi), None)
    soha = []
    for t in e["megtartott"]:
        soha += [t["eredeti"], t.get("alap", "")]
        if t["kategoria"] == "SZEMÉLY": soha += [w for w in re.findall(r"[^\W\d_]{3,}", t["eredeti"])]
    kim = {}
    with _ZAR:
        _motor["m"].felulirasok = {"mindig": [(h["szoveg"], h["kategoria"]) for h in e["hozzaadott"]], "soha": soha}
        try:
            cel, lista, db = feldolgoz(_motor["m"], e["ut"], m["mappa"], set(kat), log, kim)
        finally:
            _motor["m"].felulirasok = None
    os.makedirs(belso, exist_ok=True)
    uj_lista = os.path.join(belso, os.path.basename(lista)); shutil.move(lista, uj_lista)
    m["fajlok"][os.path.basename(cel)] = cel
    m["fajlok"][os.path.basename(uj_lista)] = uj_lista
    if kim.get("szoveg"):                                           # az anonimizált szöveg külön fájlban (ezt kapja az MI)
        m["fajlok"][os.path.basename(kim["szoveg"])] = kim["szoveg"]
    uj_kulcs = None
    if kim.get("kulcs"):                                            # a visszaállítás kulcsa: belső, mint a lista
        uj_kulcs = os.path.join(belso, os.path.basename(kim["kulcs"])); shutil.move(kim["kulcs"], uj_kulcs)
        m["fajlok"][os.path.basename(uj_kulcs)] = uj_kulcs; m["kulcs"] = os.path.basename(uj_kulcs)
    e.update(cel=cel, lista=uj_lista, kulcs=uj_kulcs, szoveg=kim.get("szoveg"), parok=None, hiba=None, kit_ki=os.path.splitext(cel)[1].lower(),
             rejtett=kim.get("rejtett", []), megj=kim.get("megj", []), talalatok=_talalatok(kim.get("tabla", {})))


def _talalatok(tabla):
    ki = []
    for (k, _), t in tabla.items():
        f = t["forras"]; nezd = []
        if f <= {"A"} or f <= {"B"}: nezd.append("csak az egyik modell találta")
        if f == {"T"}: nezd.append("csak egy máshol talált név ismétlődése alapján")
        if t["min_pont"] < 0.7 and not (f & {"R", "L", "C"}): nezd.append(f"bizonytalan ({t['min_pont']:.2f})")
        ki.append({"eredeti": re.sub(r"\s+", " ", t["eredeti"]), "alap": t["alap"], "kategoria": k, "alnev": t["alnev"],
                   "db": t["db"], "forras": "".join(sorted(f)), "nezd": "; ".join(nezd)})
    rend = list(KATEGORIAK)
    return sorted(ki, key=lambda x: (not x["nezd"], rend.index(x["kategoria"]), x["alnev"]))


def _fut(mid, kat, ideiglenes):
    m = _munkak[mid]
    log = lambda s: m["naplo"].append(s)
    try:
        while _motor["m"] is None and _motor["hiba"] is None: time.sleep(0.5)
        if _motor["hiba"]:
            log("HIBA: " + _motor["hiba"]); return
        for e in m["egyedek"]:
            log(f"── {e['nev']}")
            try: _egy_fajl(m, e, kat, log)
            except Exception as ex:
                e["hiba"] = str(ex); log(f"HIBA: {ex}")
            e["kesz"] = True
    finally:
        if m["atnez"]:
            m["ideiglenes"] = ideiglenes             # az eredeti az átnézés végéig (vagy 3 óráig) a gépen marad
        else:
            shutil.rmtree(ideiglenes, ignore_errors=True)      # az eredeti fájlok nem maradnak meg
        m["ido"] = time.time(); m["kesz"] = True


def _biztonsagos_nev(nev):
    nev = os.path.basename((nev or "").replace("\\", "/"))
    nev = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nev).strip(" .")
    if len(nev) > 120:                                     # túl hosszú név: a kiterjesztés megmarad
        t, k = os.path.splitext(nev); nev = t[:120 - len(k[:10])] + k[:10]
    return nev or "fajl"


@app.post("/feldolgoz")
async def feldolgoz_vegpont(fajlok: list[UploadFile] = File(...), kategoriak: str = Form(""), atnez: str = Form("0")):
    mid = secrets.token_hex(16)
    mappa = os.path.join(KIMENET, time.strftime("%Y%m%d_%H%M%S_") + mid[:4])
    ideiglenes = tempfile.mkdtemp(prefix="anonimizalo_")
    utak = []
    try:
        for i, f in enumerate(fajlok):
            almappa = os.path.join(ideiglenes, str(i)); os.makedirs(almappa)
            ut = os.path.join(almappa, _biztonsagos_nev(f.filename)); meret = 0
            with open(ut, "wb") as o:
                while True:
                    d = await f.read(1 << 20)
                    if not d: break
                    meret += len(d)
                    if meret > MAX_FELTOLTES: raise ValueError(f"{os.path.basename(ut)}: túl nagy fájl (300 MB felett).")
                    o.write(d)
            utak.append(ut)
    except ValueError as e:
        shutil.rmtree(ideiglenes, ignore_errors=True)
        return JSONResponse({"hiba": str(e)}, 413)
    except BaseException:                                  # bármilyen hiba (megszakadt feltöltés, lemezhiba): az
        shutil.rmtree(ideiglenes, ignore_errors=True)      # addig feltöltött eredetik nem maradhatnak a gépen
        raise
    kat = [k for k in kategoriak.split(",") if k in KATEGORIAK] or ALAP_BE
    for k, v in list(_munkak.items()):                     # lejárt átnézések: az eredeti törlődik
        if v["kesz"] and v.get("ideiglenes") and time.time() - v.get("ido", 0) > ATNEZES_LEJAR: _torol_eredeti(v)
    for regi in [k for k, v in _munkak.items() if v["kesz"]][:-20]:     # csak az utolsó 20 kész munka
        _torol_eredeti(_munkak[regi]); _munkak.pop(regi, None)
    egyedek = [{"nev": os.path.basename(u), "ut": u, "kit": os.path.splitext(u)[1].lower(), "cel": None, "lista": None,
                "talalatok": [], "rejtett": [], "megj": [], "megtartott": [], "hozzaadott": [], "hiba": None,
                "kesz": False, "parok": None} for u in utak]
    _munkak[mid] = {"naplo": [], "kesz": False, "fajlok": {}, "mappa": mappa, "atnez": atnez == "1",
                    "ideiglenes": None, "egyedek": egyedek, "kat": kat, "ido": time.time()}
    threading.Thread(target=_fut, args=(mid, kat, ideiglenes), daemon=True).start()
    return {"id": mid}


@app.get("/allapot/{mid}")
def allapot(mid: str):
    m = _munkak.get(mid)
    if not m: return JSONResponse({"hiba": "nincs ilyen munka"}, 404)
    return {"naplo": m["naplo"], "kesz": m["kesz"], "fajlok": list(m["fajlok"]),
            "atnez": bool(m["atnez"] and m.get("ideiglenes")),
            "egyedek": [{"nev": e["nev"], "hiba": e["hiba"], "kesz": e["kesz"]} for e in m["egyedek"]]}


@app.get("/letolt/{mid}/{nev}")
def letolt(mid: str, nev: str):
    m = _munkak.get(mid)
    if not m or nev not in m["fajlok"]: return JSONResponse({"hiba": "nincs ilyen fájl"}, 404)
    return FileResponse(m["fajlok"][nev], filename=nev)


def _egyed(mid, i):
    m = _munkak.get(mid)
    if not m or not m["atnez"]: return None, None, JSONResponse({"hiba": "nincs ilyen munka"}, 404)
    if not m.get("ideiglenes"): return None, None, JSONResponse({"hiba": "Az átnézés lezárult vagy lejárt, az eredeti törölve."}, 410)
    if not (0 <= i < len(m["egyedek"])): return None, None, JSONResponse({"hiba": "nincs ilyen fájl"}, 404)
    return m, m["egyedek"][i], None


@app.get("/atnez/{mid}/{i}")
def atnez_adat(mid: str, i: int):
    m, e, hiba = _egyed(mid, i)
    if hiba: return hiba
    if e["hiba"] or not e["cel"]: return {"nev": e["nev"], "hiba": e["hiba"] or "a feldolgozás még nem fejeződött be"}
    kit_e = e["kit"]
    ki = {"nev": e["nev"], "talalatok": e["talalatok"], "megtartott": e["megtartott"], "hozzaadott": e["hozzaadott"],
          "rejtett": e["rejtett"], "megj": e["megj"], "kategoriak": {k: v for k, v in KATEGORIAK.items()},
          "kimenet": os.path.basename(e["cel"])}
    if kit_e in REGI:
        ki["tipus"] = "regi"; ki["fig"] = "A régi formátumú eredeti átalakítva készült; egymás melletti nézet nincs, a találati lista használható."
    elif kit_e == ".pdf" or kit_e in D_KEPEK:
        ki["tipus"] = "oldal"
        try: ki["oldalak"] = atnezes.oldalszam(e["cel"], e["kit_ki"])
        except Exception as ex: ki["oldalak"] = 0; ki["fig"] = f"Az oldalak nem jeleníthetők meg: {ex}"
    else:
        ki["tipus"] = "szoveg"
        if e.get("parok") is None:
            try: e["parok"] = atnezes.szoveg_parok(e["ut"], e["cel"], kit_e)
            except Exception as ex: e["parok"] = ([], f"Az összevetés nem készíthető el: {ex}")
        ki["sorok"], ki["fig"] = e["parok"]
    return ki


@app.get("/oldal/{mid}/{i}/{n}/{mit}")
def atnez_oldal(mid: str, i: int, n: int, mit: str):
    m, e, hiba = _egyed(mid, i)
    if hiba: return hiba
    if mit not in ("eredeti", "kimenet") or not e.get("cel") or n < 0: return JSONResponse({"hiba": "hibás kérés"}, 400)
    ut, kit = (e["ut"], e["kit"]) if mit == "eredeti" else (e["cel"], e["kit_ki"])
    try: png = atnezes.oldal_png(ut, n, kit)
    except Exception: return JSONResponse({"hiba": "az oldal nem jeleníthető meg"}, 404)
    return Response(png, media_type="image/png")


@app.post("/ujra/{mid}/{i}")
async def atnez_ujra(mid: str, i: int, request: Request):
    """A kézi módosításokkal (megtartott elemek, további kitakarások) a fájl újrafeldolgozása az eredetiből."""
    m, e, hiba = _egyed(mid, i)
    if hiba: return hiba
    if not m["kesz"] or e.get("fut"): return JSONResponse({"hiba": "a feldolgozás még fut"}, 409)
    try: t = await request.json()
    except Exception: return JSONResponse({"hiba": "hibás kérés"}, 400)
    tiszta = lambda x, h=200: re.sub(r"\s+", " ", str(x or "")).strip()[:h]
    megtart = [{"eredeti": tiszta(x.get("eredeti")), "alap": tiszta(x.get("alap")), "kategoria": x.get("kategoria")}
               for x in (t.get("megtartott") or [])[:500] if isinstance(x, dict) and tiszta(x.get("eredeti")) and x.get("kategoria") in KATEGORIAK]
    hozzaad = [{"szoveg": tiszta(x.get("szoveg")), "kategoria": x.get("kategoria")}
               for x in (t.get("hozzaadott") or [])[:500] if isinstance(x, dict) and len(tiszta(x.get("szoveg"))) >= 2 and x.get("kategoria") in KATEGORIAK]
    e["megtartott"], e["hozzaadott"] = megtart, hozzaad
    e["fut"] = True; e["kesz"] = False; m["kesz"] = False
    def menet():
        try:
            m["naplo"].append(f"── {e['nev']} (újrafuttatás a módosításokkal)")
            try: _egy_fajl(m, e, m["kat"], lambda s: m["naplo"].append(s))
            except Exception as ex: e["hiba"] = str(ex); m["naplo"].append(f"HIBA: {ex}")
        finally:
            e["fut"] = False; e["kesz"] = True; m["kesz"] = True
    threading.Thread(target=menet, daemon=True).start()
    return {"ok": True}


@app.post("/lezar/{mid}")
def atnez_lezar(mid: str):
    """Az átnézés vége: a megtartott eredeti fájlok törlése."""
    m = _munkak.get(mid)
    if m: _torol_eredeti(m)
    return {"ok": True}


@app.post("/visszaallit")
async def visszaallit_vegpont(request: Request):
    """MI-szolgáltatástól visszakapott (álneves) szöveg visszaállítása a helyi kulccsal; semmi nem hagyja el a gépet."""
    try: t = await request.json()
    except Exception: return JSONResponse({"hiba": "hibás kérés"}, 400)
    szoveg, kulcs = str(t.get("szoveg") or ""), t.get("kulcs")
    if not szoveg.strip(): return JSONResponse({"hiba": "Nincs visszaállítandó szöveg."}, 400)
    try:
        if not kulcs and t.get("mid") and t.get("nev"):            # az aktuális munka kulcsa
            m = _munkak.get(t["mid"]); ut = m and m["fajlok"].get(t["nev"])
            if not ut or "kulcs_BELSO" not in os.path.basename(ut): return JSONResponse({"hiba": "Nincs ilyen kulcs."}, 404)
            kulcs = open(ut, encoding="utf-8").read()
        if not kulcs: return JSONResponse({"hiba": "Nincs megadva kulcs."}, 400)
        ki, jel = visszaallit.visszaallit(szoveg, kulcs)
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"hiba": "A kulcsfájl nem olvasható (a *_kulcs_BELSO.json fájlt kell megadni)."}, 400)
    return {"szoveg": ki, "jelentes": jel}


@app.get("/utolso_kulcs/{mid}")
def utolso_kulcs(mid: str):
    m = _munkak.get(mid)
    return {"nev": (m or {}).get("kulcs")}


@app.post("/mappa/{mid}")
def mappa_megnyit(mid: str):
    m = _munkak.get(mid)
    if m and os.name == "nt" and os.path.isdir(m["mappa"]): os.startfile(m["mappa"])
    return {"ok": True}


def regi_ideiglenes_torles():
    """Egy korábbi, megszakadt futásból visszamaradt ideiglenes mappák (feltöltött eredeti, oldalképek) törlése."""
    import glob
    for d in glob.glob(os.path.join(tempfile.gettempdir(), "anonimizalo_*")):
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    regi_ideiglenes_torles()
    threading.Thread(target=motor_betolt, daemon=True).start()
    threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    print(f"Anonimizáló fut: http://127.0.0.1:{PORT}  (bezárás: Ctrl+C vagy az ablak bezárása)")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")

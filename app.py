"""Anonimizáló – helyi webes felület (csak ezen a gépen érhető el: http://127.0.0.1:8765).

Védelem: a kiszolgáló csak a 127.0.0.1 címen figyel; csak a saját címére érkező kérést fogadja el (Host-ellenőrzés,
DNS-rebinding ellen); más oldalról indított kérést elutasít (Origin-ellenőrzés); minden műveletehez az induláskor
generált, csak a saját lapjába írt véletlen kulcs kell. A feltöltött eredeti fájl ideiglenes mappába kerül, és a
feldolgozás után törlődik."""
import os, re, secrets, shutil, tempfile, threading, time, webbrowser

import uvicorn
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from feldolgozo import feldolgoz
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


def _fut(mid, utak, kat, ideiglenes):
    m = _munkak[mid]
    log = lambda s: m["naplo"].append(s)
    try:
        while _motor["m"] is None and _motor["hiba"] is None: time.sleep(0.5)
        if _motor["hiba"]:
            log("HIBA: " + _motor["hiba"]); return
        belso = os.path.join(m["mappa"], "BELSO_ne_add_tovabb")
        for ut in utak:
            log(f"── {os.path.basename(ut)}")
            try:
                cel, lista, db = feldolgoz(_motor["m"], ut, m["mappa"], set(kat), log)
                os.makedirs(belso, exist_ok=True)
                uj_lista = os.path.join(belso, os.path.basename(lista)); shutil.move(lista, uj_lista)
                m["fajlok"][os.path.basename(cel)] = cel
                m["fajlok"][os.path.basename(uj_lista)] = uj_lista
            except Exception as e:
                log(f"HIBA: {e}")
    finally:
        shutil.rmtree(ideiglenes, ignore_errors=True)      # az eredeti fájlok nem maradnak meg
        m["kesz"] = True


def _biztonsagos_nev(nev):
    nev = os.path.basename((nev or "").replace("\\", "/"))
    nev = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nev).strip(" .")
    if len(nev) > 120:                                     # túl hosszú név: a kiterjesztés megmarad
        t, k = os.path.splitext(nev); nev = t[:120 - len(k[:10])] + k[:10]
    return nev or "fajl"


@app.post("/feldolgoz")
async def feldolgoz_vegpont(fajlok: list[UploadFile] = File(...), kategoriak: str = Form("")):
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
    for regi in [k for k, v in _munkak.items() if v["kesz"]][:-20]: _munkak.pop(regi, None)   # csak az utolsó 20 kész munka
    _munkak[mid] = {"naplo": [], "kesz": False, "fajlok": {}, "mappa": mappa}
    threading.Thread(target=_fut, args=(mid, utak, kat, ideiglenes), daemon=True).start()
    return {"id": mid}


@app.get("/allapot/{mid}")
def allapot(mid: str):
    m = _munkak.get(mid)
    if not m: return JSONResponse({"hiba": "nincs ilyen munka"}, 404)
    return {"naplo": m["naplo"], "kesz": m["kesz"], "fajlok": list(m["fajlok"])}


@app.get("/letolt/{mid}/{nev}")
def letolt(mid: str, nev: str):
    m = _munkak.get(mid)
    if not m or nev not in m["fajlok"]: return JSONResponse({"hiba": "nincs ilyen fájl"}, 404)
    return FileResponse(m["fajlok"][nev], filename=nev)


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

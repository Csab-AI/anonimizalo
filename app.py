"""Anonimizáló – helyi webes felület (csak ezen a gépen érhető el: http://127.0.0.1:8765)."""
import os, shutil, threading, time, uuid, webbrowser

import uvicorn
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from feldolgozo import feldolgoz
from modell_letolto import ellenoriz
from motor import ALAP_BE, KATEGORIAK, Motor

ITT = os.path.dirname(os.path.abspath(__file__))
KIMENET = os.path.join(ITT, "kimenet")
PORT = 8765

app = FastAPI()
_motor = {"m": None, "hiba": None, "uzenet": "Modellek betöltése…"}
_munkak = {}


def motor_betolt():
    def jelez(u): _motor["uzenet"] = u
    try:
        ellenoriz(jelez)                     # első indításkor letölti a hiányzó EU-PII modellt
        jelez("Modellek betöltése…")
        _motor["m"] = Motor(naplo=lambda *a: None)
    except Exception as e: _motor["hiba"] = str(e)


@app.get("/", response_class=HTMLResponse)
def fooldal():
    return open(os.path.join(ITT, "felulet.html"), encoding="utf-8").read()


@app.get("/kategoriak")
def kategoriak():
    return {"kategoriak": [{"kod": k, "nev": v, "be": k in ALAP_BE} for k, v in KATEGORIAK.items()],
            "kesz": _motor["m"] is not None, "hiba": _motor["hiba"], "uzenet": _motor["uzenet"]}


def _fut(mid, utak, kat):
    m = _munkak[mid]
    log = lambda s: m["naplo"].append(s)
    while _motor["m"] is None and _motor["hiba"] is None: time.sleep(0.5)
    if _motor["hiba"]:
        log("HIBA: " + _motor["hiba"]); m["kesz"] = True; return
    for ut in utak:
        log(f"── {os.path.basename(ut)}")
        try:
            cel, lista, db = feldolgoz(_motor["m"], ut, m["mappa"], set(kat), log)
            m["fajlok"] += [os.path.basename(cel), os.path.basename(lista)]
        except Exception as e:
            log(f"HIBA: {e}")
    m["kesz"] = True


@app.post("/feldolgoz")
async def feldolgoz_vegpont(fajlok: list[UploadFile] = File(...), kategoriak: str = Form("")):
    mid = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:4]
    mappa = os.path.join(KIMENET, mid); bemenet = os.path.join(mappa, "_eredeti")
    os.makedirs(bemenet, exist_ok=True)
    utak = []
    for f in fajlok:
        ut = os.path.join(bemenet, os.path.basename(f.filename))
        with open(ut, "wb") as o: shutil.copyfileobj(f.file, o)
        utak.append(ut)
    kat = [k for k in kategoriak.split(",") if k in KATEGORIAK] or ALAP_BE
    _munkak[mid] = {"naplo": [], "kesz": False, "fajlok": [], "mappa": mappa}
    threading.Thread(target=_fut, args=(mid, utak, kat), daemon=True).start()
    return {"id": mid}


@app.get("/allapot/{mid}")
def allapot(mid: str):
    m = _munkak.get(mid)
    if not m: return JSONResponse({"hiba": "nincs ilyen munka"}, 404)
    return {"naplo": m["naplo"], "kesz": m["kesz"], "fajlok": m["fajlok"]}


@app.get("/letolt/{mid}/{nev}")
def letolt(mid: str, nev: str):
    m = _munkak.get(mid)
    if not m or nev not in m["fajlok"]: return JSONResponse({"hiba": "nincs ilyen fájl"}, 404)
    return FileResponse(os.path.join(m["mappa"], nev), filename=nev)


@app.post("/mappa/{mid}")
def mappa_megnyit(mid: str):
    m = _munkak.get(mid)
    if m and os.name == "nt": os.startfile(m["mappa"])
    return {"ok": True}


if __name__ == "__main__":
    threading.Thread(target=motor_betolt, daemon=True).start()
    threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    print(f"Anonimizáló fut: http://127.0.0.1:{PORT}  (bezárás: Ctrl+C vagy az ablak bezárása)")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")

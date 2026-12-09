"""Egy fájl teljes útja: beolvasás → felismerés → kitakarás → kitakarási lista."""
import os

import dokumentumok as D
from motor import Motor


def feldolgoz(motor: Motor, ut, kimeneti_mappa, kategoriak, naplo=print):
    nev, kit = os.path.splitext(os.path.basename(ut))
    kit = kit.lower()
    if kit not in D.TAMOGATOTT:
        raise ValueError(f"Nem támogatott fájltípus: {kit} (támogatott: {', '.join(D.TAMOGATOTT)})")
    motor.listak_betolt()
    os.makedirs(kimeneti_mappa, exist_ok=True)
    megj = []

    if kit == ".pdf":
        naplo("PDF beolvasása…")
        oldalak = D.pdf_oldalak(ut, naplo)
        szk = sum(1 for o in oldalak if o[3])
        naplo(f"{len(oldalak)} oldal ({szk} szkennelt). Felismerés…")
        tal, tabla = motor.dokumentum([sz for o in oldalak for sz in o[0]], kategoriak, naplo)
        cel = os.path.join(kimeneti_mappa, f"{nev}_anonim.pdf")
        naplo("Kitakarás, új PDF készítése…")
        D.pdf_kitakar(oldalak, tal, tabla, cel)
        megj.append("A kimeneti PDF képalapú (a kitakart szöveg nem nyerhető vissza belőle); szövege nem kijelölhető.")
        megj.append("A kék tintás aláírásokat és bélyegzőket kitakarja; a fekete tintás aláírást, a fekete-fehér "
                    "szkennelésű bélyegzőt, a logókat és a fényképeket nem ismeri fel – ezeket nézd át.")
        if szk: megj.append(f"{szk} szkennelt oldal: a felismerés a szövegfelismerés minőségén múlik; "
                            "elmosódott, kézírásos részek kimaradhatnak.")
    elif kit == ".docx":
        doc, bek, szeg = D.docx_szegmensek(ut)
        naplo(f"{len(szeg)} bekezdés. Felismerés…")
        tal, tabla = motor.dokumentum(szeg, kategoriak, naplo)
        cel = os.path.join(kimeneti_mappa, f"{nev}_anonim.docx")
        D.docx_kitakar(doc, bek, tal, tabla, cel)
        megj.append("Beágyazott képek, megjegyzések, követett változások és szövegdobozok tartalmát a program nem vizsgálta.")
    elif kit in (".xlsx", ".xlsm"):
        wb, szeg, terkep = D.xlsx_szegmensek(ut)
        naplo(f"{len(szeg)} kitöltött sor. Felismerés…")
        tal, tabla = motor.dokumentum(szeg, kategoriak, naplo)
        cel = os.path.join(kimeneti_mappa, f"{nev}_anonim{kit}")
        D.xlsx_kitakar(wb, szeg, terkep, tal, tabla, cel)
        megj.append("A szöveges cellákat, a munkalapneveket és a 8+ jegyű egész számcellákat (pl. számként tárolt "
                    "adószám) vizsgálta; a képleteket, megjegyzéseket, rejtett munkalapok külön jelzését és a képeket nem.")
    else:
        szoveg, kod = D.szoveg_olvas(ut)
        tal, tabla = motor.dokumentum([szoveg], kategoriak, naplo)
        cel = os.path.join(kimeneti_mappa, f"{nev}_anonim{kit}")
        open(cel, "w", encoding=kod if kod != "latin-1" else "utf-8").write(Motor.csere(szoveg, tal[0], tabla))

    lista = os.path.join(kimeneti_mappa, f"{nev}_{kit[1:]}_kitakarasi_lista_BELSO.html")
    D.lista_html(os.path.basename(ut), tabla, megj, lista)
    naplo(f"Kész: {len(tabla)} különböző elem kitakarva.")
    return cel, lista, len(tabla)

"""Átnézéses mód vége-végig próba (a webes végpontokon át): találatlista, egymás melletti sorok, megtartás,
további kitakarás, újrafuttatás, lezárás. Kitalált adatokkal."""
import io, os, sys, time, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import docx
from fastapi.testclient import TestClient
import app as A
from motor import Motor

def kozep(t):
    d = docx.Document()
    for x in t: d.add_paragraph(x)
    b = io.BytesIO(); d.save(b); return b.getvalue()

SZ = ["Vállalkozási szerződés", "Megrendelő: Kovács Péter, Debrecen, Kossuth utca 12.",
      "Vállalkozó: Mintaház Építő Kft., képviseli: Szabó Anna ügyvezető.",
      "A munka tárgya a csarnok szerkezetépítése. Kapcsolattartó még Gombos Lajos is."]
ok = fail = 0
def ell(felt, nev):
    global ok, fail
    if felt: ok += 1; print("  OK  ", nev)
    else: fail += 1; print("  HIBA", nev)

A._motor["m"] = Motor(naplo=lambda *a: None)
c = TestClient(A.app, base_url="http://127.0.0.1:8765", headers={"X-Anon-Kulcs": A.KULCS})
def var(mid):
    for _ in range(600):
        a = c.get(f"/allapot/{mid}").json()
        if a["kesz"]: return a
        time.sleep(0.5)
    raise SystemExit("időtúllépés")

r = c.post("/feldolgoz", files=[("fajlok", ("szerzodes.docx", kozep(SZ)))], data={"kategoriak": "SZEMÉLY,CÉG,CÍM,ELÉRHETŐSÉG,AZONOSÍTÓ", "atnez": "1"}).json()
mid = r["id"]; a = var(mid)
ell(a["atnez"], "átnézési mód be, az eredeti megmaradt")
d = c.get(f"/atnez/{mid}/0").json()
ell(d["tipus"] == "szoveg" and len(d["sorok"]) >= 4, "egymás melletti sorok")
nevek = [t["eredeti"] for t in d["talalatok"]]
print("   találatok:", nevek)
ell(any("Kovács" in n for n in nevek), "Kovács Péter kitakarva az első futásban")
ell(any(s["v"] for s in d["sorok"]) and all(isinstance(x, list) for s in d["sorok"] for x in s["a"]), "változások jelölve")
ell(not any("csarnok" in n.lower() for n in nevek), "a „csarnok” szó nem volt találat (ezt adjuk hozzá)")
kov = next(t for t in d["talalatok"] if "Kovács" in t["eredeti"])
r = c.post(f"/ujra/{mid}/0", json={"megtartott": [{"eredeti": kov["eredeti"], "alap": kov["alap"], "kategoria": kov["kategoria"]}],
                                   "hozzaadott": [{"szoveg": "csarnok", "kategoria": "CÉG"}]})
ell(r.status_code == 200, "újrafuttatás elindult")
a = var(mid)
d2 = c.get(f"/atnez/{mid}/0").json()
szoveg_ki = "\n".join("".join(x[0] for x in s["b"]) for s in d2["sorok"])
print("   kimenet:", szoveg_ki.replace("\n", " | "))
ell("Kovács" in szoveg_ki, "a megtartott név nem lett kitakarva")
ell("csarnok" not in szoveg_ki, "a kézzel hozzáadott név kitakarva")
ell("Szabó" not in szoveg_ki, "a többi találat továbbra is kitakarva")
ell(any("Kovács" in m["eredeti"] for m in d2["megtartott"]), "a megtartott lista megmaradt")
fajlok = [f for f in a["fajlok"]]
ell(len([f for f in fajlok if f.endswith("_anonim.docx") or "_anonim" in f and f.endswith(".docx")]) == 1, "egyetlen kimeneti docx (a régi törölve)")
ell(c.get(f"/oldal/{mid}/0/0/eredeti").status_code in (400, 404), "szöveges fájlra nincs oldalkép")
# PDF-oldalkép: a kimeneti docx-et nem, de a lista-végpontok hibaellenőrzése
ell(c.get(f"/atnez/{mid}/5").status_code == 404, "nem létező fájlindex 404")
mapp = A._munkak[mid]["ideiglenes"]
ell(os.path.isdir(mapp), "az eredeti átnézés alatt a gépen van")
c.post(f"/lezar/{mid}")
ell(not os.path.exists(mapp), "lezárás után az eredeti törölve")
ell(c.get(f"/atnez/{mid}/0").status_code == 410, "lezárás után nincs átnézés (410)")
# átnézés nélkül nem marad meg az eredeti
r = c.post("/feldolgoz", files=[("fajlok", ("masik.docx", kozep(SZ)))], data={"kategoriak": "SZEMÉLY", "atnez": "0"}).json()
a = var(r["id"]); ell(not a["atnez"] and A._munkak[r["id"]]["ideiglenes"] is None, "átnézés nélkül az eredeti azonnal törlődik")
print(f"\n{ok} OK, {fail} hiba"); sys.exit(1 if fail else 0)

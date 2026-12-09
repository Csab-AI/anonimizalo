"""Független mérés: ai4privacy/pii-masking-openpii-1m, validációs rész, magyar nyelvű sorok (szintetikus).
Futtatás: python tesztkeszlet/fuggetlen/ertekel.py  (első futáskor letölti a ~150 MB-os parquet-fájlt)
Figyelem: az EU-PII modellt ugyanennek az adatkészletnek a tanító részén tanították, ezért ez a mérés
az EU-PII számára kedvező; a szabályok és a huBERT hatását viszont jól mutatja."""
import json, os, sys, time, collections
ITT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(ITT)))
MINTA = os.path.join(ITT, "hu400.json")
if not os.path.exists(MINTA):
    import urllib.request, pandas as pd
    pq = os.path.join(ITT, "val0.parquet")
    if not os.path.exists(pq):
        urllib.request.urlretrieve("https://huggingface.co/api/datasets/ai4privacy/pii-masking-openpii-1m/parquet/default/validation/0.parquet", pq)
    df = pd.read_parquet(pq, columns=["source_text", "privacy_mask", "language"])
    s = df[df.language == "hu"].sample(400, random_state=7)
    json.dump([{"text": t, "spans": [{"label": m["label"], "start": int(m["start"]), "end": int(m["end"]), "value": m["value"]}
                                     for m in pm]} for t, pm in zip(s.source_text, s.privacy_mask)],
              open(MINTA, "w", encoding="utf-8"), ensure_ascii=False)
from motor import Motor, ALAP_BE, EU_MAP, HU_MAP
rows = json.load(open(MINTA, encoding='utf-8'))
CEL = {"GIVENNAME": "SZEMÉLY", "SURNAME": "SZEMÉLY", "EMAIL": "ELÉRHETŐSÉG", "TELEPHONENUM": "ELÉRHETŐSÉG",
       "CITY": "CÍM", "STREET": "CÍM", "BUILDINGNUM": "CÍM", "ZIPCODE": "CÍM",
       "CREDITCARDNUMBER": "AZONOSÍTÓ", "IDCARDNUM": "AZONOSÍTÓ", "DRIVERLICENSENUM": "AZONOSÍTÓ",
       "TAXNUM": "AZONOSÍTÓ", "SOCIALNUM": "AZONOSÍTÓ", "PASSPORTNUM": "AZONOSÍTÓ"}
m = Motor(naplo=lambda *a: None)
def ertekel(nev, felismero):
    lefed = collections.Counter(); ossz = collections.Counter(); talalt_kar = jo_kar = 0; t0 = time.time()
    for r in rows:
        t = r["text"]; spans = felismero(t)
        fed = [0] * len(t)
        for a, b in spans:
            for i in range(a, min(b, len(t))): fed[i] = 1
        arany = []
        for g in r["spans"]:
            if g["label"] not in CEL: continue
            k = CEL[g["label"]]; ossz[k] += 1
            n = sum(fed[g["start"]:g["end"]]) / max(1, g["end"] - g["start"])
            if n >= 0.8: lefed[k] += 1
        arany_gold = [0] * len(t)
        for g in r["spans"]:
            for i in range(g["start"], g["end"]): arany_gold[i] = 1
        for i, f in enumerate(fed):
            if f and not t[i].isspace():
                talalt_kar += 1; jo_kar += arany_gold[i]
    ossz_all = sum(ossz.values()); lef_all = sum(lefed.values())
    print(f"\n{nev}  ({time.time()-t0:.0f} s)")
    for k in sorted(ossz): print(f"  {k:12} {lefed[k]:4}/{ossz[k]:<4} {100*lefed[k]/ossz[k]:5.1f}%")
    print(f"  ÖSSZESEN     {lef_all}/{ossz_all}  {100*lef_all/ossz_all:.1f}%   pontosság (kitakart karakterek jogos része): {100*jo_kar/max(1,talalt_kar):.1f}%")
    return lef_all/ossz_all
def teljes(t):
    tal, _ = m.dokumentum([t], set(ALAP_BE), lambda *a: None)
    return [(a, b) for a, b, *_ in tal[0]]
def csak_eu(t):
    return [(a, b) for a, b, k, sc in m.eu.talalatok(t) if k in ALAP_BE]
def csak_hu(t):
    return [(a, b) for a, b, k, sc in m.hu.talalatok(t) if k in ALAP_BE]
ertekel("Csak a magyar névfelismerő (huBERT)", csak_hu)
ertekel("Csak az EU-PII modell", csak_eu)
ertekel("Teljes anonimizáló (két modell + szabályok + továbbterjesztés)", teljes)

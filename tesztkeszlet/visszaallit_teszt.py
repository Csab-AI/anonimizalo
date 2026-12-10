"""A visszaállítás ellenőrzése: kulcsépítés, ragozás (hangrend, hasonulás, kötőjel), ismeretlen álnév."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import visszaallit as V


def tabla():
    e = lambda al, k, er, to, rag, db: {"alnev": al, "kategoria": k, "eredeti": er, "to": to, "rag": rag, "db": db}
    return {("SZEMÉLY", "a"): e("[SZEMÉLY-1]", "SZEMÉLY", "Kovács Péternek", "Kovács Péter", "nek", 2),
            ("SZEMÉLY", "b"): e("[SZEMÉLY-1]", "SZEMÉLY", "Péter", "Péter", "", 3),
            ("SZEMÉLY", "c"): e("[SZEMÉLY-2]", "SZEMÉLY", "Nagy Anna", "Nagy Anna", "", 1),
            ("CÉG", "d"): e("[CÉG-1]", "CÉG", "Omega Kft.-nek", "Omega Kft.", "nek", 1),
            ("CÉG", "e"): e("[CÉG-2]", "CÉG", "Hugging Face", "Hugging Face", "", 1)}


ESETEK = [
    ("[SZEMÉLY-1]-nek", "Kovács Péternek"), ("[SZEMÉLY-1]-nak", "Kovács Péternek"),     # hangrend a névhez igazodik
    ("[SZEMÉLY-1]-val", "Kovács Péterrel"), ("[SZEMÉLY-2]-val", "Nagy Annával"),        # hasonulás, tővégi a nyúlása
    ("[SZEMÉLY-2]-hoz", "Nagy Annához"), ("[CÉG-1]-nek", "Omega Kft.-nek"),              # Kft.-nek
    ("[CÉG-2]-ről", "Hugging Face-ről"),                                                 # eredetileg kötőjeles: marad
    ("[CÉG-1]-szolgáltatás", "Omega Kft.-szolgáltatás"),                                 # nem rag: a kötőjeles összetétel marad
    ("[ SZEMÉLY - 2 ]", "Nagy Anna"), ("[SZEMÉLY-1].", "Kovács Péter."),
]


def main():
    kulcs = V.kulcs_epit(tabla()); hibak = 0
    for be, var in ESETEK:
        ki, _ = V.visszaallit(be, kulcs)
        if ki != var: print(f"HIBA  {be!r} → {ki!r} (várt: {var!r})"); hibak += 1
    ki, jel = V.visszaallit("[SZEMÉLY-9] és [CÉG-1]", kulcs)
    if jel["ismeretlen"] != ["[SZEMÉLY-9]"] or "[SZEMÉLY-9]" not in ki: print("HIBA  ismeretlen álnév kezelése"); hibak += 1
    print(f"{len(ESETEK) + 1} eset, {hibak} hiba"); sys.exit(1 if hibak else 0)


if __name__ == "__main__": main()

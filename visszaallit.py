"""Visszaállítás: az anonimizált szövegben (pl. egy MI-szolgáltatás válaszában) az álneveket a helyi kulcs
alapján visszacseréli az eredeti nevekre. Csak szabványos Pythont használ, az asztali program és a böngészős
(Pyodide) változat ugyanezt a fájlt futtatja; semmi nem hagyja el a gépet."""
import json
import re
from collections import defaultdict

KULCS_VERZIO = 1
_BETU = "a-záéíóöőúüűA-ZÁÉÍÓÖŐÚÜŰ"
_MGH = set("aáeéiíoóöőuúüű")
_DIGRAF = ("dzs", "cs", "dz", "gy", "ly", "ny", "sz", "ty", "zs")


def kulcs_epit(tabla):
    """A kitakarási tábla gépi kulcsa: álnevenként az eredeti név (tő) és az előfordult alakok."""
    csoport = defaultdict(list)
    for (k, _), e in tabla.items():
        csoport[e["alnev"]].append(e)
    elemek = []
    for alnev, es in csoport.items():
        def tiszta(e):
            to = (e.get("to") or e["eredeti"]).strip()
            return re.sub(r"\s+", " ", to).strip(" ,;:")
        # fő név: a leghosszabb tő (a teljes név; a rövid említés a visszaállításkor a teljes névre bővül,
        # de a név egyetlen része sem vész el), egyenlőségnél a gyakoribb
        jelolt = sorted(es, key=lambda e: (-len(re.sub(r"\W", "", tiszta(e))), -e["db"]))
        ragosak = [e for e in es if e.get("rag")]
        kotojel = None if not ragosak else \
            sum(e["eredeti"].lower().rstrip(" .,;:").endswith("-" + e["rag"].lower()) for e in ragosak) * 2 > len(ragosak)
        elemek.append({
            "alnev": alnev, "kategoria": es[0]["kategoria"], "to": tiszta(jelolt[0]), "kotojel": kotojel,
            "valtozatok": [{"eredeti": re.sub(r"\s+", " ", e["eredeti"]).strip(), "to": tiszta(e),
                            "rag": e.get("rag", ""), "db": e["db"]}
                           for e in sorted(es, key=lambda e: -e["db"])],
        })
    elemek.sort(key=lambda x: (x["kategoria"], int(re.search(r"(\d+)\]$", x["alnev"]).group(1))
                               if re.search(r"(\d+)\]$", x["alnev"]) else 0))
    return json.dumps({"verzio": KULCS_VERZIO,
                       "figyelem": "BELSŐ – a kulccsal az anonimizált szöveg visszafejthető, ne add tovább.",
                       "kulcs": elemek}, ensure_ascii=False, indent=1)


def _hasonul(to, rag):
    """A -val/-vel rag hasonulása és a tő végi a/e nyúlása (Péter + vel → Péterrel, Anna + val → Annával)."""
    if not rag[:1] == "v" or not to: return to + rag
    v = to[-1]
    kisebb = to.lower()
    if v.lower() in _MGH:
        nyujt = {"a": "á", "e": "é", "A": "Á", "E": "É"}
        return to[:-1] + nyujt.get(v, v) + rag
    for d in _DIGRAF:
        if kisebb.endswith(d): return to + d + rag[1:]
    if v.isalpha(): return to + v.lower() + rag[1:]
    return to + "-" + rag


# váltakozó ragok: (hátsó, elöl-kerekítetlen, elöl-kerekített) – a tő utolsó magánhangzója dönt
_CSALAD = [("nak", "nek", "nek"), ("ban", "ben", "ben"), ("ba", "be", "be"), ("ból", "ből", "ből"), ("tól", "től", "től"),
           ("ról", "ről", "ről"), ("nál", "nél", "nél"), ("ra", "re", "re"), ("on", "en", "ön"), ("hoz", "hez", "höz"),
           ("val", "vel", "vel"), ("ak", "ek", "ek"), ("at", "et", "öt"), ("ot", "et", "öt"), ("ok", "ek", "ök"),
           ("ának", "ének", "ének"), ("ától", "étől", "étől"), ("ával", "ével", "ével"), ("ánál", "énél", "énél"),
           ("án", "én", "én"), ("ára", "ére", "ére")]
_HATSO, _ELSO, _KEREK = set("aáoóuú"), set("eéií"), set("öőüű")


def _illeszt(to, rag):
    """A rag magánhangzó-illesztése a névhez (a szöveget író MI nem tudja, melyik név milyen hangrendű)."""
    szo = re.findall(r"[^\W\d_]+", to)
    if not szo or not szo[-1][-1:].isalpha() or szo[-1].isupper() and len(szo[-1]) > 1: return rag
    mgh = [c for c in szo[-1].lower() if c in _HATSO | _ELSO | _KEREK]
    if not mgh: return rag
    for csal in _CSALAD:
        if rag in csal:
            v = mgh[-1]
            return csal[0] if v in _HATSO else csal[2] if v in _KEREK else csal[1]
    return rag


def rag_hozzaad(to, rag, kotojel=False):
    """Az eredeti név tövéhez a rag. Kötőjellel, ha a tő nem betűre végződik (Kft.-nek, 12-nek) vagy a név eredetileg is
    kötőjellel ragozódott (Face-ről); különben egybe, a -val/-vel hasonulásával (Péterrel, Annával)."""
    if not rag: return to
    rag = _illeszt(to, rag)
    if kotojel or not to[-1:].isalpha():
        if re.search(r"(?i)\b(kft|zrt|nyrt|bt|rt|kkt|szövetkezet)$", to): to += "."      # Kft.-nek
        return to + "-" + rag
    if rag in ("val", "vel", "vá", "vé"): return _hasonul(to, rag)
    if to[-1] in "aeAE" and not rag.startswith("ék"):            # Béla → Bélának, Anna → Annához
        return to[:-1] + {"a": "á", "e": "é", "A": "Á", "E": "É"}[to[-1]] + rag
    return to + rag


_RAGOK = ("nek", "nak", "ben", "ban", "ba", "be", "ból", "ből", "tól", "től", "ról", "ről", "hoz", "hez", "höz",
          "val", "vel", "ra", "re", "on", "en", "ön", "nál", "nél", "ért", "ig", "ként", "ék", "ékat", "ékkal", "ékhez",
          "ékért", "ékkel", "ékra", "ékről", "ékból", "ékban", "ékben", "ékot", "ékét", "ékéi", "é", "i", "t", "at",
          "et", "ot", "öt", "án", "én", "ára", "ére", "ától", "étől", "ával", "ével", "ának", "ének", "ánál", "énél")


def visszaallit(szoveg, kulcs_json):
    """(visszaállított szöveg, jelentés). A jelentés: {"db": cserék száma, "ismeretlen": [álnevek, amelyek nincsenek
    a kulcsban], "ragozott": hány helyen kellett ragot hozzátenni (ezeket érdemes átfutni)}."""
    kulcs = json.loads(kulcs_json) if isinstance(kulcs_json, str) else kulcs_json
    nevek = {e["alnev"]: e for e in kulcs["kulcs"]}
    if not nevek: return szoveg, {"db": 0, "ismeretlen": [], "ragozott": 0}
    kat = sorted({e["kategoria"] for e in nevek.values()}, key=len, reverse=True)
    ragrx = "|".join(sorted(_RAGOK, key=len, reverse=True))
    rx = re.compile(r"\[\s*(" + "|".join(re.escape(k) for k in kat) + r")\s*[-–]\s*(\d+)\s*\]"
                    r"(?:-(" + ragrx + r")(?![" + _BETU + r"])|(" + ragrx + r")(?![" + _BETU + r"]))?")
    jel = {"db": 0, "ismeretlen": [], "ragozott": 0}

    def csere(m):
        al = f"[{m.group(1)}-{m.group(2)}]"
        e = nevek.get(al)
        if e is None:
            if al not in jel["ismeretlen"]: jel["ismeretlen"].append(al)
            return m.group(0)
        rag = (m.group(3) or m.group(4) or "")
        jel["db"] += 1
        if not rag: return e["to"]
        jel["ragozott"] += 1
        kj = e.get("kotojel")
        if kj is None: kj = e["kategoria"] not in ("SZEMÉLY", "CÍM")
        return rag_hozzaad(e["to"], rag, kj)

    return rx.sub(csere, szoveg), jel

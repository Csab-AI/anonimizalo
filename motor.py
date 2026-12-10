"""Anonimizáló motor – helyben fut, semmit nem küld ki a gépről.

Felismerés három forrásból, ezek uniója:
  A  EU-PII modell (bardsai/eu-pii-anonimization-multilang-v3, Apache-2.0, 24 EU-nyelv, magyar is)
  B  magyar névfelismerő (NYTK/named-entity-recognition-nerkor-hubert-hungarian, Apache-2.0)
  R  szabályok (e-mail, telefon, adószám, cégjegyzékszám, bankszámla, IBAN, NÜJ, kamarai szám, hrsz.)
Utána továbbterjesztés (T): egy megtalált név vagy cégnév minden további előfordulása is kitakarásra kerül.
Saját listák (L): mindig_takard.txt, soha_ne_takard.txt.
"""
import json, os, re, unicodedata
from collections import defaultdict

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ITT = os.path.dirname(os.path.abspath(__file__))
MODELLEK = os.path.join(ITT, "modellek")

# ---------------------------------------------------------------- kategóriák
KATEGORIAK = {
    "SZEMÉLY": "Személynév",
    "CÉG": "Cég- és szervezetnév",
    "ELÉRHETŐSÉG": "E-mail, telefon, web",
    "AZONOSÍTÓ": "Adószám, cégjegyzék, bankszámla, NÜJ, kamarai szám stb.",
    "CÍM": "Cím, helyszín, helyrajzi szám",
    "KÜLÖNLEGES": "Különleges személyes adat (egészség, vallás stb.) – kísérleti, hiányos",
    "ÖSSZEG": "Pénzösszeg (pénznemmel írt összegek és Excel-árak; PDF-táblázat puszta számait nem)",
    "DÁTUM": "Dátum, időpont",
}
ALAP_BE = ["SZEMÉLY", "CÉG", "ELÉRHETŐSÉG", "AZONOSÍTÓ", "CÍM"]

EU_MAP = {
    "PERSON_NAME": "SZEMÉLY", "PERSON_ALIAS": "SZEMÉLY",
    "ORGANIZATION_NAME": "CÉG",
    "EMAIL_ADDRESS": "ELÉRHETŐSÉG", "PHONE_NUMBER": "ELÉRHETŐSÉG", "CONTACT_HANDLE": "ELÉRHETŐSÉG",
    "IDENTIFYING_LINK": "ELÉRHETŐSÉG",
    "PERSON_IDENTIFIER": "AZONOSÍTÓ", "DATE_OF_BIRTH": "AZONOSÍTÓ", "ACCOUNT_IDENTIFIER": "AZONOSÍTÓ",
    "AUTH_SECRET": "AZONOSÍTÓ", "BANK_ACCOUNT_IDENTIFIER": "AZONOSÍTÓ", "PAYMENT_CARD": "AZONOSÍTÓ",
    "PAYMENT_CARD_SECURITY": "AZONOSÍTÓ", "DOCUMENT_IDENTIFIER": "AZONOSÍTÓ", "VEHICLE_IDENTIFIER": "AZONOSÍTÓ",
    "ORGANIZATION_IDENTIFIER": "AZONOSÍTÓ", "DEVICE_IDENTIFIER": "AZONOSÍTÓ", "IP_ADDRESS": "AZONOSÍTÓ",
    "POSTAL_ADDRESS": "CÍM", "LOCATION": "CÍM", "GEO_LOCATION": "CÍM",
    "HEALTH_DATA": "KÜLÖNLEGES", "BIOMETRIC_DATA": "KÜLÖNLEGES", "ETHNIC_ORIGIN": "KÜLÖNLEGES",
    "POLITICAL_OPINION": "KÜLÖNLEGES", "RELIGION_OR_BELIEF": "KÜLÖNLEGES", "SEXUAL_ORIENTATION": "KÜLÖNLEGES",
    "TRADE_UNION_MEMBERSHIP": "KÜLÖNLEGES", "CRIMINAL_OFFENCE_DATA": "KÜLÖNLEGES",
    "FINANCIAL_AMOUNT": "ÖSSZEG", "DATE_TIME": "DÁTUM",
    # nem takarjuk: PERSON_ROLE_OR_TITLE, PERSON_ATTRIBUTE, PROPER_NAME, URL, DOCUMENT_REFERENCE
}
HU_MAP = {"PER": "SZEMÉLY", "ORG": "CÉG", "LOC": "CÍM"}  # MISC: nem takarjuk

_ID_KAT = ("AZONOSÍTÓ",)

# ---------------------------------------------------------------- szabályok
SZABALYOK = [
    ("ELÉRHETŐSÉG", r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}(?![\w-])"),
    ("ELÉRHETŐSÉG", r"(?:\+36|\b06)[\s/\-]?\(?\d{1,2}\)?[\s/\-]?\d{3}[\s\-]?\d{3,4}\b"),
    ("ELÉRHETŐSÉG", r"(?:\+36|\b06)[\s/\-]?\d{1,2}[\s/\-]?\d{3,4}-\s*\n\s*\d{2,4}\b"),   # sortöréssel kettévágott
    ("ELÉRHETŐSÉG", r"(?:\+36|\b06)[ \t/\-]?\(?\d{1,2}\)?[ \t/]*\r?\n[ \t]*\d{3}[ \-]?\d{3,4}\b"),   # sortörés a körzetszám után
    ("ELÉRHETŐSÉG", r"(?<![\d/])(?:20|30|31|50|70)\s?/\s?\d{3}[\s\-]?\d{3,4}\b"),
    ("ELÉRHETŐSÉG", r"(?<![\w/.,])[14t]-?36 (?:1|20|30|31|50|70|\d{2}) \d{3} \d{3,4}(?![\d.,])"),   # OCR: „+36” → „436”, „136”, „t-36”
    ("ELÉRHETŐSÉG", r"(?<![\d/.,])36[ \-]?(?:20|30|31|50|70)[ \-]?\d{3}[ \-]?\d{3,4}(?![\d.,])"),   # OCR: a „+” elmaradt (3630…)
    ("ELÉRHETŐSÉG", r"\b(?:https?://|www\.)\S+"),
    ("AZONOSÍTÓ", r"\b\d{8}-\d-\d{2}\b"),                        # adószám
    ("AZONOSÍTÓ", r"\b\d{10}\b(?=.{0,40})"),                    # adóazonosító jel (10 jegy) – szűrve lent
    ("AZONOSÍTÓ", r"\b\d{2}-\d{2}-\d{6}\b"),                     # cégjegyzékszám
    ("AZONOSÍTÓ", r"\b\d{8}-\d{8}(?:-\d{8})?\b"),                # bankszámlaszám
    ("AZONOSÍTÓ", r"\bHU\d{2}(?:\s?\d{4}){6}\b"),                # IBAN
    ("AZONOSÍTÓ", r"(?i)(?:N[ÜU]J|NUJ)[\s.:\-]*(?:sz(?:áma|\.)?)?[\s.:\-]*\d{9}\b"),
    ("AZONOSÍTÓ", r"\b\d{9}\b"),                                 # 9 jegyű (NÜJ jellegű) – szűrve lent
    ("AZONOSÍTÓ", r"\b(?:MV|MÉK|MMK|MK)[\s-]?[A-ZÉ]{1,3}[\s-]?[A-Z]?\d{2}[-\s]?\d{4,5}\b"),  # kamarai szám
    ("AZONOSÍTÓ", r"(?i)\b(?:ir(?:atazonosító)?)[\s.:-]*IR-\d{6,}/\d{4}\b|\bIR-\d{6,}/\d{4}\b"),
    ("AZONOSÍTÓ", r"\b\d{6}[A-Z]{2}\b"),                         # személyi igazolvány
    ("AZONOSÍTÓ", r"\b[A-Z]{4}-\d{3}\b|\b[A-Z]{2} [A-Z]{2}-\d{3}\b"),   # rendszám (2022-től)
    ("AZONOSÍTÓ", r"(?<![\w\-/])(?!MSZ|DIN|ISO|ENV|OTS|TÉK|ÉTK)[A-Z]{3}-\d{3}(?![\w\-/])"),   # rendszám (régi); tervlapszám része nem (PLN-LAY-001-V4)
    ("AZONOSÍTÓ", r"(?<![\w/\-])(?:[ÉGVTK][A-Z]{0,2}|M[EVÉ]-[A-ZÉ]{1,3}|MMK|MÉK)(?:/\d{1,2})?[ \-]\d{2}-\d{4,5}\b"),   # kamarai névjegyzéki szám (É/1 09-0731)
    # tervezői/szakértői jogosultság a rajzpecséten: SZÉS-1-T 05-1215, KÉ-K 09-0880, TUÉ.: 03-0908, V-TUJ 01-9333
    ("AZONOSÍTÓ", r"(?<![\w/\-])(?!(?:MSZ|ISO|DIN|ÉTK|TÉK|OTÉK)\b)[A-ZÁÉÍÓÖŐÚÜŰ]{1,5}(?:[-,.][A-ZÁÉÍÓÖŐÚÜŰ0-9]{1,4}){0,3}(?:/\d{1,2})?\.?:?[ \-]\d{2}-\d{4,5}(?:/\d{4})?(?![\d\-])"),
    ("AZONOSÍTÓ", r"(?<![\w/\-])(?!(?:MSZ|ISO|DIN|EN|ÉTK|TÉK|OTÉK)-)[A-ZÁÉÍÓÖŐÚÜŰ]{2,4}-\d{1,4}/(?:19|20)\d{2}(?![\d/\-])"),   # szakértői szám (FSZ-43/2010)
    ("AZONOSÍTÓ", r"\b[A-ZÉ]{0,5}-?\d{2}/\d{2,6}-\d{1,3}/\d{4}\b"),   # hatósági iktatószám (pl. ÉTDR-06/1472-27/2026)
    ("CÍM", r"(?i)\b\d{1,5}(?:/\d{1,4}){0,3}\s?hrsz\b|\bhrsz\.?\s*:?\s*\d{1,5}(?:/\d{1,4}){0,3}"),
    ("CÍM", r"\b[1-9]\d{3}\s+[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+,\s*[A-ZÁÉÍÓÖŐÚÜŰ][\wáéíóöőúüű.\- ]{1,40}?\s(?:utca|út|útja|tér|tere|körút|krt\.|u\.|sor|köz|dűlő)\s*\d+[\w/\-]*\.?"),
]
_SZABALY_RX = [(k, re.compile(p)) for k, p in SZABALYOK]
# „a VSZ-2026/0417 számú szerződés” – iratszám a megnevezés előtt (szabvány, tervlap nem)
_SZAMU_IRAT = re.compile(r"(?<![\w/\-])((?=[\w\-/.]*\d)[A-ZÁÉÍÓÖŐÚÜŰ0-9][\w\-/.]{4,30}?)\.?\s+(?:számú|sz\.)\s+"
                         r"(?!terv|rajz|szabv|tétel|lap|melléklet)(?:(?!terv|rajz|szabv)\w+\s+){0,1}?(?:szerződés|ajánlat|megrendelés|megrendelő|jegyzőkönyv|levél|határozat|számla|jelentés|megállapodás|teljesítésigazolás)", re.I)
# pénzösszeg (csak ha a Pénzösszeg kategória be van kapcsolva)
_OSSZEG_RX = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:[ \u00a0.]\d{3})+|\d+)(?:,\d+)?(?:,-)?[ \u00a0]?(?:(?:ezer|millió|milliárd|e|m|mrd)[ \u00a0]?)?"
                        r"(?:Ft\b|HUF\b|forint\w*|EUR\b|€|euró\w*|USD\b)(?:[ \u00a0]?\+[ \u00a0]?(?:ÁFA|áfa))?"
                        r"|(?:€|EUR|HUF)[ \u00a0]?\d{1,3}(?:[ \u00a0.]\d{3})*(?:,\d+)?", re.U)
# építőipari gyártó- és terméknevek: önmagukban nem személyes adatok (cégformával – „Baumit Kft.” – igen)
GYARTOK_NYERS = """ytong xella baumit porotherm wienerberger leier austrotherm rehau vaillant knauf rigips sika mapei bramac
tondach velux schiedel isover ursa rockwool bachl masterplast ceresit henkel hilti bosch makita viessmann buderus
daikin grundfos wilo geberit hansgrohe grohe schneider legrand siemens hager peri doka semmelrock terran creaton lindab ruukki
kingspan dörken tyvek fakro internorm schüco aluprof reynaers cemix murexin kerakoll zalakerámia villeroy kaldewei ravak mofém
kludi purmo danfoss honeywell oventrop wavin pipelife caparol dulux tikkurila poli-farbe trilak supralux soudal 
bauder icopal bitumen dryvit thermotek nikecell graymix terranova lasselsberger frühwald kavics betonplasztika
swietelsky halfen schöck ancon würth heco spax rothoblaas egger kronospan osb bosig foamglas ravatherm styrofoam
fibran xps eps ariston saunier duval immergas baxi bosch-junkers fondital dunaferr radel korado kermi uponor henco
aquatherm valsir hauraton bettermann eaton moeller noark tracon stilo prodax lapp helukabel
hörmann schindler kone otis thyssenkrupp jansen heroal guardian saint-gobain trimo brucha alukönigstahl
tungsram osram philips ledvance zumtobel thorn tridonic assa abloy dorma geze roto siegenia winkhaus"""
GYARTOK = None
_KONTEXTUS_9 = re.compile(r"(?i)(n[üu]j|azonos|nyilvántart|taj|adó|igazolv|okmány|ügyszám|iktatósz|törzssz|biztosít|(?<![a-záéíóöőúüű])száma?\W*$)")
_OSSZEG_UTAN = re.compile(r"(?i)\s*(ft|huf|forint|eur|€|usd|db|kg|m2|m3|,-)")
# megszólítás, rang a név után: „Bíró úr”, „Kis doktornő” – a köznévi vezetéknév is név
_MEGSZOLITAS = re.compile(r"(?<![\w\-])([A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{2,}(?:-[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+)?)\s+"
                          r"(?:úr|asszony|doktor(?:nő)?|kolléga|kolléganő|bácsi|néni|elvtárs|mester)(?:[a-záéíóöőúüű]{0,5})(?![\w])")
_CSALAD_ELEJEN = re.compile(r"(?:^|(?<=[.!?:;|] )|(?<=\n))([A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{3,}ék(?:nak|nek|nál|nél|hoz|hez|tól|től|kal|kel))(?![\w\-])", re.M)
_MONDATKOZI_NAGY = re.compile(r"(?<=[a-záéíóöőúüű,;] )([A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{3,})(?![\w\-])")

# Címke: érték párok (űrlapok, névjegyzékek) – a sor végéig az érték a kitakarandó
CIMKES = re.compile(
    r"(?im)(?<![\w])(e-?mail|tel(?:efon)?(?:\s*/\s*fax)?|fax|mobil|név|eng\.?\s?sz|jogosultsági\s+szám|nüj(?:\s*szám)?|nuj"
    r"|adószám|adóazonosító(?:\s*jel)?|taj(?:\s*szám)?|személyi(?:\s*ig\w*)?|szig\.?\s*sz|lakcím|lakóhely|születési\s+\w+"
    r"|anyja\s+neve|mkik|mkkir|bankszámla(?:szám)?|számlaszám|ügyiratszám(?:\s*\([^)\n]{0,30}\))?|iktatószám|ügyszám"
    r"|(?:étdr\s+)?azonosító|szerződésszám|szerződés\s+száma|ajánlatszám|ajánlat\s+száma|jelentés\s+száma|munkaszám|projektszám"
    r"|megrendelésszám|megrendelés\s+száma|rendelésszám|kamarai\s+(?:nyilvántartási\s+)?szám|nyilvántartási\s+szám|cégjegyzékszám"
    r"|iktatási\s+szám|hivatkozási\s+szám|(?:jegyzőkönyv|napló|bizonylat|irat|ügyirat|levél|határozat|engedély|igazolás|dokumentum|okirat|számla)"
    r"\s*(?:sor)?szám(?:a)?|sorszám|helyrajzi\s+szám|hrsz)[ \t]*\.?[ \t]*(?:[:;][ \t]*(?:\|[ \t]*)?|\|[ \t]*)[—–-]?[ \t]*([^\n|]{2,80})")
CIMKE_KAT = {"e-mail": "ELÉRHETŐSÉG", "email": "ELÉRHETŐSÉG", "tel": "ELÉRHETŐSÉG", "fax": "ELÉRHETŐSÉG",
             "mobil": "ELÉRHETŐSÉG", "név": "SZEMÉLY", "lakcím": "CÍM", "lakóhely": "CÍM", "anyja": "SZEMÉLY",
             "születési": "AZONOSÍTÓ"}
# OCR-hibás e-mail (a @ helyén CO, O, b…): név.név…domain.hu
EMAIL_OCR = re.compile(r"(?<![\w@])[a-z][a-z0-9_\-]*\.[a-z0-9_.\-]{2,}\.(?:hu|com|eu|net|org|ro|sk|at|de|info|biz)\b")
# OCR-hibás telefonszám (a + helyén szám), sorvégi kötőjellel kettévágva
TEL_OCR = re.compile(r"(?<![\d/])\d?36\s?\d{1,2}\s?/\s?\d{3,4}-?\s?\d{0,4}")
TEL_FOLYT = re.compile(r"-[ \t]*\n[^\n\d]{0,40}?\(?(\d{2,4})\b")

# a modellek által gyakran tévesen névnek vélt általános szavak (sosem takarjuk önmagukban)
ALTALANOS = {
    "megrendelő", "vállalkozó", "alvállalkozó", "felek", "fél", "szerződő", "építtető", "kivitelező",
    "generálkivitelező", "fővállalkozó", "tervező", "műszaki", "ellenőr", "projektvezető", "építésvezető",
    "zrt", "kft", "bt", "kkt", "nyrt", "ev", "zrt.", "kft.", "bt.", "page", "oldal", "melléklet",
    "ptk", "áfa", "tv", "törvény", "rendelet", "korm", "hatóság", "kormányhivatal", "megyei", "járási",
    "törvényszék", "járásbíróság", "bíróság", "első", "építőipari", "kereskedelmi", "részvénytársaság",
    "társaság", "felelősségű", "korlátolt", "zártkörűen", "működő", "fedezetkezelő", "építtetői",
    "gépészet", "építészet", "elektromos", "építész", "statika", "tartószerkezet", "tűzvédelem", "szolgáltató",
    "debreceni", "budapesti", "magyar", "állami", "önkormányzat", "polgármesteri", "hivatal", "kamara",
    "név", "nev", "cím", "telefon", "e-mail", "email", "adószám", "székhely", "képviseli", "aláírás",
    "anyag", "díj", "munkanem", "egységár", "összeg", "nettó", "bruttó", "szakág", "acélszerkezet", "ft", "huf", "eur",
    "munkadíj", "anyagköltség", "díjköltség", "ár", "érték", "mennyiségi", "sorszám", "tételszám", "szöveg", "leírás",
    "fedlap", "főösszesítő", "összesítő", "költségvetés", "tételjegyzék", "zsaluzás", "betonozás", "vasszerelés",
    "picture", "image", "kép", "ábra", "logo", "logó", "összesen", "beosztás", "megjegyzés", "megnevezés", "tétel", "mennyiség", "egység", "dátum", "tárgy",
}


def _alap_halmaz(h):
    return {alap(w) for w in h}


def alap(s):
    """Ékezet- és kisbetű-független összehasonlítási alak (azonos hossz)."""
    return "".join((unicodedata.normalize("NFD", c)[0] if c.strip() else " ") for c in s).lower()


ALTALANOS_A = _alap_halmaz(ALTALANOS)
GYARTOK = _alap_halmaz(set(GYARTOK_NYERS.split()))
UTCA_SZAVAK = _alap_halmaz({"utca", "útja", "körút", "tere", "sétány", "fasor", "külterület", "belterület",
                            "zártkert", "helyrajzi", "szám", "emelet", "ajtó", "lépcsőház"})
# Rajzpecsét (tervlap-fejléc) feliratai magyarul és angolul. Egy űrlapon nincs mondat, a modell a csupa nagybetűs
# feliratokat (DRAWING, CLIENT, TERVEZŐ NEVE) gyakran cég- vagy személynévnek nézi. Ezek nem adatok, hanem mezőnevek.
RAJZPECSET = set("""
discipline disciplines szakág szakágak engineer name names tervező tervezője tervezők neve reg registration number engedély
engedélyszám szám signature aláírás drawing drawings drwaings drawned drawn tervszám scale lépték date dátum phase tervfajta
title rajz megnevezése megnevezés project projects projectnumber iktatószám address létesítmény név cím design by designed
general generál client építtető ground floor line level altitude above baltic balti feletti magasság padlóvonal szint version
verzió paper size rajzméret architecture architect építészet építész area tervezési terület of type subtype plans plan tervrajz
típus altípus rev nr no modification módosítás módosítások checked ellenőrizte approved jóváhagyta jóváhagyás rajzolta kiviteli
engedélyezési tender terv tervlap sheet vezető lead statika statikus épületgépészet gépészet erősáram gyengeáram villamos
tűzvédelem tűzvédelmi út közmű közművek talajmechanika hűtéstechnológia technológia alaprajz földszint emelet metszet
homlokzat átnézetes részlet csomópont gspublisherversion revision revízió status státusz owner contractor kivitelező
generálkivitelező megrendelő beruházó investor consultant manager checked by approved by drawn by
""".split())
CEGFORMA = re.compile(r"(?i)\b(zrt|kft|bt|nyrt|kkt|ev|e\.v|gmbh|ltd|llc|s\.?r\.?l|sp\. ?z ?o\.?o)\b\.?")
OSSZEG_MINTA = re.compile(r"^\d{1,3}(?:[ .]\d{3}){2,}(?:,\d+)?$")
TELEFON_JEL = re.compile(r"[+/()]|^0?6|^36|-")


# ---------------------------------------------------------------- ragok (név + toldalék)
# Hosszabb ragok elöl. "Erős": 3+ betűs, önmagában is leválasztható. "Rövid": csak akkor, ha a tő máshol is előfordul.
_RAG_EROS = ["éknek", "éknél", "éktől", "ékhez", "ékkel", "éknak", "ékét", "éké", "nak", "nek", "nál", "nél", "val", "vel",
             "ban", "ben", "ból", "ből", "ról", "ről", "tól", "től", "hoz", "hez", "höz", "ért", "ként", "stul", "stül", "ostul", "estül", "ék"]
_RAG_ROVID = ["ra", "re", "ba", "be", "ig", "ot", "et", "öt", "at", "on", "en", "ön", "t", "n", "é",
              "tol", "bol", "rol", "nal", "ert", "kent"]                 # az utolsó sor: ékezet nélkül írt ragok
_RAG_EK = sorted({"ék" + r for r in ("at", "et", "hoz", "hez", "ből", "ből", "ről", "ben", "re", "en", "kel", "kal", "é", "ig", "ért",
                                    "éhoz", "éhez", "énél", "étől", "ével", "ében", "ére")},
                 key=len, reverse=True)
_KOTOHANGZOS = {"ot", "et", "öt", "at", "on", "en", "ön"}                # csak mássalhangzóra végződő tő után
_MGH = "aáeéiíoóöőuúüű"
_V_HASONULT = re.compile(r"([bcdfghjklmnprstvzy])\1(al|el)$")
# nevek, amelyek vége ragnak látszik (Kornél ≠ Kor + nél)
_RAG_KIVETEL = {"kornél", "gellért", "esteban", "ruben", "alban", "pável", "ábel", "hummel", "menyhért", "albert",
                "róbert", "norbert", "herbert", "hubert", "gilbert", "lambert", "adalbert", "bernát", "dániel", "gábriel"}


# a továbbterjesztésben elfogadott toldalékok (ékezet nélküli alakban), a hasonult -val/-vel is
_RAG_MINTA = "|".join(sorted({alap(r) for r in _RAG_EROS + _RAG_ROVID + _RAG_EK}, key=len, reverse=True)) + r"|[b-df-hj-np-tv-z]{1,3}[ae]l"


def _rag_illik(to, rag):
    """Hangtani ellenőrzés: kötőhangzós rag csak mássalhangzó után (Péteren, de Lili+en nem), -n csak magánhangzó után."""
    if not to: return False
    v = to[-1].lower() in _MGH
    if rag in _KOTOHANGZOS: return not v
    if rag == "n": return v
    return True


def _rag_jeloltek(szo):
    """(tő, rag, erős?) jelöltek egy szó végéről; a tő végi á/é visszarövidül (Annát → Anna)."""
    ki, sz = [], szo.lower()
    if sz in _RAG_KIVETEL: return ki
    m = _V_HASONULT.search(sz)                          # Péterrel → Péter + vel
    if m and len(szo) - 3 >= 3:
        ki.append((szo[:-3], "v" + m.group(2), True))
    if sz.endswith(("al", "el")):                       # Moralesszel → Morales + vel (csak ismert tővel)
        for k in (2, 3):
            if len(szo) - 2 - k >= 3: ki.append((szo[:-(2 + k)], "v" + sz[-2:], False))
    for r in _RAG_EK:                                   # Nagyékat → Nagy + ékat (csak ismert tővel)
        if sz.endswith(r) and len(szo) - len(r) >= 3: ki.append((szo[:-len(r)], r, False))
    for lst, eros in ((_RAG_EROS, True), (_RAG_ROVID, False)):
        for r in lst:
            if sz.endswith(r) and len(szo) - len(r) >= 3:
                to = szo[:-len(r)]
                if not _rag_illik(to, r): continue
                if to[-1] in "áé":
                    ki.append((to[:-1] + {"á": "a", "é": "e"}[to[-1]], r, eros))
                ki.append((to, r, eros))
    return ki


def nev_bontas(felulet, ismert):
    """Név + rag; a családot jelölő -ék után álló rag is leválik (Kovácsékhoz → Kovács + ékhoz)."""
    to, rag = _nev_bontas1(felulet, ismert)
    if rag and rag != "ék" and to.lower().endswith("ék") and len(to) > 5:
        to2, rag2 = _nev_bontas1(to, ismert)
        if rag2 == "ék":
            if rag in ("val", "vel") and felulet.lower().endswith(("kkal", "kkel")): rag = "k" + rag[1:]
            return to2, "ék" + rag
    return to, rag


def _nev_bontas1(felulet, ismert):
    """Név + rag szétválasztása: ('Kovács Péternek', ...) → ('Kovács Péter', 'nek').
    ismert: a dokumentumban talált név- és cégalakok (alap formában)."""
    m = re.match(r"^(.*\.)-([a-záéíóöőúüű]+)$", felulet)          # Kft.-nek, Zrt.-vel
    if m: return m.group(1), m.group(2)
    szavak = felulet.rstrip(" .,:;").split(" ")
    utolso = szavak[-1]
    if not utolso[:1].isupper() or "-" in utolso[-3:]: return felulet, ""
    elotag = " ".join(szavak[:-1])
    def teljes(to): return (elotag + " " + to).strip()
    jeloltek = _rag_jeloltek(utolso)
    for to, rag, _ in jeloltek:                           # 1. a tő máshol is szerepel a dokumentumban
        if alap(teljes(to)) in ismert: return teljes(to), rag
    if elotag:                                            #    … vagy a név utolsó szava önállóan (Ungvári Benedeket + Benedek)
        for to, rag, _ in jeloltek:
            if len(to) >= 4 and alap(to) in ismert: return teljes(to), rag
    for to, rag, eros in jeloltek:                        # 2. erős rag, ismeretlen tő: csak ha a tő legalább 4 betű
        if eros and len(rag) >= 3 and len(to) >= 4 and not rag.startswith("ék"): return teljes(to), rag
    return felulet, ""


def szemely_kulcs(nev):
    """Névsorrend-független kulcs: „Váradi Lili” és „Lili Váradi” ugyanaz a személy."""
    szavak = [{"ifjabb": "ifj", "idosebb": "id"}.get(w.strip("."), w.strip(".")) for w in alap(nev).strip(" .,:;").split()]
    szavak = [w for w in szavak if w and w not in ("ozv", "ozvegy", "dr", "prof", "mr", "mrs")] or szavak
    return " ".join(sorted(szavak)) if len(szavak) > 1 else " ".join(szavak)


def helyettesito(e):
    """Az álnév a megtartott raggal: [SZEMÉLY-2]-nek."""
    return e["alnev"] + ("-" + e["rag"] if e.get("rag") else "")


SZUL_DATUM = re.compile(r"(?i)\bsz[üu]l\w*\.?[^\n.;]{0,30}?(\d{4}\.\s?(?:\d{1,2}\.|[a-záéíóöőúüű]{3,})\s?\d{1,2}\.?(?:-?[áée]n)?)")
# vezetéknevek, amelyek mondat elején többnyire köznévként, melléknévként állnak (Kis értékű, Nagy örömmel)
KOZSZO_NEV = _alap_halmaz({"kis", "nagy", "fehér", "fekete", "vörös", "vas", "hajnal", "ősz", "nyár", "tél", "tavasz", "barna",
                           "szőke", "király", "pap", "bíró", "sas", "farkas", "medve", "róka", "nyúl", "erdős", "mező", "hosszú",
                           "kövér", "sovány", "új", "jó", "szép", "bátor", "vitéz", "víg", "boldog", "kerek", "kedves", "balog",
                           "gazdag", "szegény", "magyar", "német", "horvát", "török", "rác", "lengyel", "olasz", "orosz",
                           "lakatos", "kovács", "szabó", "molnár", "takács", "asztalos", "kőműves", "ács", "bognár", "mészáros",
                           "juhász", "halász", "vadász", "kertész", "szűcs", "varga", "fazekas", "kádár", "pintér", "festő",
                           "szekeres", "kocsis", "kalmár", "bodnár", "bakos", "kántor", "deák", "diák", "kerekes", "süveges"})
TAJ_RX = re.compile(r"(?<![\d\-/])\d{3}[ \-]?\d{3}[ \-]?\d{3}(?![\d\-/])")


def adoszam_ervenyes(s):
    """Cég adószáma (8+1+2 jegy): a 8. jegy ellenőrző szám (9-7-3-1 súlyok), az áfakód 1–5."""
    d = [int(c) for c in s if c.isdigit()]
    if len(d) != 11 or d[8] not in (1, 2, 3, 4, 5): return False
    return (10 - sum(x * w for x, w in zip(d[:7], (9, 7, 3, 1, 9, 7, 3))) % 10) % 10 == d[7]


def taj_ervenyes(s):
    """TAJ-szám ellenőrző számjegye: az első 8 jegy 3-as és 7-es súlyokkal vett összegének utolsó jegye."""
    d = [int(c) for c in s if c.isdigit()]
    if len(d) != 9 or len(set(d)) == 1: return False
    return sum(x * (3 if i % 2 == 0 else 7) for i, x in enumerate(d[:8])) % 10 == d[8]


def _egy_elteres(a, b):
    """Legfeljebb egy betű csere/beszúrás/törlés."""
    if a == b: return True
    if len(a) == len(b): return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b): a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]: i += 1
    return a[i:] == b[i + 1:]


# ---------------------------------------------------------------- ONNX token-osztályozó
_BETU2 = re.compile(r"[^\W\d_]{2}")


class Osztalyozo:
    def __init__(self, mappa, ablak, atfedes, cimke_map, bert=False):
        self.tok = Tokenizer.from_file(os.path.join(mappa, "tokenizer.json"))
        self.tok.no_truncation(); self.tok.no_padding()
        so = ort.SessionOptions(); so.intra_op_num_threads = max(1, os.cpu_count() or 2)
        self.sess = ort.InferenceSession(os.path.join(mappa, "model_int8.onnx"), so, providers=["CPUExecutionProvider"])
        cfg = json.load(open(os.path.join(mappa, "config.json"), encoding="utf-8"))
        self.id2 = {int(k): v for k, v in cfg["id2label"].items()}
        spec = self.tok.encode("x").ids
        self.cls, self.sep = spec[0], spec[-1]
        self.ablak, self.atfedes, self.bert = ablak, atfedes, bert
        tipusok = sorted({l.split("-", 1)[1] for l in self.id2.values() if l != "O"})
        self.tipusok = tipusok
        L = len(self.id2); T = len(tipusok)
        self.M = np.zeros((L, T + 1), dtype=np.float32)
        self.isb = np.zeros(L, dtype=np.float32)
        for i, l in self.id2.items():
            if l == "O": self.M[i, T] = 1
            else:
                self.M[i, tipusok.index(l.split("-", 1)[1])] = 1
                if l.startswith(("B-", "S-")): self.isb[i] = 1
        self.cimke_map = cimke_map
        self.innames = [i.name for i in self.sess.get_inputs()]

    def _futtat(self, ids):
        x = np.array([[self.cls] + ids + [self.sep]], dtype=np.int64)
        feed = {"input_ids": x, "attention_mask": np.ones_like(x)}
        if "token_type_ids" in self.innames: feed["token_type_ids"] = np.zeros_like(x)
        lg = self.sess.run(None, feed)[0][0][1:-1]
        lg = lg - lg.max(-1, keepdims=True); p = np.exp(lg); p /= p.sum(-1, keepdims=True)
        return p

    def tokenvalsz(self, szoveg):
        """Tokenenként (kezdő karakter, típus-valószínűség, B-valószínűség). Rajzon, táblázatban sok a csak számot
        tartalmazó és az ismétlődő sor (méret, helyiségkód, fejléc): ilyenkor a modell a betűt tartalmazó sorok első
        példányát kapja meg, és az eredmény minden előfordulásra visszakerül. Folyó szövegnél nincs változás."""
        sorok, hol, red, rp, p = {}, {}, [], 0, 0
        for sor in szoveg.split("\n"):
            if _BETU2.search(sor):
                ro = sorok.get(sor)
                if ro is None:
                    ro = sorok[sor] = rp; red.append(sor); hol[ro] = []; rp += len(sor) + 1
                hol[ro].append(p)
            p += len(sor) + 1
        R = "\n".join(red)
        if len(R) > 0.8 * len(szoveg): return self._tokenvalsz(szoveg)
        st, acc, bm = self._tokenvalsz(R)
        kezd = np.array(sorted(hol)); idx, uj = [], []
        for i, a in enumerate(st):
            ro = int(kezd[np.searchsorted(kezd, a, side="right") - 1])
            for o in hol[ro]: idx.append(i); uj.append(o + a - ro)
        idx = np.array(idx, dtype=np.int64)
        return uj, acc[idx], bm[idx]

    def _tokenvalsz(self, szoveg):
        enc = self.tok.encode(szoveg, add_special_tokens=False)
        ids, offs = enc.ids, enc.offsets
        n = len(ids); T = len(self.tipusok)
        acc = np.zeros((n, T + 1), dtype=np.float32); bm = np.zeros(n, dtype=np.float32); cnt = np.zeros(n)
        lepes = self.ablak - self.atfedes
        s = 0
        while s < n:
            e = min(n, s + self.ablak)
            p = self._futtat(ids[s:e])
            acc[s:e] += p @ self.M; bm[s:e] += p @ self.isb; cnt[s:e] += 1
            if e == n: break
            s += lepes
        cnt[cnt == 0] = 1
        acc /= cnt[:, None]; bm /= cnt
        starts = []
        for (a, b) in offs:
            while a < b - 1 and szoveg[a].isspace(): a += 1
            starts.append(a)
        return starts, acc, bm

    def talalatok(self, szoveg):
        if not szoveg.strip(): return []
        starts, acc, bm = self.tokenvalsz(szoveg)
        T = len(self.tipusok)
        # karakter -> token indexek
        tok_at = defaultdict(list)
        for i, a in enumerate(starts): tok_at[a].append(i)
        spans = []
        for m in re.finditer(r"[^\s,;|\"<>()\[\]{}*^]+", szoveg):
            ws, we = m.start(), m.end()
            while ws < we and szoveg[ws] in "([{<\"'«„": ws += 1
            while we > ws and szoveg[we - 1] in ")]}>\"'».,;:!?": we -= 1
            if we <= ws: continue
            idx = [i for c in range(ws, we) for i in tok_at.get(c, ())]
            if not idx: continue
            v = acc[idx].mean(0); k = int(v.argmax())
            if k == T: continue
            t = self.tipusok[k]; startb = bm[idx[0]]
            if (spans and spans[-1][2] == t and szoveg[spans[-1][1]:ws].strip(" ,-/.()") == ""
                    and "\n\n" not in szoveg[spans[-1][1]:ws] and startb < 0.5):
                spans[-1][1] = we; spans[-1][3] = min(spans[-1][3], float(v[k]))
            else:
                spans.append([ws, we, t, float(v[k])])
        ki = []
        for a, b, t, sc in spans:
            kat = self.cimke_map.get(t)
            if not kat: continue
            v = szoveg[a:b]; dg = sum(c.isdigit() for c in v)
            if t == "PHONE_NUMBER" and dg < 5: continue
            if kat == "AZONOSÍTÓ" and dg < 2 and t != "AUTH_SECRET": continue
            if kat in ("SZEMÉLY", "CÉG") and not any(c.isalpha() for c in v): continue
            ki.append((a, b, kat, sc))
        return ki


# ---------------------------------------------------------------- motor
KOTEG_MIN, KOTEG_SZEGMENS, KOTEG_OSSZ = 40, 300, 1500          # ennél rövidebb szegmensek kötegelve, egy köteg legfeljebb ennyi jel


class Motor:
    def __init__(self, naplo=print):
        naplo("Modellek betöltése…")
        self.eu = Osztalyozo(os.path.join(MODELLEK, "eu-pii"), 510, 128, EU_MAP)
        self.hu = Osztalyozo(os.path.join(MODELLEK, "hubert-ner"), 126, 32, HU_MAP, bert=True)
        self.listak_betolt()
        naplo("Modellek betöltve.")

    def listak_betolt(self):
        def olv(f):
            p = os.path.join(ITT, f)
            if not os.path.exists(p): return []
            return [l.strip() for l in open(p, encoding="utf-8") if l.strip() and not l.startswith("#")]
        self.mindig = []
        for l in olv("mindig_takard.txt"):
            kat, _, kif = l.partition(";") if ";" in l else ("CÉG", "", l)
            kat = kat.strip().upper() if ";" in l else "CÉG"
            self.mindig.append((kif.strip() if ";" in l else l.strip(), kat if kat in KATEGORIAK else "CÉG"))
        self.soha = {alap(l) for l in olv("soha_ne_takard.txt")}
        # Egy futásra szóló kézi kiegészítések (átnézés után az újrafuttatáshoz); a fájlokat nem módosítják
        fel = getattr(self, "felulirasok", None) or {}
        for kif, k in fel.get("mindig", []):
            if kif.strip(): self.mindig.append((kif.strip(), k if k in KATEGORIAK else "CÉG"))
        for kif in fel.get("soha", []):
            if alap(kif).strip(" .,:;"): self.soha.add(alap(kif).strip(" .,:;"))
        self.szigoru = False
        self.ocr_tures = False                       # egybetűs eltérés elfogadása (csak PDF-nél és képnél kapcsoljuk be)

    # -- egy szöveg felismerése
    def _modell_szuro(self, szoveg, a, b, k, f, sc):
        v = szoveg[a:b].strip()
        elotte = szoveg[max(0, a - 40):a].lower()
        jegy = sum(c.isdigit() for c in v)
        if k == "ELÉRHETŐSÉG" and "@" not in v and not v.lower().startswith(("http", "www")):
            # pl. 313 131 838 nem telefonszám – kivéve, ha a modell biztos, és hosszú vagy telefonra utal a környezet
            if not TELEFON_JEL.search(v) and not (sc >= 0.97 and (jegy >= 10 or re.search(
                    r"(tel|hív|hiv|elérhet|elerhet|mobil|phone|fax)", elotte))):
                return False
        if k in ("AZONOSÍTÓ", "ELÉRHETŐSÉG"):
            if re.match(r"\s*(ft|huf|forint|eur|€|,-)", szoveg[b:b + 10].lower()): return False   # pénzösszeg
            if OSSZEG_MINTA.match(v) and not re.search(r"(tel|nüj|nuj|azonos|taj|biztosít)", elotte):
                # ezres tagolású szám = összeg; a 3-3-3 tagolású, nem 000-ra végződő 9 jegy (TAJ alak) kivétel
                if not (sc >= 0.95 and re.fullmatch(r"\d{3} \d{3} \d{3}", v) and not v.endswith("000")):
                    return False
        if k == "AZONOSÍTÓ" and re.fullmatch(
                r"(?i)(L?C\d{2}/\d{2}(?:[-/ ][A-Z0-9/]+)*|B\s?500[A-C]?|S\s?\d{3}(?:[A-Z]{1,2}\d?)?|(?:MSZ|EN|ISO|DIN)\b.*|X[CDFSAM]\d"
                r"|\d{2}-\d{3}-\d{1,3}(?:\.\d{1,3}){0,5}|Ø\s?\d+.*|M\d{1,2}|[A-ZÉ]{1,2}-\d{1,3}|REI?\s?\d+|\d+[.,]?\d*\s?(?:mm|cm|m2|m3|kg|kN|MPa))", v):
            return False                                   # betonminőség, acélminőség, szabvány, tervlapszám, méret
        if k == "SZEMÉLY" and v.islower() and " " not in v: return False        # „zsaluzás” – köznév, nem név
        szavak = [w for w in re.split(r"[\s/:.,()\-]+", v.lower()) if w]
        if szavak and all(w in RAJZPECSET for w in szavak): return False          # rajzpecsét-felirat (CLIENT, TERVEZŐ NEVE)
        if k == "KÜLÖNLEGES" and not re.search(r"[a-záéíóöőúüű]{4,}", v): return False   # pl. „+0,00”, „/ SZINT” egy tervlapon
        if k == "CÉG" and f == "A" and sc < 0.85 and not CEGFORMA.search(v) and not (v.isupper() and len(v) >= 3):
            return False
        return True

    def felismer(self, szoveg, kategoriak):
        """Visszaad: (összevont találatok, nyers modell-találatok)."""
        nyers = []
        for a, b, k, sc in self.eu.talalatok(szoveg): nyers.append((a, b, k, "A", sc))
        for a, b, k, sc in self.hu.talalatok(szoveg): nyers.append((a, b, k, "B", sc))
        nyers = [j for j in nyers if self._modell_szuro(szoveg, *j)]
        jel = list(nyers)
        for k, rx in _SZABALY_RX:
            for m in rx.finditer(szoveg):
                v = m.group(0)
                if re.fullmatch(r"\d{9}|\d{10}", v):
                    kor = szoveg[max(0, m.start() - 60):m.start()]
                    if not _KONTEXTUS_9.search(kor) and not re.search(r"\s{3,}$", kor):
                        continue
                    if _OSSZEG_UTAN.match(szoveg[m.end():m.end() + 10]): continue
                a, b = m.start(), m.end()
                while b > a and szoveg[b - 1].isspace(): b -= 1
                jel.append((a, b, k, "R", 1.0))
        for m in _MEGSZOLITAS.finditer(szoveg):
            w = alap(m.group(1))
            if w not in ALTALANOS_A and w not in self.soha:
                jel.append((m.start(1), m.end(1), "SZEMÉLY", "R", 0.9))
        for m in _MONDATKOZI_NAGY.finditer(szoveg):          # mondat közben nagybetűs, ragozott köznév-vezetéknév
            w = m.group(1); wl = w.lower()                   # (Kisnek, Hajnalnak), család: Lakatoséknál, Vitézék
            if alap(w) in ALTALANOS_A or alap(w) in self.soha: continue
            csalad = re.search(r"ék(?:nak|nek|nál|nél|hoz|hez|tól|től|kal|kel|at|et|ról|ről|ban|ben|é|ig|ért)?$", wl) \
                and len(re.sub(r"ék\w*$", "", wl)) >= 3 and re.sub(r"ék\w*$", "", alap(w)) not in ALTALANOS_A \
                and not wl.endswith(("lék", "dék", "ték", "mék", "ség", "vidék", "környék", "érték", "mérték", "játék"))
            koz = any(eros and alap(to) in KOZSZO_NEV for to, rag, eros in _rag_jeloltek(w))
            if csalad or koz:
                jel.append((m.start(1), m.end(1), "SZEMÉLY", "R", 0.8))
        for m in _CSALAD_ELEJEN.finditer(szoveg):            # mondat vagy cella elején: „Lakatoséknál tároljuk…”
            to = re.sub(r"ék\w*$", "ék", m.group(1).lower())
            if not to.endswith(("lék", "dék", "ték", "mék", "vidék", "környék", "érték", "játék")) and alap(to[:-2]) not in ALTALANOS_A:
                jel.append((m.start(1), m.end(1), "SZEMÉLY", "R", 0.8))
        pos_c = 0
        while True:
            m = CIMKES.search(szoveg, pos_c)
            if not m: break
            pos_c = m.start(2)                              # alapból az érték elejétől keresünk tovább (több címke egy sorban)
            sor_a = szoveg.rfind("\n", 0, m.start()) + 1
            sor_b = szoveg.find("\n", m.start()); sor_b = len(szoveg) if sor_b < 0 else sor_b
            if ";" in szoveg[m.end(1):m.start(2)] and szoveg[sor_a:sor_b].count(";") >= 2:
                continue                                          # pontosvesszővel tagolt táblázatsor, nem címke
            c = alap(m.group(1)).split()[0].rstrip(".")
            k = next((v for kk, v in CIMKE_KAT.items() if c.startswith(alap(kk))), "AZONOSÍTÓ")
            a, ertek = m.start(2), m.group(2)
            if not re.search(r"[:;]", szoveg[m.end(1):m.start(2)]) and (k != "AZONOSÍTÓ" or not re.search(r"\d", ertek[:30])):
                continue                                          # fejlécsor („Név | Cím”), nem címke–érték pár
            # az érték csak a címkéhez illő részig tart (ne vigye el a mondat többi részét)
            if k == "ELÉRHETŐSÉG" and c.startswith(("e-mail", "email")):
                v = re.match(r"\S+", ertek)
            elif k == "ELÉRHETŐSÉG":
                v = re.match(r"[\d+()/\-–. ]*\d[\d()/\-–. ]*\d", ertek)
            elif k == "SZEMÉLY":
                v = re.match(r"[A-ZÁÉÍÓÖŐÚÜŰ][\w\-]+(?:[ \t]+(?:dr\.?|[A-ZÁÉÍÓÖŐÚÜŰ][\w\-]*\.?)){0,3}", ertek)
            elif k == "CÍM":
                v = re.match(r"[^;\n]{2,70}", ertek)
            else:   # azonosító: a számjegyet tartalmazó szavak
                v = re.match(r"(?:[—–\-]\s*)?[\w][\w\-/.]*(?:[ \t]+[\w][\w\-/.]*){0,2}", ertek)
                if v:
                    szavak = list(re.finditer(r"\S+", v.group(0)))
                    while szavak and not any(ch.isdigit() for ch in szavak[-1].group(0)): szavak.pop()
                    v = None if not szavak else re.match(re.escape(v.group(0)[:szavak[-1].end()]), ertek)
            if not v: continue
            b = a + v.end()
            while b > a and szoveg[b - 1] in " \t.,;|!/\\": b -= 1
            if k == "AZONOSÍTÓ" and re.search(r"(sorszám|szám(?:a)?)$", m.group(1).lower()) and not re.search(
                    r"(adó|taj|bank|számla|cégjegyz|nüj|nuj|személyi|szig)", m.group(1).lower()):
                v_ = szoveg[a:b]                          # iratszám-címke: az érték csak iratszám-szerű lehet (nem „Sorszám: 3”)
                if not (len(v_) >= 5 and any(ch.isdigit() for ch in v_) and (any(ch.isalpha() for ch in v_) or "/" in v_ or "-" in v_)):
                    continue
            if b - a >= 2: jel.append((a, b, k, "C", 0.5)); pos_c = max(pos_c, b)
        for m in EMAIL_OCR.finditer(szoveg):
            jel.append((m.start(), m.end(), "ELÉRHETŐSÉG", "R", 1.0))
        for m in TEL_OCR.finditer(szoveg):
            if sum(c.isdigit() for c in m.group(0)) < 6: continue
            jel.append((m.start(), m.end(), "ELÉRHETŐSÉG", "R", 1.0))
            v = m.group(0).rstrip()
            f = TEL_FOLYT.match(szoveg, m.start() + len(v) - 1) if v.endswith("-") else None
            if f: jel.append((f.start(1), f.end(1), "ELÉRHETŐSÉG", "R", 1.0))
        for m in re.finditer(r"(?<![\d\-/])\d{11}(?![\d\-/])", szoveg):   # adószám kötőjelek nélkül
            if adoszam_ervenyes(m.group(0)): jel.append((m.start(), m.end(), "AZONOSÍTÓ", "R", 1.0))
        for m in TAJ_RX.finditer(szoveg):                 # TAJ-szám: 3-3-3 tagolás, ellenőrző számjeggyel
            if taj_ervenyes(m.group(0)): jel.append((m.start(), m.end(), "AZONOSÍTÓ", "R", 1.0))
        nuj_helyek = [m.start() for m in re.finditer(r"(?i)\bN[ÜU]J\b", szoveg)]
        for m in re.finditer(r"(?<![\d\-/])\d{9}(?![\d\-/])", szoveg):       # NÜJ ugyanabban a bekezdésben
            a_ = szoveg.rfind("\n\n", 0, m.start()) + 1; b_ = szoveg.find("\n\n", m.end()); b_ = len(szoveg) if b_ < 0 else b_
            if any(a_ <= h < b_ for h in nuj_helyek) and not _OSSZEG_UTAN.match(szoveg[m.end():m.end() + 10]):
                jel.append((m.start(), m.end(), "AZONOSÍTÓ", "R", 1.0))
        for m in _SZAMU_IRAT.finditer(szoveg):
            if not re.match(r"(?i)(msz|en|iso|din|eurocode|ec)\b", m.group(1)):
                jel.append((m.start(1), m.end(1), "AZONOSÍTÓ", "R", 0.9))
        if "ÖSSZEG" in kategoriak:
            for m in _OSSZEG_RX.finditer(szoveg): jel.append((m.start(), m.end(), "ÖSSZEG", "R", 1.0))
        szn = alap(szoveg)
        for kif, k in self.mindig:
            ka = alap(kif)
            if not ka.strip(): continue
            for m in re.finditer(r"(?<!\w)" + re.escape(ka) + r"\w{0,6}(?!\w)", szn):
                jel.append((m.start(), m.end(), k, "L", 1.0))
        def ok(j):
            v = alap(szoveg[j[0]:j[1]]).strip(" .,:;")
            if j[2] in ("AZONOSÍTÓ", "ELÉRHETŐSÉG") and j[3] != "L" and re.fullmatch(r"[\d\s.,/]+", szoveg[j[0]:j[1]]) \
                    and re.match(r"\s*(ft|huf|forint|eur|€|,-)\b", szoveg[j[1]:j[1] + 12].lower()):
                return False   # pénzösszeg, nem azonosító
            if j[2] in ("SZEMÉLY", "CÉG", "CÍM") and not set(j[3]) & set("RL"):
                eredeti = szoveg[j[0]:j[1]]
                szavak = [w for w in re.findall(r"[^\W\d_]{2,}", v)]
                if szavak and not CEGFORMA.search(eredeti) and (szavak[0] in GYARTOK or any(w in self.soha for w in szavak)) \
                        and not (j[2] == "SZEMÉLY" and "B" in j[3] and len(szavak) > 1) \
                        and not (j[2] == "CÍM" and re.search(r"\b\d{4}\b", eredeti)):
                    return False   # gyártó- vagy terméknév (Ytong Pve 10, Porotherm 30 Klíma)
                if szavak and all(w in ALTALANOS_A for w in szavak): return False     # „Anyag (Ft)”, „Díj”
                if self.szigoru and j[3] == "A":        # táblázatcella: csak az egyik modell találta, környezet nélkül
                    if " " not in eredeti.strip(): return False
                    if j[2] == "SZEMÉLY" and j[4] < 0.85: return False     # bizonytalan, meg nem erősített „név” (terméknév)
                    if j[2] == "CÉG": return False
                    if j[2] == "CÍM" and not (re.search(r"\b\d{4}\b", eredeti) or any(u in v for u in UTCA_SZAVAK)): return False
            return j[2] in kategoriak and v not in self.soha and v not in ALTALANOS_A
        for m in SZUL_DATUM.finditer(szoveg):
            jel.append((m.start(1), m.end(1), "AZONOSÍTÓ", "R", 1.0))
        def nyes(j):                                   # a találat széléről az írásjel le (pl. „Rostásné!”)
            a, b = j[0], j[1]
            while b > a and szoveg[b - 1] in "!?\"”»)": b -= 1
            while a < b and szoveg[a] in "(„\"«": a += 1
            return (a, b) + tuple(j[2:])
        jel = [nyes(j) for j in jel]; nyers = [nyes(j) for j in nyers]
        def koznev(j):                                 # „Nagy örömmel…”, „Fehér színű…” a mondat elején nem név
            a, b = j[0], j[1]
            if j[2] in ("SZEMÉLY", "CÍM", "CÉG") and "L" not in j[3] and alap(szoveg[a:b]).strip() in KOZSZO_NEV \
                    and re.match(r"[\s\-]+(munk|szerkezet|szak|ipari|termék|anyag|tétel|javítás|szerel)", szoveg[b:b + 14].lower()):
                return True                                # „Lakatos munkák”, „Ács szerkezetek” – szakma, nem név
            if j[2] != "SZEMÉLY" or "L" in j[3] or alap(szoveg[a:b]).strip() not in KOZSZO_NEV: return False
            elotte = szoveg[:a].rstrip(" \t")
            if elotte and elotte[-1] not in ".!?:;\n•–-(\"„": return False
            m = re.match(r"\s+(\S+)", szoveg[b:b + 25])
            return bool(m) and (m.group(1)[0].islower() or m.group(1)[0].isdigit()) \
                and not re.match(r"(úr|asszony|kolléga|kollégan[őo]|mester|elvtárs|doktor|bácsi|néni)", m.group(1))
        jel = [j for j in jel if not koznev(j)]; nyers = [j for j in nyers if not koznev(j)]
        b_hely = [(j[0], j[1]) for j in jel if j[3] in ("B", "R", "L")]
        def kepzett_koznev(j):                         # „Zsaluzás”, „Anyaglista”: csak az egyik modell nézte névnek
            v = szoveg[j[0]:j[1]].strip()
            return j[2] == "SZEMÉLY" and j[3] == "A" and " " not in v and "-" not in v \
                and v.lower().endswith(("ás", "és", "lista", "munka", "munkák", "zat", "zet", "ség", "ság")) \
                and not any(a < j[1] and b > j[0] for a, b in b_hely)
        jel = [j for j in jel if not kepzett_koznev(j)]; nyers = [j for j in nyers if not kepzett_koznev(j)]
        jel = self._levag(szoveg, [j for j in jel if ok(j)])
        nyers = self._levag(szoveg, [j for j in nyers if ok(j)])
        return self._osszevon(jel), nyers

    @staticmethod
    def _levag(szoveg, jel):
        """A névtalálatok elejéről/végéről lecsípi az általános szavakat (pl. 'Arany Imre Gépészet')."""
        cegforma = {"zrt", "kft", "bt", "nyrt", "kkt"}
        ki = []
        for a, b, k, f, sc in jel:
            if k in ("SZEMÉLY", "CÉG"):
                szavak = list(re.finditer(r"\S+", szoveg[a:b]))
                while szavak and alap(szavak[-1].group(0)).strip(".,:;") in ALTALANOS_A - cegforma:
                    szavak.pop()
                if not (k == "CÉG" and CEGFORMA.search(szoveg[a:b])):   # cégnévben pl. „Magyar … Kft.” maradjon egyben
                    while szavak and alap(szavak[0].group(0)).strip(".,:;") in ALTALANOS_A:
                        szavak.pop(0)
                if not szavak: continue
                if k == "SZEMÉLY":   # sortörésnél / nagy hézagnál vége a névnek
                    ve = 1
                    while ve < len(szavak) and "\n" not in szoveg[a + szavak[ve - 1].end():a + szavak[ve].start()] \
                            and len(szoveg[a + szavak[ve - 1].end():a + szavak[ve].start()]) < 4:
                        ve += 1
                    szavak = szavak[:ve]
                a, b = a + szavak[0].start(), a + szavak[-1].end()
            ki.append((a, b, k, f, sc))
        return ki

    @staticmethod
    def _nev_kiegeszit(szoveg, tl):
        ki = []
        for i, (a, b, k, f, sc) in enumerate(tl):
            if k == "SZEMÉLY":                                  # „ifj.”, „özv.”, „id.” a név része
                e_ = re.search(r"(?i)(?<!\w)(ifj\.|ifjabb|id\.|idősebb|özv\.|özvegy)\s*$", szoveg[max(0, a - 12):a])
                if e_ and (not ki or ki[-1][1] <= a - len(e_.group(0))): a -= len(e_.group(0))
            if k == "SZEMÉLY" and " " not in szoveg[a:b].strip():
                m = re.match(r" ([A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{2,})(?!\w)(?!\.\w)", szoveg[b:b + 30])
                kov = tl[i + 1][0] if i + 1 < len(tl) else len(szoveg)
                if m and b + m.end() <= kov and alap(m.group(1)) not in ALTALANOS_A \
                        and not any(alap(m.group(1)).startswith(u) for u in UTCA_SZAVAK):
                    b += m.end(); f += "K"
            ki.append((a, b, k, f, sc))
        return ki

    @staticmethod
    def _osszevon(jel):
        """Átfedő találatok összevonása; a kategóriát a szabály/lista, különben a legbiztosabb forrás adja."""
        def erosseg(j): return (1 if j[3] in ("R", "L") else 0, j[4])
        jel = sorted(jel, key=lambda j: (j[0], -j[1]))
        ki = []
        for j in jel:
            if ki and j[0] < ki[-1][0][1]:
                g = ki[-1]; g[0] = (g[0][0], max(g[0][1], j[1])); g[1].append(j)
            else:
                ki.append([(j[0], j[1]), [j]])
        out = []
        for (a, b), tagok in ki:
            leg = max(tagok, key=erosseg)
            forras = "".join(sorted({t[3] for t in tagok}))
            out.append((a, b, leg[2], forras, max(t[4] for t in tagok)))
        return out

    # -- teljes dokumentum: szegmensek listája
    def dokumentum(self, szegmensek, kategoriak, naplo=print):
        """szegmensek: [str]. Visszaad: (talalatok per szegmens, entitás-tábla)."""
        # A rövid szegmenseket (táblázatsor, rövid bekezdés) kötegben, üres sorral elválasztva adjuk a modelleknek:
        # sokkal gyorsabb, mint egyenként. A találatokat utána visszaosztjuk a saját szegmensükre.
        tal, nyersek = [None] * len(szegmensek), [None] * len(szegmensek)
        kotegek, akt, hossz = [], [], 0
        for i, s in enumerate(szegmensek):
            if len(s) > KOTEG_SZEGMENS or len(s) < KOTEG_MIN or "\n\n" in s:   # a nagyon rövid szegmenst (cella, név)
                                                                                   # a szomszédok félrevinnék
                if akt: kotegek.append(akt); akt, hossz = [], 0
                kotegek.append([i]); continue
            if akt and hossz + len(s) > KOTEG_OSSZ: kotegek.append(akt); akt, hossz = [], 0
            akt.append(i); hossz += len(s) + 2
        if akt: kotegek.append(akt)
        kesz = 0
        for kt in kotegek:
            if len(kt) == 1:
                tal[kt[0]], nyersek[kt[0]] = self.felismer(szegmensek[kt[0]], kategoriak)
            else:
                hatar, pos = [], 0
                for i in kt: hatar.append((pos, pos + len(szegmensek[i]), i)); pos += len(szegmensek[i]) + 2
                t, ny = self.felismer("\n\n".join(szegmensek[i] for i in kt), kategoriak)
                for i in kt: tal[i], nyersek[i] = [], []
                for lista, cel in ((t, tal), (ny, nyersek)):
                    for a, b, k, f, sc in lista:
                        for ha, hb, i in hatar:
                            x, y = max(a, ha), min(b, hb)          # szegmenshatáron átnyúló találat: darabolva
                            s_ = szegmensek[i]
                            while x < y and s_[x - ha].isspace(): x += 1
                            while y > x and s_[y - ha - 1].isspace(): y -= 1
                            if y - x >= 2: cel[i].append((x - ha, y - ha, k, f, sc))
            kesz += len(kt)
            if kesz // 100 != (kesz - len(kt)) // 100: naplo(f"  felismerés: {kesz}/{len(szegmensek)}")
        for i in getattr(self, "csak_megerositett", ()) or ():   # külön nézett táblázatcella: csak a megerősített találat
            if i < len(tal):
                tal[i] = [j for j in tal[i] if set(j[3]) & set("BRLC")]
                nyersek[i] = [j for j in nyersek[i] if any(j[0] < t[1] and j[1] > t[0] for t in tal[i])]
        # továbbterjesztés: a modellek által talált nevek/cégnevek minden további előfordulása
        kifek = {}
        for s, ny in zip(szegmensek, nyersek):
            for a, b, k, f, sc in ny:
                if k == "CÍM":   # helynév (település) – csak egyszavas, számjegy nélküli, nagybetűs szavak
                    for w in re.findall(r"[^\s,.;:()\-/]+", s[a:b]):
                        wa = alap(w)
                        if len(w) >= 5 and w[0].isupper() and not any(ch.isdigit() for ch in w) \
                                and wa not in ALTALANOS_A and wa not in self.soha and wa not in UTCA_SZAVAK:
                            kifek.setdefault(wa, "CÍM")
                    continue
                if k not in ("SZEMÉLY", "CÉG"): continue
                v = s[a:b].strip(" .,:;")
                if len(v) >= 3: kifek.setdefault(alap(v), k)
                if k == "CÉG":                        # „Béta Generál Zrt.” → „Béta Generál” is
                    rov = CEGFORMA.sub("", v).strip(" .,:;-")
                    if rov != v and (" " in rov or len(rov) >= 5) and alap(rov) not in ALTALANOS_A and alap(rov) not in GYARTOK:
                        kifek.setdefault(alap(rov), k)
                for w in re.findall(r"[^\s,.;:()\-/]+", v):
                    wa = alap(w)
                    if len(w) >= 3 and w[0].isupper() and wa not in ALTALANOS_A and wa not in self.soha \
                            and wa not in GYARTOK and not CEGFORMA.fullmatch(w):
                        if k == "SZEMÉLY" or w.isupper() or len(w) >= 6:
                            kifek.setdefault(wa, k)
        for kif, k in self.mindig:
            if k in ("SZEMÉLY", "CÉG"): kifek.setdefault(alap(kif), k)
        if kifek:
            minta = sorted(kifek, key=len, reverse=True)
            rx = re.compile(r"(?<!\w)(" + "|".join(re.escape(m) for m in minta) + r")(" + _RAG_MINTA + r")?(?!\w)")
            def terjedhet(s, m):
                nev, rag = m.group(1), m.group(2) or ""
                if not (s[m.start()].isupper() or " " in nev): return False
                if rag and not _rag_illik(nev, rag): return False
                if " " not in nev and nev in KOZSZO_NEV and re.match(
                        r"\s+(munk|szerkezet|szak|ipari|termék|anyag|tétel|javítás|szerel)", s[m.end():m.end() + 14].lower()):
                    return False                                # „Lakatos munkák”, „Ács szerkezetek”
                if " " not in nev and nev in KOZSZO_NEV:        # mondat elején álló köznév-vezetéknév nem terjed
                    elotte = s[:m.start()].rstrip(" \t")
                    if not elotte or elotte[-1] in ".!?:;\n•–-(\"„":
                        return len(rag) >= 3 and rag not in ("ban", "ben", "kent")   # „Kisnek kell…”, de „Nagy gondot…” nem
                return True
            uj = []
            hosszuak = [k for k in kifek if len(k) >= 6 and " " not in k] if self.ocr_tures else []
            for s, tl in zip(szegmensek, tal):
                sa = alap(s)
                add = [(m.start(), m.end(), kifek[m.group(1)], "T", 0.5) for m in rx.finditer(sa)
                       if kifek[m.group(1)] in kategoriak and terjedhet(s, m)]
                # OCR-hibás változatok (1 betű eltérés) a hosszabb szavaknál, pl. Szentendre ~ Szentendrc / Szentendr3
                for m in re.finditer(r"[^\s,.;:()\[\]\-/\"'„”!?]+", sa):
                    w = m.group(0)
                    if len(w) < 6 or w in kifek or not s[m.start()].isupper(): continue
                    for kw in hosszuak:
                        if abs(len(kw) - len(w)) <= 1 and _egy_elteres(w, kw):
                            if kifek[kw] in kategoriak: add.append((m.start(), m.end(), kifek[kw], "T", 0.5))
                            break
                uj.append(self._osszevon(list(tl) + add))
            tal = uj
        # iratszámok, betűt is tartalmazó azonosítók (szerződésszám, ajánlatszám) minden további előfordulása
        azon = set()
        for s, tl in zip(szegmensek, tal):
            for a, b, k, f, sc in tl:
                v = s[a:b].strip(" .,:;")
                if k == "AZONOSÍTÓ" and set(f) & set("CRL") and len(v) >= 6 and any(c.isdigit() for c in v) \
                        and (any(c.isalpha() for c in v) or "/" in v) and " " not in v:
                    azon.add(v)
        if azon and "AZONOSÍTÓ" in kategoriak:
            rxa = re.compile(r"(?<![\w/\-])(?:" + "|".join(re.escape(v) for v in sorted(azon, key=len, reverse=True)) + r")(?![\w/\-])")
            tal = [self._osszevon(list(tl) + [(m.start(), m.end(), "AZONOSÍTÓ", "T", 0.9) for m in rxa.finditer(s)])
                   for s, tl in zip(szegmensek, tal)]
        # egyszavas névtalálat után álló, nagybetűs (ragozott) keresztnév hozzávétele: „Molnár” + „Gábortól”
        tal = [self._nev_kiegeszit(s, tl) for s, tl in zip(szegmensek, tal)]
        # egységes álnevek: a ragozott alakok (Kovács Péternek, Kovácsék) a tő álnevét kapják, a rag megmarad
        ismert = {alap(s[x:y]).strip(" .,:;") for s, tl in zip(szegmensek, tal)
                  for x, y, k, f, sc in tl if k in ("SZEMÉLY", "CÉG")}
        ismert |= {w for i in list(ismert) for w in i.replace("-", " ").split() if len(w) >= 3}
        ismert |= {alap(s[x:y]).strip(" .,:;") for s, tl in zip(szegmensek, tal)
                   for x, y, k, f, sc in tl if k == "CÍM" and " " not in s[x:y].strip()}
        tabla, alnevek = {}, {}
        szaml = defaultdict(int)
        for s, tl in zip(szegmensek, tal):
            for a, b, k, f, sc in tl:
                kulcs = (k, alap(s[a:b]).strip(" .,:;"))
                if kulcs not in tabla:
                    egyszavas_hely = k == "CÍM" and re.fullmatch(r"[A-ZÁÉÍÓÖŐÚÜŰ][\w\-]+", s[a:b].strip())
                    to, rag = nev_bontas(s[a:b].strip(), ismert) if k in ("SZEMÉLY", "CÉG") or egyszavas_hely \
                        else (s[a:b], "")
                    tk = (k, szemely_kulcs(to) if k == "SZEMÉLY" else
                          alap(CEGFORMA.sub("", to) if k == "CÉG" else to).strip(" .,:;-"))
                    if tk not in alnevek:
                        szaml[k] += 1; alnevek[tk] = f"[{k}-{szaml[k]}]"
                    tabla[kulcs] = {"alnev": alnevek[tk], "rag": rag, "to": to, "alap": tk[1], "kategoria": k,
                                    "eredeti": s[a:b], "forras": set(), "db": 0, "min_pont": 1.0}
                e = tabla[kulcs]; e["forras"].update(f); e["db"] += 1; e["min_pont"] = min(e["min_pont"], sc)
        # névrészek az egész név álnevét kapják (pl. "Kovácsék" -> a "Kovács Péter" álneve), ha egyértelmű
        teljes = {}
        for e in tabla.values():
            if e["kategoria"] == "SZEMÉLY" and " " in e["alap"]: teljes.setdefault(e["alap"], e["alnev"])
        for e in tabla.values():
            if e["kategoria"] == "SZEMÉLY" and " " not in e["alap"]:
                def illik(tk):
                    szavak = tk.replace("-", " ").split()
                    if e["alap"] in szavak: return True          # „Tarné” ~ „Tar Benedekné”
                    return e["alap"].endswith("ne") and e["alap"][:-2] in szavak and any(w.endswith("ne") for w in szavak)
                cs = {al for tk, al in teljes.items() if illik(tk)}
                if len(cs) == 1: e["alnev"] = cs.pop()
        # a cég rövid neve („Havasrét”) a teljes név („Havasrét Generál Zrt.”) álnevét kapja, ha egyértelmű
        ceg_teljes = {}
        for e in tabla.values():
            if e["kategoria"] == "CÉG" and " " in e["alap"]:
                ceg_teljes.setdefault(e["alap"], e["alnev"])
        szemely_szavak = {w for tk in teljes for w in tk.replace("-", " ").split()}
        for e in tabla.values():
            if e["kategoria"] in ("CÉG", "SZEMÉLY", "CÍM") and e["alap"] and " " not in e["alap"] and len(e["alap"]) >= 4 \
                    and e["alap"] not in szemely_szavak and e["alap"] not in ceg_teljes:
                cs = {al for tk, al in ceg_teljes.items() if tk.split()[0] == e["alap"]}
                if len(cs) == 1: e["alnev"] = cs.pop()
        szemelyek = {e["alap"]: e["alnev"] for e in tabla.values() if e["kategoria"] == "SZEMÉLY"}
        for e in tabla.values():                                   # cégnek nézett (ragozott) személynév
            if e["kategoria"] == "CÉG" and not CEGFORMA.search(e["eredeti"]):
                al = szemelyek.get(szemely_kulcs(e["alap"]))
                if al: e["alnev"] = al
        return tal, tabla

    @staticmethod
    def tabla_bovit(tabla, k, eredeti, forras="R", sc=1.0):
        """Utólag talált adat (ellenőrzés, Excel-oszlop, fájlnév) felvétele a táblába; ha a tő már szerepel,
        annak álnevét kapja. Visszaadja a bejegyzést."""
        kulcs = (k, alap(eredeti).strip(" .,:;"))
        if kulcs in tabla:
            tabla[kulcs]["forras"].update(forras); tabla[kulcs]["db"] += 1
            return tabla[kulcs]
        ismert = {e["alap"] for e in tabla.values()} | {kk[1] for kk in tabla}
        to, rag = nev_bontas(eredeti.strip(), ismert) if k in ("SZEMÉLY", "CÉG") else (eredeti, "")
        ta = szemely_kulcs(to) if k == "SZEMÉLY" else alap(CEGFORMA.sub("", to) if k == "CÉG" else to).strip(" .,:;-")
        al = next((e["alnev"] for e in tabla.values() if e["kategoria"] == k and e["alap"] == ta), None)
        if al is None:
            szamok = [int(m.group(1)) for e in tabla.values() if e["kategoria"] == k
                      for m in [re.search(r"-(\d+)\]$", e["alnev"])] if m]
            al = f"[{k}-{max(szamok, default=0) + 1}]"
        tabla[kulcs] = {"alnev": al, "rag": rag, "to": to, "alap": ta, "kategoria": k, "eredeti": eredeti,
                        "forras": set(forras), "db": 1, "min_pont": sc}
        return tabla[kulcs]

    @staticmethod
    def csere(szoveg, talalatok, tabla):
        ki, ut = [], 0
        for a, b, k, f, sc in talalatok:
            al = helyettesito(tabla[(k, alap(szoveg[a:b]).strip(" .,:;"))])
            ki += [szoveg[ut:a], al]; ut = b
        return "".join(ki + [szoveg[ut:]])

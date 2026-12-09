"""Kitalált tesztdokumentumok jelölt adatokkal.

Jelölés: [[KATEGÓRIA:entitás-azonosító:szöveg]]. A generáló ebből készíti a tiszta szöveget
és a címkefájlt. Minden név, cég, cím és azonosító kitalált; az esetleges egyezés véletlen.
Az azonosítók formailag helyesek, de nem létező személyekhez vagy cégekhez tartoznak.
"""

# --- 1. Vállalkozási szerződés (Word, táblázattal és fejléccel)
SZERZODES = {
    "nev": "01_szerzodes",
    "tipus": "docx",
    "fejlec": "[[CÉG:C1:Alfa Építő Kft.]] – [[CÍM:A9:Tiszafüred, Kertész köz 4.]] – iktatószám: 2026/118",
    "bekezdesek": [
        "VÁLLALKOZÁSI SZERZŐDÉS",
        "amely létrejött egyrészről a(z) [[CÉG:C1:Alfa Építő Kft.]] (székhely: [[CÍM:A1:4024 Debrecen, Minta utca 12.]], "
        "adószám: [[AZONOSÍTÓ:I1:12345676-2-09]], cégjegyzékszám: [[AZONOSÍTÓ:I2:09-09-123456]], "
        "képviseli: [[SZEMÉLY:P1:Szabó Anna]] ügyvezető) mint Megrendelő,",
        "másrészről a(z) [[CÉG:C2:Béta Generál Zrt.]] (székhely: [[CÍM:A2:1134 Budapest, Próba út 7/B.]], "
        "adószám: [[AZONOSÍTÓ:I3:87654323-2-41]], bankszámlaszám: [[AZONOSÍTÓ:I4:11773016-12345678-00000000]], "
        "képviseli: [[SZEMÉLY:P2:Kovács Péter]] vezérigazgató) mint Vállalkozó között.",
        "1. A szerződés tárgya a [[CÍM:A3:Hajdúnánás, 2215/4 hrsz.]] alatti ingatlanon raktárcsarnok építése.",
        "2. A Vállalkozó részéről a kapcsolattartó [[SZEMÉLY:P2:Kovács Péter]], akit [[SZEMÉLY:P2:Kovács Pétert]] "
        "helyettesítő esetén a műszaki vezető, [[SZEMÉLY:P3:Molnár Gábor]] ([[AZONOSÍTÓ:I13:MV-É 09-12345]]) képvisel.",
        "3. A teljesítésigazolást [[SZEMÉLY:P2:Kovács Péternek]] kell kiállítania, [[SZEMÉLY:P1:Szabó Annával]] egyeztetve.",
        "4. A molnár és a szabó szakma képviselői nem érintettek; a kőműves munkákat alvállalkozó végzi.",
        "5. A felek a vitás kérdéseket elsősorban tárgyalás útján rendezik.",
    ],
    "tablazat": [
        ["Szerep", "Név", "Telefon", "E-mail"],
        ["Megrendelő", "[[SZEMÉLY:P1:Szabó Anna]]", "[[ELÉRHETŐSÉG:E1:+36 30 123 4567]]", "[[ELÉRHETŐSÉG:E2:szabo.anna@alfaepito.hu]]"],
        ["Vállalkozó", "[[SZEMÉLY:P2:Kovács Péter]]", "[[ELÉRHETŐSÉG:E3:06-20-987-6543]]", "[[ELÉRHETŐSÉG:E4:kovacs.p@betagen.hu]]"],
        ["Műszaki ellenőr", "[[SZEMÉLY:P4:dr. Takács Eszter]]", "[[ELÉRHETŐSÉG:E5:+36 70 555 1234]]", "[[ELÉRHETŐSÉG:E6:takacs.eszter@pelda-me.hu]]"],
    ],
}

# --- 2. Kooperációs jegyzőkönyv (szöveges PDF)
JEGYZOKONYV = {
    "nev": "02_jegyzokonyv",
    "tipus": "pdf",
    "bekezdesek": [
        "KOOPERÁCIÓS JEGYZŐKÖNYV – 14. hét",
        "Helyszín: [[CÍM:A3:Hajdúnánás, 2215/4 hrsz.]], felvonulási konténer.",
        "Jelen vannak: [[SZEMÉLY:P2:Kovács Péter]] ([[CÉG:C2:Béta Generál Zrt.]]), [[SZEMÉLY:P3:Molnár Gábor]] műszaki vezető, "
        "[[SZEMÉLY:P4:dr. Takács Eszter]] műszaki ellenőr, [[SZEMÉLY:P5:Horváth-Nagy Réka]] ([[CÉG:C3:Gamma Gépészet Bt.]]).",
        "1. [[SZEMÉLY:P5:Horváth-Nagy Réka]] jelzi, hogy a légtechnikai csatornák szállítása csúszik. "
        "[[SZEMÉLY:P3:Molnár Gáborral]] egyeztetett új időpont: csütörtök.",
        "2. A műszaki ellenőr kéri, hogy [[SZEMÉLY:P2:Kovácsék]] a betonozási naplót péntekig küldjék meg.",
        "3. [[SZEMÉLY:P6:K. P.]] aláírásával a pótmunka-igény befogadva.",
        "4. A következő kooperáció helye a [[CÉG:C1:Alfa Építő Kft.]] irodája.",
        "Jegyzőkönyvet vezette: [[SZEMÉLY:P7:Fekete Lilla]], tel.: [[ELÉRHETŐSÉG:E7:+36 30 444 2211]]",
    ],
}

# --- 3. Ajánlat (szöveges PDF)
AJANLAT = {
    "nev": "03_ajanlat",
    "tipus": "pdf",
    "bekezdesek": [
        "AJÁNLAT – csarnok gépészeti munkái",
        "Ajánlattevő: [[CÉG:C3:Gamma Gépészet Bt.]], [[CÍM:A4:4400 Nyíregyháza, Tavasz utca 3.]]",
        "Adószám: [[AZONOSÍTÓ:I5:23456787-1-15]]; cégjegyzékszám: Cg. [[AZONOSÍTÓ:I6:15-06-987654]]",
        "IBAN: [[AZONOSÍTÓ:I7:HU42 1177 3016 1111 1018 0000 0000]]",
        "Kapcsolattartó: [[SZEMÉLY:P5:Horváth-Nagy Réka]], [[ELÉRHETŐSÉG:E8:reka.hn@gammagepeszet.hu]]",
        "Az ajánlati ár nettó 48 250 000 Ft, a teljesítési határidő 90 nap.",
        "Az ajánlatot [[SZEMÉLY:P5:Horváth-Nagy Rékának]] címzett kérdésekre adott válaszokkal együtt kérjük értékelni.",
    ],
}

# --- 4. Önéletrajz (Word)
ONELETRAJZ = {
    "nev": "04_oneletrajz",
    "tipus": "docx",
    "bekezdesek": [
        "ÖNÉLETRAJZ",
        "Név: [[SZEMÉLY:P8:Varga Bence]]",
        "Lakcím: [[CÍM:A5:4031 Debrecen, Fenyő utca 21. 3/9.]]",
        "Telefon: [[ELÉRHETŐSÉG:E9:06 30 222 3344]]   E-mail: [[ELÉRHETŐSÉG:E10:varga.bence88@pelda.hu]]",
        "Születési idő: [[AZONOSÍTÓ:I8:1988. 04. 12.]]",
        "Adóazonosító jel: [[AZONOSÍTÓ:I9:8412345673]]   TAJ: [[AZONOSÍTÓ:I10:123 456 788]]",
        "2015–2026: építésvezető, [[CÉG:C2:Béta Generál Zrt.]]",
        "2010–2015: műszaki előkészítő, [[CÉG:C4:Delta Tervező Kft.]] ([[CÍM:A6:Szeged]])",
        "Referencia: [[SZEMÉLY:P2:Kovács Péter]] vezérigazgató, [[ELÉRHETŐSÉG:E4:kovacs.p@betagen.hu]]",
    ],
}

# --- 5. E-mail-lánc (szöveg)
EMAIL = {
    "nev": "05_email",
    "tipus": "txt",
    "szoveg": (
        "Feladó: [[SZEMÉLY:P1:Szabó Anna]] <[[ELÉRHETŐSÉG:E2:szabo.anna@alfaepito.hu]]>\n"
        "Címzett: [[SZEMÉLY:P2:Kovács Péter]] <[[ELÉRHETŐSÉG:E4:kovacs.p@betagen.hu]]>\n"
        "Tárgy: pótmunka\n\n"
        "Kedves Péter!\n\n"
        "A tegnapi egyeztetés alapján kérem, [[SZEMÉLY:P3:Molnár Gábortól]] kérjétek be a módosított vasalási tervet. "
        "[[SZEMÉLY:P9:Kovácsné]] jelezte, hogy a számlát a [[AZONOSÍTÓ:I11:1177301612345678]] számlára kéri.\n"
        "A helyszíni bejárás a [[CÍM:A7:Petőfi tér 2.]] szám alatt lesz, a kapukódot telefonon küldöm: [[ELÉRHETŐSÉG:E11:30/123-4567]].\n\n"
        "Üdv,\n[[SZEMÉLY:P1:Szabó]]\n"
        "[[SZEMÉLY:P1:Anna]]\n\n"
        "-----\n"
        "> [[SZEMÉLY:P2:Kovács Péter]] írta: a betonozás csúszik, [[SZEMÉLY:P10:Nagy\nIstván]] beteg.\n"
    ),
}

# --- 6. Költségvetés (Excel)
KOLTSEGVETES = {
    "nev": "06_koltsegvetes",
    "tipus": "xlsx",
    "munkalap": "Béta Generál ajánlat",          # munkalapnévben cégnév – ismert hiányosság
    "munkalap_cimke": ("CÉG", "C2", "Béta Generál"),
    "sorok": [
        ["Tételszám", "Megnevezés", "Mennyiség", "Egység", "Egységár (Ft)", "Megjegyzés"],
        ["1", "Sávalap betonozása C25/30", 48, "m3", 38500, ""],
        ["2", "Zsaluzás", 120, "m2", 6200, "Egyeztetve: [[SZEMÉLY:P3:Molnár Gábor]]"],
        ["3", "Acélszerkezet szerelése", 14.5, "t", 620000, "Alvállalkozó: [[CÉG:C5:Epszilon Acél Kft.]]"],
        ["", "", "", "", "", ""],
        ["Ajánlattevő", "[[CÉG:C2:Béta Generál Zrt.]]", "", "", "", ""],
        ["Adószám", "{{SZÁM:AZONOSÍTÓ:I12:87654323241}}", "", "", "", "számként tárolt azonosító – ismert hiányosság"],
        ["Kapcsolattartó", "[[SZEMÉLY:P2:Kovács Péter]]", "", "", "", "[[ELÉRHETŐSÉG:E3:06-20-987-6543]]"],
    ],
}

# --- 7. Szkennelt levél (képalapú PDF)
SZKENNELT = {
    "nev": "07_szkennelt_level",
    "tipus": "szkennelt",
    "bekezdesek": [
        "[[CÉG:C6:Omega Ingatlan Kft.]]",
        "[[CÍM:A8:4026 Debrecen, Rózsa köz 5.]]",
        "Tárgy: hiánypótlás",
        "Tisztelt [[SZEMÉLY:P11:Lakatos Zoltán]] Úr!",
        "A [[CÍM:A3:Hajdúnánás, 2215/4 hrsz.]] alatti beruházással kapcsolatban kérjük a hiányzó",
        "tervdokumentációt 15 napon belül megküldeni.",
        "Üdvözlettel:",
        "[[SZEMÉLY:P12:Balogh Henrietta]]",
        "ügyvezető, tel.: [[ELÉRHETŐSÉG:E12:+36 52 123 456]]",
    ],
}

MIND = [SZERZODES, JEGYZOKONYV, AJANLAT, ONELETRAJZ, EMAIL, KOLTSEGVETES, SZKENNELT]

"""Fájltípusonkénti kezelés: szöveg kinyerése szegmensekre, majd a kitakarás visszaírása."""
import html, io, os, re, shutil, subprocess, tempfile
from datetime import datetime

from motor import ALTALANOS_A, GYARTOK, KATEGORIAK, alap, helyettesito

TAMOGATOTT = (".pdf", ".docx", ".xlsx", ".xlsm", ".txt", ".md", ".csv", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")


# ---------------------------------------------------------------- Tesseract (szkennelt PDF)
def tesseract_utvonal():
    """Sorrend: TESSERACT környezeti változó, a program mappájában lévő tesseract_utvonal.txt (egy sor),
    a szokásos telepítési hely, végül a PATH."""
    itt = os.path.dirname(os.path.abspath(__file__))
    sajat = ""
    try:
        with open(os.path.join(itt, "tesseract_utvonal.txt"), encoding="utf-8") as f: sajat = f.read().strip().strip('"')
    except OSError:
        pass
    jeloltek = [os.environ.get("TESSERACT", ""), sajat,
                r"C:\Program Files\Tesseract-OCR\tesseract.exe", shutil.which("tesseract") or ""]
    for j in jeloltek:
        if j and os.path.exists(j): return j
    return None


_TESS_OK = {}


def _tess_env(tess):
    env = dict(os.environ)
    td = os.path.join(os.path.dirname(tess), "tessdata")
    if os.path.isdir(td): env["TESSDATA_PREFIX"] = td
    return env


def tesseract_onteszt(tess=None):
    """A Tesseract tényleges kipróbálása (egyszer futásonként): elindul-e, megvan-e a magyar nyelvi adat, és
    olvas-e egy próbaképet. Hiba esetén RuntimeError – a feldolgozás megáll, nem készül kitakaratlan kimenet.
    Visszaad: az útvonal, vagy None, ha nincs Tesseract telepítve."""
    tess = tess or tesseract_utvonal()
    if not tess: return None
    if tess in _TESS_OK:
        if _TESS_OK[tess] is not True: raise RuntimeError(_TESS_OK[tess])
        return tess
    hiba = None
    try:
        kw = dict(capture_output=True, env=_tess_env(tess), timeout=120,
                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        r = subprocess.run([tess, "--list-langs"], **kw)
        nyelvek = (r.stdout + r.stderr).decode("utf-8", "replace").split()
        if r.returncode != 0:
            hiba = "A Tesseract (szövegfelismerő) nem indítható el: " + (r.stderr.decode("utf-8", "replace").strip()[:200] or tess)
        elif "hun" not in nyelvek:
            hiba = ("A Tesseract (szövegfelismerő) telepítve van, de hiányzik a magyar nyelvi adat (hun.traineddata). "
                    "Másold a tessdata mappájába, különben a szkennelt oldalak szövege nem ismerhető fel.")
        else:
            from PIL import Image, ImageDraw
            kep = Image.new("RGB", (900, 160), "white")
            ImageDraw.Draw(kep).text((30, 40), "Ellenorzo proba 48213", fill="black", font=_betu(56))
            with tempfile.TemporaryDirectory(prefix="anonimizalo_") as d:
                pp = os.path.join(d, "p.png"); kep.save(pp)
                r = subprocess.run([tess, pp, "stdout", "-l", "hun", "--psm", "7"], **kw)
            if r.returncode != 0 or "48213" not in re.sub(r"\s", "", r.stdout.decode("utf-8", "replace")):
                hiba = ("A Tesseract (szövegfelismerő) elindul, de a próbaképet nem olvasta el: "
                        + (r.stderr.decode("utf-8", "replace").strip()[:200] or "üres eredmény"))
    except Exception as e:
        hiba = f"A Tesseract (szövegfelismerő) nem futtatható: {e}"
    _TESS_OK[tess] = hiba or True
    if hiba: raise RuntimeError(hiba + " A feldolgozás leállt, kimenet nem készült.")
    return tess


def ocr_szavak(kep, tess, psm=3):
    """Tesseract TSV → [(szó, (x0,y0,x1,y1), blokk, sor)] képpontban. Ha a Tesseract hibával tér vissza,
    RuntimeError (üres eredményt hibának álcázva nem adunk vissza)."""
    with tempfile.TemporaryDirectory(prefix="anonimizalo_") as d:
        p = os.path.join(d, "o.png"); kep.save(p)
        r = subprocess.run([tess, p, "stdout", "-l", "hun", "--psm", str(psm), "-c", "tessedit_create_tsv=1"],
                           capture_output=True, env=_tess_env(tess),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ki_szoveg = r.stdout.decode("utf-8", "replace")
        if r.returncode != 0 or not ki_szoveg.startswith("level"):
            raise RuntimeError("A szövegfelismerés (Tesseract) hibával állt le: "
                               + (r.stderr.decode("utf-8", "replace").strip()[:200] or f"visszatérési kód {r.returncode}")
                               + " A feldolgozás leállt, kimenet nem készült.")
        sorok = ki_szoveg.splitlines()[1:]
    ki = []; pont = allo = 0
    for l in sorok:
        c = l.split("\t")
        if len(c) < 12 or not c[11].strip(): continue
        x, y, w, h = map(int, c[6:10])
        fekvo = len(c[11]) < 4 or w >= h                 # vízszintesen futó szó (a 4+ betűs szó szélesebb, mint magas)
        if not fekvo and h > 1.5 * w: allo += 1
        try:
            if fekvo and float(c[10]) >= 60 and sum(ch.isalpha() for ch in c[11]) >= 3: pont += len(c[11])
        except ValueError: pass
        ki.append((c[11], (x, y, x + w, y + h), (int(c[1]), int(c[2]), int(c[3])), int(c[4])))
    OCR_ALLAPOT["pont"] = pont                        # a biztosan olvasott, vízszintesen futó betűk száma
    OCR_ALLAPOT["allo"] = allo                        # függőlegesen futó (elforgatott) szavak száma
    return ki


OCR_ALLAPOT = {"pont": 0, "allo": 0}


def _ferdeseg(kep):
    """A szkennelt oldal dőlése fokban (−8…+8): az a szög, amellyel elforgatva a sorok a legélesebben válnak el."""
    try:
        import cv2, numpy as np
    except ImportError:
        return 0.0
    g = cv2.cvtColor(np.array(kep), cv2.COLOR_RGB2GRAY)
    m = 1000 / max(g.shape)
    if m < 1: g = cv2.resize(g, None, fx=m, fy=m, interpolation=cv2.INTER_AREA)
    bw = (g < 150).astype(np.float32)
    if bw.mean() < 0.002: return 0.0
    h, w = bw.shape
    def el(a):
        r = cv2.warpAffine(bw, cv2.getRotationMatrix2D((w / 2, h / 2), float(a), 1), (w, h)) if a else bw
        p = r.sum(axis=1); return float(((p[1:] - p[:-1]) ** 2).sum())
    alap0 = el(0)
    legjobb = max(np.arange(-8, 8.01, 0.5), key=el)
    legjobb = max(np.arange(legjobb - 0.4, legjobb + 0.41, 0.1), key=el)
    return float(legjobb) if abs(legjobb) >= 0.3 and el(legjobb) > alap0 * 1.15 else 0.0


def _elforgat(kep, negyed, ferde):
    """negyed: 0/90/180/270 fok (az óramutatóval ellentétesen), utána a finom kiegyenesítés."""
    from PIL import Image
    if negyed: kep = kep.rotate(negyed, expand=True)
    if ferde: kep = kep.rotate(ferde, resample=Image.BICUBIC, fillcolor="white")
    return kep


def tajolas(kep, tess):
    """Szkennelt oldal tájolása: (negyedfordulat, dőlés, figyelmeztetés). Ha az oldalon van tinta, de alig olvasható
    szöveg, mind a négy irányt kipróbálja, és azt választja, amelyikben a legtöbb a biztosan olvasott betű."""
    import numpy as np
    kicsi = kep.copy(); kicsi.thumbnail((1700, 1700))
    tinta = float((np.array(kicsi.convert("L")) < 150).mean())
    # Sűrű, apró betűs táblázatnál (pl. elforgatott ajánlatértékelő) a kicsinyített képen a táblázatvonalak elnyomják
    # a betűket: a próbafelismerés ilyenkor vonalak nélkül, nagyobb képen fut.
    nagy = tablavonal_torles(kep.copy()); nagy.thumbnail((2600, 2600))
    def pont(negyed):
        k = kicsi.rotate(negyed, expand=True) if negyed else kicsi
        f = _ferdeseg(k)
        if f: k = _elforgat(k, 0, f)
        ocr_szavak(k, tess, 3)
        return OCR_ALLAPOT["pont"], f, OCR_ALLAPOT["allo"]
    jelolt = {0: pont(0)}
    if tinta < 0.0003: return 0, 0.0, None                 # üres lap
    if jelolt[0][0] < 150 or jelolt[0][2] >= 8:            # kevés a vízszintes szöveg, vagy sok a függőleges: mind a négy irány
        kicsi = nagy
        jelolt = {n: pont(n) for n in (0, 180, 90, 270)}
    n = max(jelolt, key=lambda x: jelolt[x][0])
    if n and jelolt[n][0] < max(1.5 * jelolt[0][0], 25): n = 0
    figy = None
    if jelolt[n][0] < 40 and tinta >= 0.002:
        figy = ("FIGYELEM – ezen a szkennelt oldalon van tartalom, de alig sikerült szöveget felismerni (ferde, elforgatott, "
                "halvány vagy kézírásos lap, esetleg rajz). A kitakarás itt hiányos lehet – ezt az oldalt nézd át!")
    elif jelolt[n][2] >= 8:
        figy = ("FIGYELEM – ezen az oldalon elforgatott szövegrész is van (pl. fektetett táblázat álló lapon). "
                "Az elforgatott rész kitakarása hiányos lehet – ezt az oldalt nézd át!")
    return n, jelolt[n][1], figy


def ocr_szegmensek(ocr_kep, tess, nagyitas):
    """Egy oldalkép szövege két menetben (normál elrendezés + szórt szöveg): (szövegek, karakterdobozok)."""
    ocr_kep = tablavonal_torles(ocr_kep)
    szk, dbk = [], []
    for psm in (3, 11):
        szavak = [(w, tuple(v / nagyitas for v in bb), bl, so) for w, bb, bl, so in ocr_szavak(ocr_kep, tess, psm)]
        s2, d2 = szavakbol_szoveg(szavak)
        szk.append(s2); dbk.append(d2)
    return szk, dbk


def tablavonal_torles(kep):
    """Táblázatvonalak eltávolítása OCR előtt (a vonalak között a Tesseract sok cellát kihagy)."""
    try:
        import cv2, numpy as np
        from PIL import Image
    except ImportError:
        return kep
    g = cv2.cvtColor(np.array(kep), cv2.COLOR_RGB2GRAY)
    bw = cv2.adaptiveThreshold(~g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -2)
    h = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(60, g.shape[1] // 30), 1)))
    v = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(60, g.shape[0] // 40))))
    g[cv2.dilate(h | v, np.ones((3, 3), np.uint8)) > 0] = 255
    return Image.fromarray(g).convert("RGB")


def kek_tinta(kep):
    """Kék tollal írt aláírás / kék bélyegző területei (színes szkennelésnél): [(x0,y0,x1,y1)]."""
    try:
        import cv2, numpy as np
    except ImportError:
        return []
    hsv = cv2.cvtColor(np.array(kep), cv2.COLOR_RGB2HSV)
    nyers = cv2.inRange(hsv, (95, 60, 40), (135, 255, 235))
    maszk = cv2.morphologyEx(nyers, cv2.MORPH_CLOSE, np.ones((35, 35), np.uint8))
    n, _, stat, _ = cv2.connectedComponentsWithStats(maszk)
    W, H = kep.size; ki = []
    for i in range(1, n):
        x, y, w, h, terulet = stat[i]
        kitoltes = (nyers[y:y + h, x:x + w] > 0).mean()   # tollvonás ritka, kitöltött diagramsáv tömör
        if terulet > W * H * 0.0008 and w < W * 0.6 and h < H * 0.4 and kitoltes < 0.4:
            ki.append((x - 14, y - 14, x + w + 14, y + h + 14))
    return ki


def szavakbol_szoveg(szavak):
    """Szavakból szöveg + karakterenkénti doboz-index (None = szóköz/sortörés)."""
    szoveg, dobozok, elozo = [], [], None
    for i, (w, bb, blokk, sor) in enumerate(szavak):
        if elozo is not None:
            sep = " " if (blokk, sor) == elozo else ("\n" if blokk == szavak[i - 1][2] else "\n\n")
            szoveg.append(sep); dobozok += [None] * len(sep)
        szoveg.append(w); dobozok += [bb] * len(w)
        elozo = (blokk, sor)
    return "".join(szoveg), dobozok


# ---------------------------------------------------------------- PDF
def oldal_kep(lap, k, max_px=6_000_000):
    """PDF-oldal képpé alakítása. Nagy, sok rajzelemet tartalmazó oldalt (tervlap) csempénként rajzolunk: a PDFium
    egyben rajzolva nagy felbontáson nagyon lassú (egy A0-nál nagyobb alaprajz több perc), csempénként ugyanaz a kép
    töredék idő alatt készül el. A kép mérete és tartalma megegyezik az egyben rajzolt képével."""
    import math
    from PIL import Image
    W, H = lap.get_width(), lap.get_height()
    Wp, Hp = math.ceil(W * k), math.ceil(H * k)
    if Wp * Hp <= max_px:
        return lap.render(scale=k).to_pil().convert("RGB")
    n = math.ceil(Wp * Hp / max_px)
    nx = max(1, round(math.sqrt(n * Wp / Hp))); ny = max(1, math.ceil(n / nx))
    ki = Image.new("RGB", (Wp, Hp), "white")
    at = 2.0                                                   # pontnyi átfedés, hogy a kerekítés ne hagyjon rést
    for iy in range(ny):
        for ix in range(nx):
            l = max(0.0, W * ix / nx - at); r = min(W, W * (ix + 1) / nx + at)
            t = max(0.0, H * iy / ny - at); b = min(H, H * (iy + 1) / ny + at)
            ki.paste(lap.render(scale=k, crop=(l, H - b, W - r, t)).to_pil().convert("RGB"), (math.ceil(l * k), math.ceil(t * k)))
    return ki


MAX_KEPPONT = 40_000_000
RAJZLAP_TERULET = 1_300_000         # pt²; az A3 kb. 1 000 000 pt² – ennél jóval nagyobb szöveges oldal tervlap          # egy oldal legfeljebb ekkora képként (óriási lapméret elleni védelem)


def _eszkoz_doboz(lap, raw, W, H, l, b, r, t):
    """PDF-oldalkoordinátából képpont-doboz. A PDFium számol, így az oldal elforgatását (/Rotate)
    és az eltolt lapméretet (MediaBox/CropBox) is figyelembe veszi."""
    import ctypes
    xs, ys = [], []
    for px, py in ((l, b), (l, t), (r, b), (r, t)):
        x, y = ctypes.c_int(), ctypes.c_int()
        raw.FPDF_PageToDevice(lap.raw, 0, 0, W, H, 0, px, py, ctypes.byref(x), ctypes.byref(y))
        xs.append(x.value); ys.append(y.value)
    return (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


def pdf_oldalak(ut, naplo, dpi=200, jelentes=None):
    """Oldalanként egy szótár: szövegek (szk), karakterdobozok képpontban (dbk), oldalkép (kep() – igény
    szerint rajzolja, nem tartja a memóriában), szkennelt?, védendő területek (QR-kód, arc),
    és a szövegréteg dobozai (az utólagos ellenőrzéshez).
    Ha az oldal nagy részét kép fedi, a szövegrétegben nem bízunk meg: teljes szövegfelismerés is fut
    (szkennelt, „kereshető” PDF hibás szövegréteggel)."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from kepvedelem import vedendo_teruletek
    jelentes = jelentes if jelentes is not None else []
    doc = pdfium.PdfDocument(ut)
    tess = tesseract_onteszt()
    ki = []
    for i in range(len(doc)):
        lap = doc[i]
        wp, hp = lap.get_width(), lap.get_height()
        k = dpi / 72
        if wp * hp * k * k > MAX_KEPPONT: k = (MAX_KEPPONT / (wp * hp)) ** 0.5
        def rajzol(i=i, k=k):
            return oldal_kep(doc[i], k)
        kep = rajzol(); W, H = kep.size
        tp = lap.get_textpage()
        n = tp.count_chars()
        sz = tp.get_text_range() if n else ""
        vedett, jel = vedendo_teruletek(kep, arc=False)            # QR-kód az egész oldalon
        kepfedes, kepdobozok = 0.0, []
        try:
            for obj in lap.get_objects(filter=(raw.FPDF_PAGEOBJ_IMAGE,), max_depth=3):
                l, b, r, t = obj.get_bounds() if hasattr(obj, "get_bounds") else obj.get_pos()
                kepfedes += abs((r - l) * (t - b)) / max(1.0, wp * hp)
                kepdobozok.append(_eszkoz_doboz(lap, raw, W, H, l, b, r, t))
        except Exception:
            pass
        szk, dbk, szovegdobozok = [], [], []
        van_szoveg = len(sz.strip()) >= 30
        if van_szoveg:
            dobozok = []
            for ci in range(n):
                ch = sz[ci] if ci < len(sz) else " "
                if ch.isspace(): dobozok.append(None); continue
                l, b, r, t = tp.get_charbox(ci)
                dobozok.append(_eszkoz_doboz(lap, raw, W, H, l, b, r, t))
            sz = sz[:len(dobozok)]
            szk.append(sz); dbk.append(dobozok); szovegdobozok = [d for d in dobozok if d]
        szkennelt = not van_szoveg or kepfedes >= 0.5
        if szkennelt:
            if not tess:
                if not van_szoveg:
                    raise RuntimeError("Szkennelt PDF-hez Tesseract kell: telepítsd, vagy add meg az útvonalát a TESSERACT környezeti változóban.")
                jelentes.append(f"{i + 1}. oldal: FIGYELEM – az oldalt nagyrészt kép fedi, de Tesseract nélkül a képen lévő "
                                "szöveg nem vizsgálható. Csak a szövegréteg alapján készült a kitakarás – nézd át!")
            else:
                naplo(f"  {i + 1}. oldal: szkennelt vagy képalapú, szövegfelismerés…")
                if van_szoveg:
                    jelentes.append(f"{i + 1}. oldal: képalapú oldal szövegréteggel – a szövegréteg mellett a képet is felismertettük")
                ocr_kep = oldal_kep(lap, k * 1.5)
                if True:                                 # képalapú oldal: tájolás és dőlés helyreállítása
                    negyed, ferde, figy = tajolas(kep, tess)
                    if van_szoveg and not negyed: ferde = 0.0   # ép tájolású kereshető szkennelés: a szövegréteg dobozai érvényesek
                    if van_szoveg and negyed:            # elforgatott lap szövegrétege használhatatlan: eldobjuk
                        szk, dbk, szovegdobozok, van_szoveg = [], [], [], False
                        jelentes.append(f"{i + 1}. oldal: az elforgatott szkennelt lap szövegrétegét figyelmen kívül hagytuk, "
                                        "csak a szövegfelismerés alapján dolgoztunk")
                    if negyed or ferde:
                        def rajzol(i=i, k=k, negyed=negyed, ferde=ferde):
                            return _elforgat(oldal_kep(doc[i], k), negyed, ferde)
                        kep = rajzol(); W, H = kep.size
                        ocr_kep = _elforgat(ocr_kep, negyed, ferde)
                        vedett, jel = vedendo_teruletek(kep, arc=False)
                        jelentes.append(f"{i + 1}. oldal: a szkennelt lap " + ("el volt forgatva" if negyed else "ferde volt")
                                        + " – kiegyenesítve dolgoztuk fel, a kimenetben is egyenesen áll")
                    if figy: jelentes.append(f"{i + 1}. oldal: {figy}")
                s_, d_ = ocr_szegmensek(ocr_kep, tess, 1.5)
                szk += s_; dbk += d_
                v, j = vedendo_teruletek(kep, arc=True)
                vedett += [x for x in v if x[4] == "[ARC]"]; jel += [x for x in j if x.startswith("Arc")]
        else:
            for kd in kepdobozok:                                    # beágyazott képeken arc
                v, j = vedendo_teruletek(kep, arc=True, terulet=kd)
                vedett += [x for x in v if x[4] == "[ARC]"]; jel += [x for x in j if x.startswith("Arc")]
        # tervlap (A3-nál jóval nagyobb, szövegréteggel): nem irat, hanem rajz – a visszaolvasás másképp kezeli
        rajzlap = not szkennelt and wp * hp > RAJZLAP_TERULET
        ki.append({"szk": szk, "dbk": dbk, "kep": rajzol, "szkennelt": szkennelt, "vedett": vedett, "rajzlap": rajzlap, "dpi": round(k * 72, 3),
                   "szovegdobozok": szovegdobozok, "meret": (W, H),
                   "kepdobozok": [] if szkennelt else kepdobozok})
        del kep
        jelentes += [f"{i + 1}. oldal: {x}" for x in jel]
    return ki


_BETUK = {}


def _betu(meret):
    from PIL import ImageFont
    meret = max(6, int(meret))
    if meret not in _BETUK:
        for b in ("arial.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            try: _BETUK[meret] = ImageFont.truetype(b, meret); break
            except Exception: pass
        else:
            _BETUK[meret] = ImageFont.load_default()
    return _BETUK[meret]


def _felirat(d, x0, y0, x1, y1, szoveg):
    """Fehér felirat a fekete dobozba: a doboz magasságához igazított betűvel, csak ha belefér."""
    f = _betu(min(28, (y1 - y0) * 0.75))
    try: sz = f.getlength(szoveg)
    except Exception: sz = len(szoveg) * 8
    if sz <= (x1 - x0) - 2 and (y1 - y0) >= 9:
        d.text((x0 + 1, y0), szoveg, fill="white", font=f)


def pdf_ment(kepfajlok, cel, dpi=200):
    """Az oldalképekből (fájlok) képalapú PDF, semleges metaadattal. Oldalanként fűzi hozzá, így egyszerre
    csak egy oldalkép van a memóriában. dpi lehet oldalankénti lista is: a nagy, csökkentett felbontással rajzolt
    oldal (tervlap) így az eredeti méretében kerül a kimenetbe."""
    from PIL import Image
    ures = dict(title="Anonimizált dokumentum", author="", subject="", keywords="", creator="", producer="")
    for i, p in enumerate(kepfajlok):
        d = dpi[i] if isinstance(dpi, (list, tuple)) else dpi
        with Image.open(p) as k:
            if i == 0: k.save(cel, "PDF", resolution=d, **ures)
            else: k.save(cel, "PDF", resolution=d, append=True)


def pdf_rejtett(ut, jelentes):
    """A bemeneti PDF rejtett elemeinek jelzése (a képalapú kimenetből ezek mind kimaradnak)."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    d = pdfium.PdfDocument(ut); volt = []
    meta = [k for k, v in d.get_metadata_dict().items() if v and k not in ("CreationDate", "ModDate")]
    if meta: volt.append("metaadat (" + ", ".join(meta) + ")")
    try:
        n = raw.FPDFDoc_GetAttachmentCount(d.raw)
        if n: volt.append(f"csatolt fájl ({n})")
    except Exception: pass
    annot = 0
    for lap in d:
        try: annot += raw.FPDFPage_GetAnnotCount(lap.raw)
        except Exception: pass
    if annot: volt.append(f"megjegyzés/űrlapmező/hivatkozás ({annot})")
    try:
        if raw.FPDF_GetSignatureCount(d.raw): volt.append("digitális aláírás")
    except Exception: pass
    d.close()
    if volt: jelentes.append("Kimaradt a képalapú kimenetből: " + ", ".join(volt))


def _sor_dobozok(dobozok, a, b):
    """Egy találat karakterdobozaiból soronként egy téglalap."""
    sorok = []
    for ci in range(a, min(b, len(dobozok))):
        bb = dobozok[ci]
        if bb is None: continue
        if sorok and abs(sorok[-1][1] - bb[1]) < (bb[3] - bb[1]) * 0.6 and bb[0] >= sorok[-1][0] - 2:
            s = sorok[-1]; sorok[-1] = [min(s[0], bb[0]), min(s[1], bb[1]), max(s[2], bb[2]), max(s[3], bb[3])]
        else:
            sorok.append(list(bb))
    return sorok


def oldalak_kitakar(oldalak, talalatok, tabla, kek=True):
    """Generátor: oldalanként (oldal, kitakart kép, a kitakart téglalapok). Egyszerre egy kép van a memóriában."""
    from PIL import ImageDraw
    ti = 0
    for o in oldalak:
        kep = o["kep"]() if callable(o["kep"]) else o["kep"].copy()
        d = ImageDraw.Draw(kep); takart = []
        for x0, y0, x1, y1, felirat in o["vedett"]:                  # QR-kód, arc
            d.rectangle([x0, y0, x1, y1], fill="black"); takart.append((x0, y0, x1, y1))
            _felirat(d, x0, y0, x1, y1, felirat)
        for sz, dobozok in zip(o["szk"], o["dbk"]):
            for a, b, k, f, sc in talalatok[ti]:
                al = helyettesito(tabla[(k, alap(sz[a:b]).strip(" .,:;"))])
                for x0, y0, x1, y1 in _sor_dobozok(dobozok, a, b):
                    p = 2
                    d.rectangle([x0 - p, y0 - p, x1 + p, y1 + p], fill="black")
                    takart.append((x0 - p, y0 - p, x1 + p, y1 + p))
                    _felirat(d, x0 - p, y0 - p, x1 + p, y1 + p, al)
            ti += 1
        if kek:
            for x0, y0, x1, y1 in kek_tinta(kep):
                d.rectangle([x0, y0, x1, y1], fill="black"); takart.append((x0, y0, x1, y1))
                _felirat(d, x0, y0, x1, y1, "[ALÁÍRÁS/BÉLYEGZŐ]")
        yield o, kep, takart


def kep_ocr(kep, nagyitas=1.5):
    """Egy (kitakart) oldalkép visszaolvasása: (szöveg, karakterdobozok) vagy None, ha nincs Tesseract."""
    tess = tesseract_onteszt()
    if not tess: return None
    nagy = kep.resize((int(kep.width * nagyitas), int(kep.height * nagyitas))) if nagyitas != 1 else kep
    szavak = [(w, tuple(v / nagyitas for v in bb), bl, so) for w, bb, bl, so in ocr_csempekben(nagy, tess, 11)]
    return szavakbol_szoveg(szavak)


def ocr_csempekben(kep, tess, psm=11, max_px=12_000_000, csempe=3000, atfedes=160):
    """Szövegfelismerés nagy képen (tervlap): átfedő csempékre bontva, párhuzamosan. Egy csempe szava akkor kerül be,
    ha a közepe a csempe saját (átfedés nélküli) részére esik, így egy szó sem kerül be kétszer és egy sem marad ki."""
    if kep.width * kep.height <= max_px:
        return ocr_szavak(kep, tess, psm)
    from concurrent.futures import ThreadPoolExecutor
    W, H = kep.size
    xs = list(range(0, W, csempe)); ys = list(range(0, H, csempe))
    feladat = []
    for iy, y0 in enumerate(ys):
        for ix, x0 in enumerate(xs):
            mag = (x0, y0, min(W, x0 + csempe), min(H, y0 + csempe))
            kiv = (max(0, x0 - atfedes), max(0, y0 - atfedes), min(W, mag[2] + atfedes), min(H, mag[3] + atfedes))
            feladat.append((len(feladat), mag, kiv))
    def egy(f):
        n, mag, kiv = f
        darab = kep.crop(kiv)
        if darab.convert("L").getextrema()[0] > 200: return n, [], 0        # üres (fehér) csempe
        ki = []
        for w, (x0, y0, x1, y1), bl, so in ocr_szavak(darab, tess, psm):
            x0 += kiv[0]; x1 += kiv[0]; y0 += kiv[1]; y1 += kiv[1]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if mag[0] <= cx < mag[2] and mag[1] <= cy < mag[3]:
                ki.append((w, (x0, y0, x1, y1), (n,) + tuple(bl), so))
        return n, ki, OCR_ALLAPOT["pont"]
    with ThreadPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2)))) as ex:
        eredm = sorted(ex.map(egy, feladat))
    OCR_ALLAPOT["pont"] = sum(p for _, _, p in eredm)
    return [w for _, ki, _ in eredm for w in ki]


# ---------------------------------------------------------------- kép
KEPEK = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp")


def kep_oldalak(ut, naplo, jelentes=None):
    """Képfájl egy szkennelt oldalként, a pdf_oldalak szerkezetében."""
    from PIL import Image, ImageOps
    im = Image.open(ut)
    if getattr(im, "n_frames", 1) > 1:
        raise RuntimeError("Többoldalas vagy animált kép (pl. többlapos TIFF): mentsd el PDF-ként vagy laponként külön képként, "
                           "mert csak az első lap kerülne feldolgozásra.")
    if im.width * im.height > 4 * MAX_KEPPONT:
        raise RuntimeError("A kép túl nagy a feldolgozáshoz.")
    kep = ImageOps.exif_transpose(im).convert("RGB")
    tess = tesseract_onteszt()
    if not tess:
        raise RuntimeError("Képfájlhoz Tesseract kell: telepítsd, vagy add meg az útvonalát a TESSERACT környezeti változóban.")
    naplo("Szövegfelismerés a képen…")
    nagyitas = max(1.0, 2400 / max(kep.size))         # kis képeken nagyítva pontosabb az OCR
    ocr_kep = kep.resize((int(kep.width * nagyitas), int(kep.height * nagyitas))) if nagyitas > 1 else kep
    negyed, ferde, figy = tajolas(kep, tess)
    if negyed or ferde:
        kep = _elforgat(kep, negyed, ferde)
        ocr_kep = kep.resize((int(kep.width * nagyitas), int(kep.height * nagyitas))) if nagyitas > 1 else kep
        if jelentes is not None: jelentes.append("A kép " + ("el volt forgatva" if negyed else "ferde volt") + " – kiegyenesítve dolgoztuk fel")
    if figy and jelentes is not None: jelentes.append(figy)
    szk, dbk = [], []
    for psm in (3, 11):
        szavak = [(w, tuple(v / nagyitas for v in bb), bl, so) for w, bb, bl, so in ocr_szavak(ocr_kep, tess, psm)]
        sz, dobozok = szavakbol_szoveg(szavak)
        szk.append(sz); dbk.append(dobozok)
    from kepvedelem import vedendo_teruletek
    vedett, jel = vedendo_teruletek(kep, arc=True)
    if jelentes is not None: jelentes += jel
    return [{"szk": szk, "dbk": dbk, "kep": kep, "szkennelt": True, "vedett": vedett, "szovegdobozok": [],
             "meret": kep.size}]


def kep_ment(kep, cel):
    """A kitakart kép mentése ugyanabban a formátumban, metaadat nélkül."""
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".tif": "TIFF", ".tiff": "TIFF", ".bmp": "BMP",
           ".webp": "WEBP"}[os.path.splitext(cel)[1].lower()]
    kep.save(cel, fmt, **({"quality": 95} if fmt in ("JPEG", "WEBP") else {}))


# ---------------------------------------------------------------- DOCX
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx_gyokerek(doc):
    """A szöveget hordozó XML-gyökerek: törzs, élőfejek, élőlábak, lábjegyzetek, végjegyzetek."""
    from docx.oxml import parse_xml
    gyokerek = [doc.element.body]
    doc._anon_reszek = []
    latott = set()
    for part in doc.part.package.iter_parts():
        nev = str(part.partname)
        if re.fullmatch(r"/word/(header\d*|footer\d*|footnotes|endnotes)\.xml", nev) and nev not in latott:
            latott.add(nev)
            el = getattr(part, "_element", None)
            if el is None:
                el = parse_xml(part.blob); doc._anon_reszek.append((part, el))
            gyokerek.append(el)
    return gyokerek


def _bekezdes_darabok(p):
    """Egy bekezdés szövegdarabjai: [(w:t elem vagy None, szöveg)]. Minden w:t beletartozik, amelynek ez a
    legközelebbi bekezdése – a tartalomvezérlőben (w:sdt), mezőben (w:fldSimple), hivatkozásban és
    smartTag-ben lévő is. A tabulátor és a sortörés szóközként szerepel (None elemmel)."""
    P, T = f"{{{_W}}}p", f"{{{_W}}}t"
    TORES = {f"{{{_W}}}tab", f"{{{_W}}}br", f"{{{_W}}}cr"}
    ki = []
    def bejar(el):
        for gy in el:
            if gy.tag == P: continue                       # beágyazott bekezdés (szövegdoboz) külön szegmens
            if gy.tag == T: ki.append((gy, gy.text or ""))
            elif gy.tag in TORES: ki.append((None, " "))
            else: bejar(gy)
    bejar(p)
    return ki


def docx_szegmensek(ut):
    import docx
    doc = docx.Document(ut)
    P = f"{{{_W}}}p"
    bek, szeg = [], []
    for gy in _docx_gyokerek(doc):
        for p in gy.iter(P):
            darabok = _bekezdes_darabok(p)
            szoveg = "".join(d[1] for d in darabok)
            if szoveg.strip():
                bek.append(darabok); szeg.append(szoveg)
    return doc, bek, szeg


def docx_kitakar(doc, bek, talalatok, tabla, cel):
    """A csere a w:t elemek szövegén történik; a futamok más tartalma (kép, lábjegyzet-hivatkozás, mező) érintetlen."""
    from lxml import etree
    XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
    for darabok, tl in zip(bek, talalatok):
        if not tl: continue
        szoveg = "".join(d[1] for d in darabok)
        uj = [list(d[1]) for d in darabok]
        hely = [(di, ci) for di, d in enumerate(darabok) for ci in range(len(d[1]))]
        for a, b, k, f, sc in sorted(tl, reverse=True):
            al = helyettesito(tabla[(k, alap(szoveg[a:b]).strip(" .,:;"))])
            for pi in range(a, b):
                di, ci = hely[pi]
                if darabok[di][0] is not None: uj[di][ci] = ""
            for pi in range(a, b):                          # az álnév az első valódi szövegelembe kerül
                di, ci = hely[pi]
                if darabok[di][0] is not None: uj[di][ci] = al; break
        for (el, regi), u in zip(darabok, uj):
            if el is not None and "".join(u) != regi:
                el.text = "".join(u); el.set(XML_SPACE, "preserve")
    for part, el in getattr(doc, "_anon_reszek", []):        # lábjegyzet/végjegyzet/élőfej visszaírása
        part._blob = etree.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)
    cp = doc.core_properties
    for attr in ("author", "last_modified_by", "comments", "title", "subject", "keywords", "category"):
        try: setattr(cp, attr, "")
        except Exception: pass
    doc.save(cel)


# ---------------------------------------------------------------- XLSX
# Oszlopfejlécek, amelyek alatt minden cella személyes adat (ékezet nélküli, kisbetűs alakra illesztve)
_FEJLEC = [
    ("SZEMÉLY", r"(teljes |szuletesi |leanykori |anyja |csaladi |vezetek|kereszt|uto|dolgozo |munkavallalo |ugyfel |berlo |tulajdonos )?nev(e)?"
                r"|dolgozo|munkavallalo|kapcsolattarto|ugyintezo|alairo|kepviselo"
                r"|(kapcsolattarto|ugyintezo|alairo|kepviselo|megrendelo|vevo|elado|felelos|vezeto|igazgato|hozzatartozo|ertesitendo|tanu|szerzo|keszito) neve"
                r"|becenev|felhasznalonev|felhasznalo|leanykori nev"),
    ("AZONOSÍTÓ", r"szul(etesi)?\.? ?(datum|ido|ev|adat(ok)?|hely(( es|,|/| -)? ?(ido|datum))?)?|taj( ?szam)?|ado(azonosito( jel)?|szam)|szemelyi( ig(azolvany)?)?( ?szam)?\.?"
                  r"|bankszamla(szam)?|szamlaszam|iban|utlevel(szam)?|jogositvany(szam)?|rendszam|torzsszam"),
    ("ELÉRHETŐSÉG", r"tel(efon)?(szam)?\.?|mobil(szam)?|e-?mail( ?cim)?|elerhetoseg"),
    ("CÍM", r"(lak|allando lak|levelezesi |szallitasi |szamlazasi )?cim|lakhely|lakohely|tartozkodasi hely|szekhely|telephely"),
]
_FEJLEC_RX = [(k, re.compile(r"^(?:" + m + r")[:.]?$")) for k, m in _FEJLEC]


def _fejlec_kategoria(v):
    if not isinstance(v, str) or not (2 <= len(v.strip()) <= 30): return None
    a = alap(v).strip()
    return next((k for k, rx in _FEJLEC_RX if rx.match(a)), None)


_AR_FEJLEC = re.compile(r"(osszeg|osszesen|(?<![a-z])ar(?![a-z])|egysegar|dij|ertek|netto|brutto|(?<![a-z])ft(?![a-z])|huf|eur|koltseg|anyag|afa|fedezet|keret)")


def _ar_oszlopok(ws):
    """Ár jellegű oszlopok: {oszlop: fejléc sora} – a fejléc szövege alapján (az első 15 sorban)."""
    ki = {}
    for sor in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 15)):
        if sum(1 for c in sor if isinstance(c.value, str) and c.value.strip()) < 3: continue     # fejlécsor: több szöveges cella
        for c in sor:
            if isinstance(c.value, str) and len(c.value) <= 25 and c.column not in ki and _AR_FEJLEC.search(alap(c.value)) \
                    and not re.search(r"mennyiseg|megnevezes|szam$|kod$", alap(c.value)):
                ki[c.column] = c.row
    return ki


def _ar_cella(ws, c, ar_oszlop, laza=True):
    """Pénzösszeg-e egy számcella: pénznem- vagy ezres tagolású formátum, ár fejlécű oszlop, ár jellegű sorcímke,
    vagy kerek ezres érték."""
    nf = c.number_format or ""
    if "#,##" in nf or "Ft" in nf or "€" in nf or "0.00" in nf or "# ##" in nf: return True
    if c.column in ar_oszlop and c.row > ar_oszlop[c.column]: return True
    for b in ws[c.row][:c.column - 1]:
        if isinstance(b.value, str) and b.value.strip():
            return bool(_AR_FEJLEC.search(alap(b.value)))
    return laza and isinstance(c.value, int) and c.value % 1000 == 0


_NEVSZERU = re.compile(r"(?<![\w])[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]{2,}(?:-[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+)?\.?\s+[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+")


def xlsx_szegmensek(ut):
    """Szövegcellák soronként, a 8+ jegyű egész számcellák szövegként (számként tárolt azonosító),
    valamint külön szegmensként: munkalapnevek, élőfej/élőláb, legördülő listák elemei, definiált nevek,
    a képletekbe írt szövegek. A negyedik visszaadott érték a „kényszerített” cellák listája: a név,
    születési adat, telefon, azonosító, cím fejlécű oszlopok minden cellája (cella, kategória)."""
    import openpyxl
    wb = openpyxl.load_workbook(ut)
    szeg, terkep, kenyszer, extra = [], [], [], []
    kenyszer_cellak = set()
    for ws in wb.worksheets:
        oszlop = {}
        def ures(c): return c is None or c.value is None or (isinstance(c.value, str) and not c.value.strip())
        for sor in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 10)):
            for c in sor:
                k = _fejlec_kategoria(c.value)
                if not k: continue
                jobb = ws.cell(row=c.row, column=c.column + 1)
                alatta = ws.cell(row=c.row + 1, column=c.column)
                if c.value.strip().endswith(":") and not ures(jobb) and not _fejlec_kategoria(jobb.value):
                    # űrlapcímke („Név:” mellett jobbra az érték) – nem oszlopfejléc: csak a mellette álló cella
                    if not (isinstance(jobb.value, str) and jobb.value.startswith("=")):
                        kenyszer.append((jobb, k, False)); kenyszer_cellak.add((ws.title, jobb.coordinate))
                    continue
                if ures(alatta) or c.column in oszlop: continue       # fejléc alatt adatnak kell állnia
                oszlop[c.column] = (c.row, k)
        # a magában álló „Név” / „Cím” fejléc terméklistában is előfordul: csak akkor kényszerítünk, ha a lapon
        # más személyes fejléc is van, vagy a felismerő az oszlop celláinak számottevő részét annak találta
        egyertelmu = sum(1 for col, (r_, k) in oszlop.items()
                         if alap(str(ws.cell(row=r_, column=col).value)).strip(" :.") not in ("nev", "neve", "cim", "cime"))
        for col, (fejsor, k) in oszlop.items():
            ketes = egyertelmu == 0
            ures_db = 0
            for (c,) in ws.iter_rows(min_row=fejsor + 1, min_col=col, max_col=col):
                v = c.value
                if v is None or (isinstance(v, str) and not v.strip()):
                    ures_db += 1
                    if ures_db >= 3 or all(x.value is None for x in ws[c.row]): break   # a táblázat vége
                    continue
                ures_db = 0
                if isinstance(v, bool) or (isinstance(v, str) and v.startswith("=")): continue
                if _fejlec_kategoria(v) or (isinstance(v, str) and alap(v).strip(" :.") in ALTALANOS_A): continue
                kenyszer.append((c, k, ketes)); kenyszer_cellak.add((ws.title, c.coordinate))

    def kulon(fajta, obj, szoveg):
        if szoveg and szoveg.strip():
            szeg.append(szoveg); terkep.append([((fajta, obj), 0, len(szoveg))])

    szamformak = set()
    for nev in list(wb.defined_names):
        kulon("NEV", ("wb", nev), nev.replace("_", " "))
    for ws in wb.worksheets:
        kulon("LAP", ws, ws.title)
        for hf in (ws.oddHeader, ws.oddFooter, ws.evenHeader, ws.evenFooter, ws.firstHeader, ws.firstFooter):
            for resz in (hf.left, hf.center, hf.right):
                kulon("HF", resz, resz.text)
        for dv in ws.data_validations.dataValidation:
            f1 = dv.formula1 or ""
            if f1.startswith('"') and f1.endswith('"'):
                kulon("DV", dv, f1[1:-1].replace(",", " | "))
            for attr in ("prompt", "promptTitle", "error", "errorTitle"):
                kulon("DVT", (dv, attr), getattr(dv, attr, None))
        for tnev in list(ws.tables.keys()):
            kulon("TBL", (ws, tnev), tnev.replace("_", " "))
        for nev in list(getattr(ws, "defined_names", {}) or {}):
            kulon("NEV", (ws, nev), nev.replace("_", " "))
        ar_oszlop = _ar_oszlopok(ws)
        for sor in ws.iter_rows():
            darabok, cellak, pos = [], [], 0
            for c in sor:
                if c.hyperlink is not None and c.hyperlink.tooltip:
                    kulon("HLT", c, c.hyperlink.tooltip)
                if c.number_format and '"' in c.number_format and c.number_format not in szamformak:
                    szamformak.add(c.number_format)
                    for lit in re.findall(r'"([^"]{3,})"', c.number_format): kulon("NF", (c.number_format, lit), lit)
                v = c.value
                if isinstance(v, bool): continue
                if isinstance(v, str) and v.startswith("="):
                    for lit in set(re.findall(r'"([^"]{3,})"', v)): kulon("KEP", (c, lit), lit)
                    continue
                if (ws.title, c.coordinate) in kenyszer_cellak and not isinstance(v, str): continue
                if isinstance(v, int) and len(str(abs(v))) >= 8 and not _ar_cella(ws, c, ar_oszlop): v = str(v)
                if isinstance(v, str) and v.strip():
                    if darabok: darabok.append(" | "); pos += 3
                    cellak.append((c, pos, pos + len(v))); darabok.append(v); pos += len(v)
            if cellak:
                szeg.append("".join(darabok)); terkep.append(cellak)
                if len(cellak) >= 2:                     # névszerű rövid cella külön is (a sor többi cellája félreviheti a modellt)
                    ridx = len(szeg) - 1; sor_szoveg = szeg[ridx]
                    for c, ca, cb in cellak:
                        v = sor_szoveg[ca:cb]
                        if 5 <= len(v) <= 80 and _NEVSZERU.search(v):
                            nagy = [alap(w) for w in re.findall(r"[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+", v)]
                            if not all(w in ALTALANOS_A or w in GYARTOK for w in nagy):
                                extra.append((v, ridx, ca))
    for v, ridx, ca in extra:
        szeg.append(v); terkep.append([(("CELLA", (ridx, ca)), 0, len(v))])
    return wb, szeg, terkep, kenyszer


_LAPNEV_TILOS = re.compile(r"[\[\]:*?/\\]")


def _nev_azonosito(s):
    """Excel-ben érvényes definiált név: betűk, számok, aláhúzás."""
    s = re.sub(r"[^\w.]+", "_", s).strip("_")
    return s if s and (s[0].isalpha() or s[0] == "_") else "N_" + s


def xlsx_kitakar(wb, szeg, terkep, talalatok, tabla, cel, jelentes=None, csere_szoveg=None, kenyszer=(), osszeg=False):
    from motor import Motor
    jelentes = jelentes if jelentes is not None else []
    atnevezes, nevcsere, szamforma = {}, {}, {}
    talalatok = [list(t) for t in talalatok]       # a külön felismert cellák találatai a saját sorukba kerülnek
    for i, cellak in enumerate(terkep):
        c0 = cellak[0][0]
        if isinstance(c0, tuple) and c0[0] == "CELLA":
            ridx, ca = c0[1]
            if talalatok[i]:
                # a külön nézett cellában csak a megerősített találat számít (magyar névmodell, szabály vagy lista)
                talalatok[ridx] = Motor._osszevon(talalatok[ridx] + [(a + ca, b + ca, k, f, sc) for a, b, k, f, sc in talalatok[i]
                                                                     if set(f) & set("BRLC")])
                talalatok[i] = []
                for a, b, k, f, sc in talalatok[ridx]:           # összevont találat: legyen bejegyzése a táblában
                    if (k, alap(szeg[ridx][a:b]).strip(" .,:;")) not in tabla: Motor.tabla_bovit(tabla, k, szeg[ridx][a:b], f, sc)
    eredeti_ertek = {}
    oszlop_stat, kenyszer = {}, list(kenyszer)             # oszloponként: [szövegcellák, névnek felismert cellák, a többi cella]
    for s, cellak, tl in zip(szeg, terkep, talalatok):
        for c, ca, cb in cellak:
            uj_kesz = None
            belso = [(max(a, ca) - ca, min(b, cb) - ca, k, alap(s[a:b]).strip(" .,:;"))
                     for a, b, k, f, sc in tl if a < cb and b > ca]
            if not isinstance(c, tuple) and isinstance(c.value, str):
                st = oszlop_stat.setdefault((c.parent.title, c.column), [0, 0, []])
                st[0] += 1
                if sum(b - a for a, b, k, _ in belso if k == "SZEMÉLY") >= 0.6 * max(1, cb - ca): st[1] += 1
                elif not belso: st[2].append(c)
            if isinstance(c, tuple) and c[0] in ("LAP", "TBL", "NEV"):
                # rövid, környezet nélküli név: a modell itt sokat téved („Anyaglista”) – csak szabály, lista,
                # többszavas személynév vagy a dokumentumban máshol is megtalált adat számít
                jo = []
                for (a, b, k, kulcs), (_, _, _, f, sc) in zip(belso, [t for t in tl if t[0] < cb and t[1] > ca]):
                    e = tabla.get((k, kulcs))
                    if set(f) & set("RL") or (k == "SZEMÉLY" and " " in s[ca:cb][a:b].strip() and sc >= 0.8) \
                            or (e and e["db"] > 1):
                        jo.append((a, b, k, kulcs))
                    elif e and e["db"] <= 1: tabla.pop((k, kulcs), None)
                belso = jo
                if not belso and csere_szoveg and csere_szoveg(s[ca:cb]) != s[ca:cb]:
                    uj_kesz = csere_szoveg(s[ca:cb])        # a dokumentumban máshol megtalált adat (ékezet nélkül is)
            if not belso and uj_kesz is None: continue
            v = s[ca:cb]
            if not isinstance(c, tuple): eredeti_ertek[(c.parent.title, c.coordinate)] = v
            szavak_ = v.split()
            if not isinstance(c, tuple) and len(v) <= 40 and 2 <= len(szavak_) <= 4 \
                    and all(w[0].isupper() and w.strip(".-").replace("-", "").isalpha() for w in szavak_) \
                    and sum(b - a for a, b, k, _ in belso) < len(v.strip()) \
                    and any(k in ("SZEMÉLY", "CÍM") for a, b, k, _ in belso):
                # rövid, csupa nagybetűs szavakból álló cella részleges találattal (pl. „Hidegkuti [CÍM]”): az egész
                # cella egy adat – a név másik fele nem maradhat olvasható
                k_ = "SZEMÉLY" if any(k == "SZEMÉLY" for a, b, k, _ in belso) or not any(ch.isdigit() for ch in v) else belso[0][2]
                c.value = helyettesito(dict(Motor.tabla_bovit(tabla, k_, v.strip(), "H"), rag="")); continue
            ki, ut = [], 0
            for a, b, k, kulcs in sorted(belso):
                ki += [v[ut:a], helyettesito(tabla[(k, kulcs)])]; ut = b
            uj = "".join(ki + [v[ut:]]) if uj_kesz is None else uj_kesz
            if not isinstance(c, tuple):
                c.value = uj; continue
            fajta, obj = c
            if fajta == "LAP":                      # munkalapnév: tiltott karakterek nélkül, max. 31 jel
                ws = obj; uj = _LAPNEV_TILOS.sub("", uj)[:31].strip() or "Munkalap"
                n, alapnev = 2, uj
                while uj in wb.sheetnames and uj != ws.title: uj = f"{alapnev[:28]} {n}"; n += 1
                atnevezes[ws.title] = uj; ws.title = uj
            elif fajta == "HF":
                obj.text = uj
            elif fajta == "DV":
                obj.formula1 = '"' + uj.replace(" | ", ",") + '"'
            elif fajta == "KEP":
                cella, lit = obj
                if isinstance(cella.value, str): cella.value = cella.value.replace(f'"{lit}"', f'"{uj}"')
            elif fajta == "DVT":
                setattr(obj[0], obj[1], uj)
            elif fajta == "HLT":
                obj.hyperlink.tooltip = uj
            elif fajta == "NF":
                forma, lit = obj; szamforma[forma] = szamforma.get(forma, forma).replace(f'"{lit}"', f'"{uj}"')
            elif fajta == "TBL":
                ws, regi = obj; t = ws.tables[regi]; ujnev = _nev_azonosito(uj)
                del ws.tables[regi]; t.name = t.displayName = ujnev; ws.tables[ujnev] = t
                nevcsere[regi] = ujnev
            elif fajta == "NEV":
                hol, regi = obj
                ujnev = _nev_azonosito(uj)
                tar = wb.defined_names if hol == "wb" else hol.defined_names
                dn = tar[regi]; del tar[regi]; dn.name = ujnev; tar[ujnev] = dn
                nevcsere[regi] = ujnev
    if atnevezes or nevcsere:                      # képletekben a régi munkalap- és definiált nevek cseréje
        def kepletcsere(x):
            for regi, uj in atnevezes.items():
                x = x.replace(f"'{regi}'!", f"'{uj}'!").replace(f"{regi}!", f"'{uj}'!")
            for regi, uj in nevcsere.items():
                x = re.sub(r"(?<![\w.])" + re.escape(regi) + r"(?![\w.])", uj, x)
            return x
        for ws in wb.worksheets:
            for sor in ws.iter_rows():
                for c in sor:
                    if isinstance(c.value, str) and c.value.startswith("="): c.value = kepletcsere(c.value)
            for dv in ws.data_validations.dataValidation:
                if dv.formula1 and not dv.formula1.startswith('"'): dv.formula1 = kepletcsere(dv.formula1)
        for dn in wb.defined_names.values():
            if dn.attr_text: dn.attr_text = kepletcsere(dn.attr_text)
    # névoszlop fejléc nélkül: ha egy oszlop szövegcelláinak legalább fele név, a többi rövid, nagybetűs cella is az
    for (lap, col), (ossz, nev, tobbi) in oszlop_stat.items():
        if ossz >= 3 and nev >= 2 and nev / ossz >= 0.5:
            for c in tobbi:
                v = c.value.strip()
                if 2 <= len(v) <= 40 and v[0].isupper() and not any(ch.isdigit() for ch in v) \
                        and alap(v).strip(" :.") not in ALTALANOS_A and not _fejlec_kategoria(v):
                    kenyszer.append((c, "SZEMÉLY", False))
    # fejléc szerinti oszlopok: ami a felismerés után is eredeti maradt, egészében kitakarva
    kdb = 0
    talalt_cella = {}                                       # (lap, oszlop) -> [kényszerített cellák, ebből felismert]
    for c, k, ketes in kenyszer:
        st = talalt_cella.setdefault((c.parent.title, c.column), [0, 0]); st[0] += 1
        if isinstance(c.value, str) and "[" in c.value and re.search(r"\[[^\]]+-\d+\]", c.value): st[1] += 1
    for c, k, ketes in kenyszer:
        v = c.value
        if v is None: continue
        if ketes:
            ossz, tal_db = talalt_cella[(c.parent.title, c.column)]
            if tal_db / max(1, ossz) < 0.3: continue
        if hasattr(v, "strftime"): sv = v.strftime("%Y.%m.%d.")
        else: sv = str(v)
        csak_alnev = re.fullmatch(r"\s*(\[[^\]]+\](-\w+)?[\s.,;|]*)+", sv)
        if k == "SZEMÉLY" and isinstance(v, str) and "[" in v and not re.fullmatch(r"\s*\[SZEMÉLY-\d+\](-\w+)?\s*", v):
            # névoszlopban más kategóriájúnak nézett vagy csak részben kitakart név: az egész cella egy személy
            sv = eredeti_ertek.get((c.parent.title, c.coordinate), sv)
            if not sv.startswith("["):
                c.value = helyettesito(dict(Motor.tabla_bovit(tabla, k, sv.strip(), "H"), rag="")); kdb += 1; continue
        if csak_alnev: continue                                                  # már csak álnév van benne
        maradek = re.sub(r"\[[^\]]+\](-\w+)?", "", sv).strip(" .,;|")
        if isinstance(v, str) and "[" in v and len(maradek) < 2: continue
        c.value = helyettesito(dict(Motor.tabla_bovit(tabla, k, sv.strip(), "H"), rag=""))
        c.number_format = "General"; kdb += 1
    if osszeg:                                     # Pénzösszeg bekapcsolva: az ár jellegű számcellák és képletek
        odb = 0
        for ws in wb.worksheets:
            ar_oszlop = _ar_oszlopok(ws)
            for sor in ws.iter_rows():
                for c in sor:
                    v = c.value
                    if v is None or isinstance(v, bool): continue
                    szam = isinstance(v, (int, float))
                    keplet = isinstance(v, str) and v.startswith("=") and c.column in ar_oszlop and c.row > ar_oszlop[c.column]
                    if (szam and v != 0 and _ar_cella(ws, c, ar_oszlop, laza=False) and not (isinstance(v, int) and abs(v) < 10 and c.column not in ar_oszlop)) or keplet:
                        c.value = "[ÖSSZEG]"; c.number_format = "General"; odb += 1
        if odb: jelentes.append(f"Pénzösszeg: {odb} ár jellegű számcella és képlet kitakarva (a munkafüzet így már nem számol)")
    if kdb: jelentes.append(f"Fejléc szerinti oszlopban (név, születési adat, telefon, azonosító, cím) egészében kitakart cella: {kdb} db")
    if csere_szoveg:                               # képletek és feltételes formázás szövegliteráljai, diagramcímek
        lit = lambda x: re.sub(r'"([^"]*)"', lambda m: '"' + csere_szoveg(m.group(1)) + '"', x)
        for ws in wb.worksheets:
            for sor in ws.iter_rows():
                for c in sor:
                    if isinstance(c.value, str) and c.value.startswith("=") and '"' in c.value: c.value = lit(c.value)
            try:
                for cf in ws.conditional_formatting:
                    for r in cf.rules:
                        if r.formula: r.formula = [lit(x) if isinstance(x, str) else x for x in r.formula]
            except Exception: pass
            for ch in getattr(ws, "_charts", []):
                try:
                    for p in ch.title.tx.rich.p:
                        for r in (p.r or []):
                            if r.t and csere_szoveg(r.t) != r.t: r.t = csere_szoveg(r.t)
                except Exception: pass
    nf = getattr(wb, "_number_formats", None)       # a stílustárban is (különben a régi formátum bent marad)
    if nf is not None:
        for i, f_ in enumerate(list(nf)):
            if f_ in szamforma: nf[i] = szamforma[f_]
    hiv = 0
    for ws in wb.worksheets:                       # számformátumok, cellahivatkozások címe
        for sor in ws.iter_rows():
            for c in sor:
                if c.number_format in szamforma: c.number_format = szamforma[c.number_format]
                h = c.hyperlink
                if h is not None and h.target:
                    t = h.target
                    if t.lower().startswith("mailto:"): uj = "mailto:anonim@example.invalid"
                    elif re.search(r"[\w.+-]+@[\w-]+\.", t) or (csere_szoveg and csere_szoveg(t) != t): uj = "https://example.invalid/"
                    else: uj = t
                    if uj != t: h.target = uj; hiv += 1
    if hiv: jelentes.append(f"Anonimizálva: cellahivatkozás címe – {hiv} db")
    xlsx_rejtett(wb, jelentes)
    wb.save(cel)


def xlsx_rejtett(wb, jelentes):
    """Megjegyzések, tulajdonságok, kimutatás-gyorsítótár, külső hivatkozások tisztítása; rejtett elemek jelzése."""
    from datetime import datetime
    megj = rejtett_sor = lathatatlan = 0
    for ws in wb.worksheets:
        for sor in ws.iter_rows():
            for c in sor:
                if c.comment is not None: c.comment = None; megj += 1
                if c.value is not None and (c.number_format == ";;;" or
                                            (c.font and c.font.color is not None and str(c.font.color.rgb).upper().endswith("FFFFFF"))):
                    lathatatlan += 1
        rejtett_sor += sum(1 for d in ws.row_dimensions.values() if d.hidden)
        rejtett_sor += sum(1 for d in ws.column_dimensions.values() if d.hidden)
    if megj: jelentes.append(f"Eltávolítva: cellamegjegyzés (szerzővel együtt) – {megj} db")
    rejtett_lap = [ws.title for ws in wb.worksheets if ws.sheet_state != "visible"]
    if rejtett_lap: jelentes.append("Rejtett munkalap (tartalma anonimizálva, de rejtve maradt): " + ", ".join(rejtett_lap))
    if rejtett_sor: jelentes.append(f"Rejtett sor/oszlop (tartalma anonimizálva): {rejtett_sor} db")
    if lathatatlan: jelentes.append(f"Láthatatlan cella (;;; formátum vagy fehér betű, tartalma anonimizálva): {lathatatlan} db")
    # kimutatás-gyorsítótár: az eredeti forrásadatok másolata
    pv = 0
    for ws in wb.worksheets:
        for p in getattr(ws, "_pivots", []):
            try:
                c = p.cache; c.records = None; c.saveData = False; c.refreshOnLoad = True
                from openpyxl.pivot.cache import SharedItems
                for cf in c.cacheFields: cf.sharedItems = SharedItems()
                pv += 1
            except Exception:
                pass
    if pv: jelentes.append(f"Kiürítve: kimutatás-gyorsítótár (megnyitáskor frissül) – {pv} db")
    kulso = 0
    for el in getattr(wb, "_external_links", []):
        try:
            el.file_link.Target = "kulso_forras.xlsx"; el.externalBook.sheetDataSet = None; kulso += 1
        except Exception:
            pass
    if kulso: jelentes.append(f"Kiürítve: külső hivatkozás útvonala és gyorsítótárazott adatai – {kulso} db")
    p = wb.properties
    volt = [n for a, n in (("creator", "szerző"), ("lastModifiedBy", "utolsó módosító"), ("title", "cím"),
                           ("subject", "tárgy"), ("keywords", "kulcsszavak"), ("description", "megjegyzés"),
                           ("category", "kategória")) if getattr(p, a, None)]
    if volt: jelentes.append("Eltávolítva: dokumentumtulajdonságok (" + ", ".join(volt) + ")")
    for a in ("creator", "lastModifiedBy", "title", "subject", "description", "keywords", "category",
              "identifier", "contentStatus", "version", "revision", "language"):
        try: setattr(p, a, None)
        except Exception: pass
    p.created = p.modified = datetime(2000, 1, 1)
    try:
        if len(wb.custom_doc_props): wb.custom_doc_props.props = []; jelentes.append("Eltávolítva: egyedi tulajdonságok")
    except Exception:
        pass


# ---------------------------------------------------------------- szöveg
def szoveg_olvas(ut):
    """Szövegfájl beolvasása: (szöveg, kódolás, BOM-bájtok). UTF-8/UTF-16 BOM alapján, BOM nélküli UTF-16-ot a
    NUL-bájtok arányából ismeri fel; egyébként UTF-8, majd közép-európai (cp1250) kódolás."""
    import codecs
    raw = open(ut, "rb").read()
    for bom, kod in ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")):
        if raw.startswith(bom): return raw[len(bom):].decode(kod, "replace"), kod, bom
    if len(raw) >= 4 and raw.count(b"\x00") > len(raw) // 4:
        kod = "utf-16-le" if raw[1::2].count(b"\x00") >= raw[0::2].count(b"\x00") else "utf-16-be"
        return raw.decode(kod, "replace"), kod, b""
    for kod in ("utf-8", "cp1250"):
        try: return raw.decode(kod), kod, b""
        except UnicodeDecodeError: continue
    return raw.decode("latin-1"), "latin-1", b""


# ---------------------------------------------------------------- lista (belső)
FORRAS = {"A": "EU-PII modell", "B": "magyar névfelismerő", "R": "szabály", "C": "címke (pl. „név:”)", "T": "továbbterjesztés", "L": "saját lista",
          "K": "névkiegészítés (a név utáni nagybetűs szó)", "F": "fájlnév", "O": "kimenet visszaolvasása (kép vagy nem kijelölhető szöveg)",
          "H": "oszlopfejléc (Excel)"}


def lista_html(fajlnev, tabla, megjegyzesek, cel, rejtett=()):
    sorok = []
    egysor = lambda t: re.sub(r"\s+", " ", t)
    for (k, _), e in sorted(tabla.items(), key=lambda x: (list(KATEGORIAK).index(x[0][0]), x[1]["alnev"])):
        f = e["forras"]
        nezd = []
        if f <= {"A"} or f <= {"B"}: nezd.append("Csak az egyik modell találta")
        if f == {"T"}: nezd.append("Csak egy máshol talált név ismétlődése alapján")
        if e["min_pont"] < 0.7 and not (f & {"R", "L", "C"}): nezd.append(f"Bizonytalan ({e['min_pont']:.2f})")
        sorok.append(
            f"<tr><td>{html.escape(e['alnev'])}</td><td>{html.escape(KATEGORIAK[k])}</td>"
            f"<td>{html.escape(egysor(e['eredeti']))}</td><td>{e['db']}</td>"
            f"<td>{', '.join(FORRAS.get(x, x) for x in sorted(f))}</td><td>{html.escape('; '.join(nezd))}</td></tr>")
    mj = "".join(f"<li>{html.escape(m)}</li>" for m in megjegyzesek)
    rj = "".join(f"<li>{html.escape(m)}</li>" for m in rejtett) or "<li>Nem találtunk rejtett adatot.</li>"
    open(cel, "w", encoding="utf-8").write(f"""<!DOCTYPE html><html lang="hu"><meta charset="utf-8">
<title>Kitakarási lista – {html.escape(fajlnev)}</title>
<style>body{{font:14px Segoe UI,Arial,sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top}}th{{background:#eee}}
.fig{{background:#fff3cd;border:1px solid #e0c060;padding:8px 12px;margin:12px 0}}</style>
<h2>Kitakarási lista – {html.escape(fajlnev)}</h2>
<div class="fig"><b>BELSŐ – ne add tovább.</b> Ez a lista az eredeti (kitakart) adatokat tartalmazza.
Készült: {datetime.now():%Y.%m.%d %H:%M}, helyben, a gépről semmi nem ment ki.</div>
<p>{len(tabla)} különböző kitakart elem. A „Mit érdemes megnézni” oszlop jelzi, hol bizonytalan a felismerés;
a döntés a tiéd.</p>
<table><tr><th>Álnév</th><th>Kategória</th><th>Eredeti</th><th>Db</th><th>Ki találta</th><th>Mit érdemes megnézni</th></tr>
{''.join(sorok)}</table>
<h3>Rejtett adatok (metaadat, megjegyzés, követett változás stb.)</h3><ul>{rj}</ul>
<h3>Amit a program nem vizsgált</h3><ul>{mj}</ul></html>""")

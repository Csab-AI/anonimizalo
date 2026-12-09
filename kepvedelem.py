"""Képtartalom védelme: QR-kód és arc felismerése, hogy ki lehessen takarni.

- QR-kód: OpenCV QRCodeDetector (beépített, modell nélkül). A kód tartalma (pl. e-mail-cím, telefonszám,
  link) bekerül a belső listába, a kód maga kitakarásra kerül.
- Arc: OpenCV YuNet arcfelismerő (opencv/face_detection_yunet, MIT-licenc, ~230 kB, a modellek mappában).
  Ha a modellfájl hiányzik, az arcfelismerés kimarad, és a lista ezt jelzi.
Mindkettő helyben fut.
"""
import os

ITT = os.path.dirname(os.path.abspath(__file__))
ARC_MODELL = os.path.join(ITT, "modellek", "arc", "face_detection_yunet_2023mar.onnx")


def qr_kodok(kep):
    """[(x0, y0, x1, y1, tartalom)] képpontban."""
    import cv2
    import numpy as np
    k = np.array(kep.convert("RGB"))[:, :, ::-1]
    ki = []
    try:
        ok, adatok, pontok, _ = cv2.QRCodeDetector().detectAndDecodeMulti(k)
    except Exception:
        ok = False
    if ok and pontok is not None:
        for adat, p in zip(adatok, pontok):
            xs, ys = p[:, 0], p[:, 1]
            m = max(4, int(0.08 * (xs.max() - xs.min())))        # a „csendes zóna” egy része is
            ki.append((int(xs.min()) - m, int(ys.min()) - m, int(xs.max()) + m, int(ys.max()) + m, adat or ""))
    return ki


def arcfelismero_elerheto():
    return os.path.exists(ARC_MODELL)


_arc = {}


def arcok(kep, kuszob=0.8):
    """[(x0, y0, x1, y1, pontszám)] képpontban. Nagy képet kicsinyítve vizsgál."""
    if not arcfelismero_elerheto(): return []
    import cv2
    import numpy as np
    k = np.array(kep.convert("RGB"))[:, :, ::-1]
    h, w = k.shape[:2]
    arany = min(1.0, 1600 / max(h, w))
    if arany < 1: k = cv2.resize(k, (int(w * arany), int(h * arany)))
    hh, ww = k.shape[:2]
    if "d" not in _arc:
        _arc["d"] = cv2.FaceDetectorYN.create(ARC_MODELL, "", (ww, hh), kuszob, 0.3, 5000)
    d = _arc["d"]; d.setInputSize((ww, hh)); d.setScoreThreshold(kuszob)
    _, talalat = d.detect(k)
    ki = []
    for t in (talalat if talalat is not None else []):
        x, y, bw, bh = (float(v) / arany for v in t[:4])
        if bw < 12 or bh < 12: continue
        m = 0.15 * max(bw, bh)
        ki.append((int(x - m), int(y - m), int(x + bw + m), int(y + bh + m), float(t[-1])))
    return ki


def vedendo_teruletek(kep, arc=True, terulet=None):
    """QR-kódok és arcok egy képen (vagy annak egy területén: (x0, y0, x1, y1)).
    Visszaad: (dobozok, jelentés-bejegyzések)."""
    if terulet:
        x0, y0, x1, y1 = (int(v) for v in terulet)
        x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(kep.width, x1), min(kep.height, y1)
        if x1 - x0 < 40 or y1 - y0 < 40: return [], []
        resz = kep.crop((x0, y0, x1, y1))
    else:
        x0 = y0 = 0; resz = kep
    dobozok, jel = [], []
    for a, b, c, d, adat in qr_kodok(resz):
        dobozok.append((a + x0, b + y0, c + x0, d + y0, "[QR-KÓD]"))
        jel.append("QR-kód kitakarva" + (f" (tartalma: {adat})" if adat else ""))
    if arc:
        for a, b, c, d, sc in arcok(resz):
            dobozok.append((a + x0, b + y0, c + x0, d + y0, "[ARC]"))
            jel.append(f"Arc kitakarva (biztosság: {sc:.2f})")
    return dobozok, jel

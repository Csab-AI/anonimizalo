"""Modellfájlok ellenőrzése és első indításkori letöltése.

Mindkét felismerő modell első indításkor a Hugging Face-ről töltődik le, rögzített változatból
(commit), SHA-256 ellenőrzéssel:
  - EU-PII modell (bardsai/eu-pii-anonimization-multilang-v3, Apache-2.0), kb. 343 MB
  - magyar névfelismerő (NYTK/named-entity-recognition-nerkor-hubert-hungarian, Apache-2.0)
    8 bites ONNX-változata (daraboscs/nerkor-hubert-hungarian-onnx-int8), kb. 112 MB
  - arcfelismerő a képekhez (opencv/face_detection_yunet, MIT), kb. 0,2 MB
Utána a program internet nélkül fut, dokumentum soha nem megy ki.
"""
import hashlib
import os
import urllib.request

ITT = os.path.dirname(os.path.abspath(__file__))
MODELLEK = os.path.join(ITT, "modellek")

_EU = "https://huggingface.co/bardsai/eu-pii-anonimization-multilang-v3/resolve/091984b5fbce4c161abc4776ed0f4e3206e1b374/"
_HU = "https://huggingface.co/daraboscs/nerkor-hubert-hungarian-onnx-int8/resolve/a3d0b92504372b2f5a87011e3aec0ec4af4ee132/"

_ARC = "https://huggingface.co/opencv/face_detection_yunet/resolve/3cc26e7f1014a5ee5d74a42acee58bafc9d0a310/"

# (helyi útvonal, letöltési cím vagy None, sha256)
FAJLOK = [
    ("eu-pii/model_int8.onnx", _EU + "onnx/model_quantized.onnx",
     "762c851fd948915cc40c5b226f0c8d19dd3a48064a171368fbc56ba97a8d1ce5"),
    ("eu-pii/tokenizer.json", _EU + "tokenizer.json",
     "609d8f4c067cd3950f88594c5a802616cea245823836ef5848ee4fc40aab5b6f"),
    ("eu-pii/config.json", None, "szoveg:9f34718817db63125b1dcd85b0b6923381ea7c443802675e81dd163d1f12b06c"),
    ("eu-pii/tokenizer_config.json", None, "szoveg:02055b886266b1a475bc324da83e273fe96e4974002f9d970f26e94aa73e5885"),
    ("hubert-ner/model_int8.onnx", _HU + "model_int8.onnx",
     "1b92282718489d4645b7445cb076358d41a1955f0347b2bd9a0fdf73385761e5"),
    ("hubert-ner/tokenizer.json", _HU + "tokenizer.json",
     "89d9e8d08b28cc5d8b09a8c9f40d16e5e7e1b9ad1ca680b2cc598a5febf26f57"),
    ("hubert-ner/config.json", _HU + "config.json",
     "dbb518e75bb948ee2f624b25cd7b21cf2f9af0ad15b46a3e0c4517e779595183"),
    ("arc/face_detection_yunet_2023mar.onnx", _ARC + "face_detection_yunet_2023mar.onnx",
     "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
]


def _sha_egyezik(ut, sha):
    """A „szoveg:” kezdetű összeg a programmal együtt terjesztett szövegfájlé: sorvég-független (CRLF = LF)."""
    if sha.startswith("szoveg:"):
        with open(ut, "rb") as f:
            return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest() == sha[7:]
    return _sha(ut) == sha


def _sha(ut):
    h = hashlib.sha256()
    with open(ut, "rb") as f:
        for d in iter(lambda: f.read(1 << 20), b""): h.update(d)
    return h.hexdigest()


def _letolt(url, cel, sha, naplo):
    reszleges = cel + ".part"
    nev = os.path.basename(cel)
    with urllib.request.urlopen(url, timeout=60) as r, open(reszleges, "wb") as o:
        ossz = int(r.headers.get("Content-Length") or 0); kesz = 0; utolso = -1
        while True:
            d = r.read(1 << 20)
            if not d: break
            o.write(d); kesz += len(d)
            if ossz:
                sz = kesz * 100 // ossz
                if sz != utolso and sz % 5 == 0:
                    naplo(f"Modell letöltése ({nev}): {sz}% – {kesz // 1_000_000} / {ossz // 1_000_000} MB"); utolso = sz
    if sha and _sha(reszleges) != sha:
        os.remove(reszleges)
        raise RuntimeError(f"A letöltött {nev} ellenőrzőösszege nem egyezik – próbáld újra az indítást.")
    os.replace(reszleges, cel)


def ellenoriz(naplo=print):
    """Hiányzó fájlokat letölti; ha valami nem pótolható, érthető hibával megáll."""
    for rel, url, sha in FAJLOK:
        ut = os.path.join(MODELLEK, rel)
        if os.path.exists(ut):
            if sha and not _sha_egyezik(ut, sha):        # sérült vagy kicserélt modellfájl
                if not url: raise RuntimeError(f"A modellek/{rel} fájl sérült – töltsd le újra a programot.")
                naplo(f"A modellek/{rel} fájl ellenőrzőösszege nem egyezik, újra letöltöm…")
                os.remove(ut)
            else:
                continue
        if not url:
            raise RuntimeError(f"Hiányzik: modellek/{rel} – töltsd le újra a programot.")
        os.makedirs(os.path.dirname(ut), exist_ok=True)
        naplo(f"Első indítás: modell letöltése a Hugging Face-ről (egyszer, összesen kb. 455 MB): {rel}")
        try:
            _letolt(url, ut, sha, naplo)
        except RuntimeError:
            raise
        except Exception as e:
            raise RuntimeError(f"Nem sikerült letölteni: {os.path.basename(ut)} ({e}). "
                               "Ellenőrizd az internetkapcsolatot, és indítsd újra.")

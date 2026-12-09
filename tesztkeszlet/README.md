# Tesztkészlet és mérés

Kitalált magyar dokumentumok (szerződés, jegyzőkönyv, ajánlat, önéletrajz, e-mail, Excel-költségvetés,
szkennelt levél) címkézett adatokkal. Minden név, cég, cím és azonosító kitalált.

```bash
python tesztkeszlet/generalo.py   # elkészíti a fájlokat (fajlok/) és a címkéket (cimkek.json)
python tesztkeszlet/meres.py      # lefuttatja az anonimizálót, és visszaolvassa a kimenetet
```

A mérés a kész kimeneti fájlban keresi az eredeti adatokat (PDF-nél szövegréteg + OCR).
Eredmény: `eredmenyek/utolso.json`; a futás az előző méréssel is összeveti.

Mérőszámok: kiszivárgás, felismerési arány kategóriánként, téves találat,
álnév-következetesség (ugyanaz a személy különböző ragozott alakokban ugyanazt az álnevet kapja-e),
valamint az ismert hiányosságok (Excel számcella, munkalapnév) külön.

Szkennelt PDF-hez Tesseract kell magyar nyelvi adattal (`hun.traineddata`).
A fájlok előállításához (generalo.py) a `reportlab`, `fonttools` és `python-docx` csomag is kell.

# Anonimizáló – local document anonymizer for Hungarian

Anonimizáló removes personal and business data from documents **on your own computer**.
It is my own self-developed tool: it combines two open recognition models with rule-based
checks, and it sends **no document data to the cloud**. The only network use is a one-time
download of the models from Hugging Face on first start.

Built for Hungarian construction and business documents (contracts, minutes, bids, letters),
but it works on any Hungarian text, and the main model also covers 23 other EU languages.

> Status: working desktop version, used in practice. A browser version and further
> security features are planned (see [Roadmap](#roadmap)).

## What it does

1. You start it, a local page opens in your browser (`http://127.0.0.1:8765` – reachable only
   from your own machine).
2. You drop in one or more documents and choose what to remove.
3. You get back the anonymized file and an internal list of what was removed.

Supported files: PDF (text and scanned), Word (.docx), Excel (.xlsx/.xlsm), images (JPG, PNG, TIFF,
BMP, WebP), TXT/MD/CSV. The PDF output is image-based, so removed text cannot be recovered from it.
Names found in the document are also removed from the output file name.

## Hidden data it removes

| File | Removed or anonymized |
| --- | --- |
| Word | Tracked changes (accepted first, so deleted text is gone), comments and their authors, author list, document properties and dates, company / manager / template (app.xml), custom properties, preview image (thumbnail), SharePoint metadata (customXml), attached template path, document variables, mail-merge source, field codes and hyperlink targets with e-mail addresses or names, embedded objects, EXIF data of embedded images. Footnotes, endnotes, text boxes, headers and footers are anonymized like the body. |
| Excel | Cell comments, document properties, custom properties, preview image, threaded comments, pivot cache data, external link paths and cached values, EXIF of images. Sheet names, headers/footers, drop-down list items, defined names and 8+ digit numbers stored as numbers are anonymized. Hidden sheets, rows and invisible cells are anonymized and reported. |
| PDF | The output is rebuilt from page images: metadata, comments, attachments, form fields, hidden layers, white text and earlier versions do not get into it. Text inside images and outlined (non-selectable) text is found with OCR; QR codes and faces in images are covered. |
| Images | Always re-encoded without metadata: EXIF (author, GPS, device, serial number, maker notes, embedded thumbnail), XMP, IPTC, ICC profile, PNG text fields, C2PA, data appended after the image. Visible text (OCR), QR codes and faces are covered. |
| Word, more | Image names and alt text, really cropped images (Word keeps the cropped part in the file), bookmark names, content control titles, hyperlink tooltips, chart and SmartArt text, printer settings, add-in data, ink, macros, document IDs. |
| Excel, more | Cell hyperlink targets and tooltips, data validation messages, table names, custom number formats. Charts, images, shapes, slicers, data model, connections and printer settings are not carried over. |
| Old formats | .doc, .xls, .rtf, .odt, .ods are converted locally with LibreOffice (if installed) and saved as .docx/.xlsx. |

Every removal is listed in the internal report.

## How it recognizes data

Results from all sources are combined: what one source misses, another can still catch.

| Source | What it finds |
| --- | --- |
| EU-PII model | Names, companies, addresses, contact details, identifiers (24 EU languages, incl. Hungarian) |
| Hungarian NER model (huBERT) | Hungarian person, organization and place names |
| Rules | E-mail, phone, Hungarian tax number, company registration number, bank account, IBAN, land registry number (hrsz.), chamber number, official file numbers, labelled fields ("név:", "tel:") |
| Propagation | Every further occurrence of a found name, also with a one-letter OCR error |
| Your own lists | `mindig_takard.txt` (always remove), `soha_ne_takard.txt` (never remove) |

On scanned or colour PDFs it also covers blue-ink signatures and stamps.

## Install and run

**Windows:** install Python 3.10 or newer, then double-click `INDITAS.bat`.
On first start it installs the Python packages and downloads the models (about 455 MB, once).

**Other systems:**

```bash
pip install -r requirements.txt
python app.py
```

Scanned PDFs need [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) with Hungarian
language data. Set the `TESSERACT` environment variable if it is not on your PATH.

## Models

Both models are downloaded on first start from a fixed revision and checked with SHA-256.

| Model | Source | Size | License |
| --- | --- | --- | --- |
| EU-PII (int8 ONNX) | [bardsai/eu-pii-anonimization-multilang-v3](https://huggingface.co/bardsai/eu-pii-anonimization-multilang-v3) | 309 MB + 34 MB tokenizer | Apache-2.0 |
| Face detection (YuNet) | [opencv/face_detection_yunet](https://huggingface.co/opencv/face_detection_yunet) | 0.2 MB | MIT |
| Hungarian NER (int8 ONNX) | [daraboscs/nerkor-hubert-hungarian-onnx-int8](https://huggingface.co/daraboscs/nerkor-hubert-hungarian-onnx-int8), an ONNX export of [NYTK/named-entity-recognition-nerkor-hubert-hungarian](https://huggingface.co/NYTK/named-entity-recognition-nerkor-hubert-hungarian) | 111 MB | Apache-2.0 |

## Measured results

| Test | Result |
| --- | --- |
| Own Hungarian test set (17 files: contracts, minutes, bids, CV, e-mail, Excel, scanned letter, images, hidden data) | 0 leaks in the output files, 79/79 hidden places cleaned, 6/6 inflected names with one pseudonym |
| Independent synthetic set: 400 Hungarian texts from `ai4privacy/pii-masking-openpii-1m` (validation) | 98.7% of 2,142 personal data items covered, 97.1% precision (masked characters that were really personal data) |
| Same Hungarian construction texts, EU-PII model alone vs. full pipeline | 75% → 100% of items covered |

Caveats: the own test set was used during development, so it is optimistic. The EU-PII model was trained on the
training part of the ai4privacy dataset, so the independent result is favourable to it. Scripts and results are in
`tesztkeszlet/`.

## Limitations – check these manually

- Not recognized: black-ink signatures, black-and-white stamps, logos, photos.
- Images: licence plates, logos, barcodes other than QR; text inside images embedded in Word or Excel.
- Face detection can miss faces in profile or very small; QR detection can miss damaged codes.
- Excel: text inside formulas; charts and images may be dropped from the saved file.
- No automatic tool finds everything. Review the result before you share a document.

The internal list (`..._kitakarasi_lista_BELSO.html`) contains the original data.
Do not share it.

## Roadmap

- Reversible pseudonymization: replace data with placeholders, send the text to an AI,
  then write the real data back into the AI's answer – locally.
- Hungarian inflection handling (e.g. *Kovács Pétert*, *Kovács Péternek* → one placeholder).
- Detection of hidden instructions for AI (prompt injection) in incoming documents.
- Browser version that runs fully on the visitor's machine.
- Published accuracy measurements on a Hungarian test set.

## License

Code: [Apache-2.0](LICENSE). Model credits: see [NOTICE](NOTICE).
The user interface and messages are in Hungarian.

## Author

**Csaba Darabos** – architect and construction project director, building AI tools for
construction workflows.
[LinkedIn](https://www.linkedin.com/in/darabos-csaba) · [daraboscsaba.com](https://www.daraboscsaba.com)

# Anonimizáló – local document anonymizer for Hungarian

Anonimizáló removes personal and business data from documents **on your own computer**.
It is my own self-developed tool: it combines two open recognition models with rule-based
checks, and it sends **no document data to the cloud**. The only network use is a one-time
download of the models from Hugging Face on first start.

> **Early version – always review the output before you share it.** No automatic tool finds
> everything. An independent review in December 2026 found several serious defects; the ones
> listed in [Independent review](#independent-review) are fixed and covered by tests, but the
> tool has not been validated on real-world documents at scale.

Built for Hungarian construction and business documents (contracts, minutes, bids, letters),
but it works on any Hungarian text, and the main model also covers 23 other EU languages.

## What it does

1. You start it, a local page opens in your browser (`http://127.0.0.1:8765`).
2. You drop in one or more documents and choose what to remove.
3. You get back the anonymized file and an internal list of what was removed.

Supported files: PDF (text and scanned), Word (.docx), Excel (.xlsx/.xlsm), images (JPG, PNG, TIFF,
BMP, WebP), TXT/MD/CSV; .doc, .xls, .rtf, .odt, .ods through a local LibreOffice, if installed.

- Data is replaced with pseudonyms (`[SZEMÉLY-1]`, `[CÉG-2]` …). Inflected forms of a name get the
  same pseudonym and keep the suffix: *Kovács Péternek* → `[SZEMÉLY-2]-nek`.
- The PDF output is image-based, so removed text cannot be recovered from it. After masking, every
  text page is read back with OCR; data that is still readable is masked again and reported.
- Names found in the document are also removed from the output file name.
- The uploaded original is deleted after processing. Output goes to the `kimenet` folder; the
  internal list (it contains the original data) goes to a `BELSO_ne_add_tovabb` subfolder.

## How it recognizes data

| Source | What it finds |
| --- | --- |
| EU-PII model | Names, companies, addresses, contact details, identifiers (24 EU languages, incl. Hungarian) |
| Hungarian NER model (huBERT) | Hungarian person, organization and place names |
| Rules | E-mail, phone, tax number, company registration number, bank account, IBAN, TAJ number, land registry number (hrsz.), licence plates, chamber numbers, official file numbers, birth dates, labelled fields ("név:", "tel:") |
| Propagation | Further occurrences of a found name with a real Hungarian suffix, also with a one-letter OCR error |
| Excel column headers | Every cell under a name, birth date, phone, ID or address header |
| Your own lists | `mindig_takard.txt` (always remove), `soha_ne_takard.txt` (never remove) |

The "special categories" option (health, religion, origin …) is experimental and off by default:
it misses most such data. Mask these by hand.

## Hidden data it removes

| File | Removed or anonymized |
| --- | --- |
| Word | Tracked changes (accepted first, so deleted text is gone), comments and authors, document properties and dates, company / manager / template, custom properties, preview image, SharePoint metadata, attached template path, document variables, mail-merge source, editing IDs (rsid), printer settings, add-in data, ink, macros, embedded objects, EXIF of embedded images. Text in footnotes, endnotes, text boxes, headers, footers, content controls, fields, hyperlinks, image names and alt text, bookmark names, style names, chart and SmartArt text is anonymized. Cropped images are really cropped. |
| Excel | Cell comments, properties, preview image, pivot cache data, external link caches, macros. Sheet names, headers/footers, drop-down lists, defined names, table names, number formats, hyperlinks, text inside formulas, chart titles and numbers or dates stored as values in personal-data columns are anonymized. Hidden sheets, rows and invisible cells are anonymized and reported. |
| PDF | The output is rebuilt from page images: metadata, comments, attachments, form fields, hidden layers, white text and earlier versions do not get into it. Rotated pages and shifted page boxes are handled. If a page is mostly an image, its text layer is not trusted and the image is read with OCR. QR codes and faces are covered. |
| Images | Always re-encoded without metadata (EXIF incl. GPS, maker notes and thumbnail, XMP, IPTC, ICC, PNG text, C2PA, appended data). Visible text (OCR), QR codes and faces are covered. |

Every removal is listed in the internal report.

## Install and run

**Windows:** install Python 3.10 or newer, then double-click `INDITAS.bat`.
On first start it installs the Python packages and downloads the models (about 455 MB, once).

**Other systems:**

```bash
pip install -r requirements.txt
python app.py
```

[Tesseract OCR](https://github.com/tesseract-ocr/tesseract) with Hungarian language data is
needed for scanned PDFs and images, and **strongly recommended for all PDFs**: without it the
output is not read back and text inside images is not checked. If it is not on your PATH, set the
`TESSERACT` environment variable or put its path into a `tesseract_utvonal.txt` file next to the program.

## Models

All models are downloaded on first start from a fixed revision and verified with SHA-256 at every start.

| Model | Source | Size | License |
| --- | --- | --- | --- |
| EU-PII (int8 ONNX) | [bardsai/eu-pii-anonimization-multilang-v3](https://huggingface.co/bardsai/eu-pii-anonimization-multilang-v3) | 309 MB + 34 MB tokenizer | Apache-2.0 |
| Hungarian NER (int8 ONNX) | [daraboscs/nerkor-hubert-hungarian-onnx-int8](https://huggingface.co/daraboscs/nerkor-hubert-hungarian-onnx-int8), an ONNX export of [NYTK/named-entity-recognition-nerkor-hubert-hungarian](https://huggingface.co/NYTK/named-entity-recognition-nerkor-hubert-hungarian) | 111 MB | Apache-2.0 |
| Face detection (YuNet) | [opencv/face_detection_yunet](https://huggingface.co/opencv/face_detection_yunet) | 0.2 MB | MIT |

## Measured results

| Test | Result |
| --- | --- |
| Own Hungarian test set (25 files, 96 labelled items in visible text, 132 hidden or special places) | 0 leaks found in the output files, 132/132 hidden places cleaned, 7/7 inflected names with one pseudonym, 3 false positives out of 190 |
| Independent reviewer's sample (8 fictional Hungarian documents, 140 items, names not in the test set) | before the fixes 131/140 (93.6%) masked, 10 false positives; after the fixes 132 of the 136 non-special items, 4 special-category items still missed |
| Synthetic set: 400 Hungarian texts from `ai4privacy/pii-masking-openpii-1m` (validation), 2,142 items | 98.7% of items at least 80% covered (95% CI 98.2–99.2%), 97.2% character-level precision |

Caveats: the own test set is used during development, so it is optimistic. The EU-PII model was
trained on the training part of the ai4privacy dataset, so that result is favourable to it; expect
roughly 93–97% on realistic Hungarian text. No other tool was run on the same data, so these numbers
are not a ranking. Scripts and results are in `tesztkeszlet/`.

Speed on a 2-core machine: about 6–7 s per dense PDF page, about 70 s for a 100 kB text file;
memory stays around 0.9 GB regardless of page count.

## Independent review

An independent agent reviewed the code in December 2026 (logic, goals, operation, security,
efficiency). Fixed and covered by tests since then: rotated PDF pages and shifted page boxes were
masked in the wrong place; an incorrect text layer of scanned PDFs was trusted; text in Word content
controls and fields was skipped; images were dropped from edited Word paragraphs; Excel name columns,
date cells and formula text were skipped; UTF-16 text files were misread; suffix stripping damaged
names (*Kornél*, *Gellért*); name propagation masked ordinary words (*Vasbeton*, *Lakatosmunkák*);
output files could overwrite each other; the local server accepted requests from other origins;
uploaded originals were kept.

## Limitations – check these manually

- Special categories of personal data (health, religion, origin, union membership).
- Black-ink signatures, black-and-white stamps, logos, licence plates in photos, barcodes other than QR.
- Text inside images embedded in Word or Excel (only QR codes and faces are covered there).
- Lower-case names, unusual identifiers (internal file numbers, user names), partial addresses.
- Excel: images and shapes may be dropped from the saved file; .xlsm is saved as .xlsx without macros.
- Multi-page TIFF and animated images are refused (save them as PDF).
- The masked area shows the length of the removed text, and kept suffixes reveal a little grammar.
- No sandboxing: do not process files from untrusted sources. Limits: 300 MB upload, 200 MB unpacked
  Office file, 40 megapixels per PDF page.

## Roadmap

- Reversible pseudonymization: send the pseudonymized text to an AI, then write the real data
  back into the AI's answer – locally.
- Detection of hidden instructions for AI (prompt injection) in incoming documents.
- Browser version that runs fully on the visitor's machine.
- A held-out test set and a comparison with other tools on the same data.

## License

Code: [Apache-2.0](LICENSE). Model credits: see [NOTICE](NOTICE).
The user interface and messages are in Hungarian.

## Author

**Csaba Darabos** – architect and construction project director, building AI tools for
construction workflows.
[LinkedIn](https://www.linkedin.com/in/darabos-csaba) · [daraboscsaba.com](https://www.daraboscsaba.com)

# Anonimizáló – local document anonymizer for Hungarian

Anonimizáló removes personal and business data from documents **on your own computer**.
It is my own self-developed tool: it combines two open recognition models with rule-based
checks, and it sends **no document data to the cloud**. The only network use is a one-time
download of the models from Hugging Face on first start.

> **Early version – always review the output before you share it.** No automatic tool finds
> everything. The code went through independent reviews in December 2026; the defects listed in
> [Independent review](#independent-review) are fixed and covered by tests. The tool has not been
> validated on real-world documents at scale.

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
  page is read back with OCR (needs Tesseract): known data that is still readable is masked again,
  and the visible words are compared with the PDF text layer. Words that are visible but missing
  from the text layer (text in images, outlined letters, a broken font table, a different hidden
  layer) are recognized from the OCR text; if the layer differs widely, the whole visible page is.
  This check depends on OCR quality: blurred, very small or handwritten text can be missed.
- Names found in the document are also removed from the output file name.
- The uploaded original is kept only in a temporary folder and deleted after processing, also when
  the upload or the processing fails. Output goes to the `kimenet` folder; the
  internal list (it contains the original data) goes to a `BELSO_ne_add_tovabb` subfolder.

## How it recognizes data

| Source | What it finds |
| --- | --- |
| EU-PII model | Names, companies, addresses, contact details, identifiers (24 EU languages, incl. Hungarian) |
| Hungarian NER model (huBERT) | Hungarian person, organization and place names |
| Rules | E-mail, phone, tax number, company registration number, bank account, IBAN, TAJ number, land registry number (hrsz.), licence plates, chamber numbers, official file numbers, birth dates, labelled fields ("név:", "tel:") |
| Propagation | Further occurrences of a found name with a real Hungarian suffix, also with a one-letter OCR error |
| Honorifics and family forms | A capitalized word before *úr, asszony, doktor …*; inflected common-word surnames (*Kisnek*); family forms (*Lakatoséknál*) |
| Excel column headers | Every cell under a name, birth date, phone, ID or address header, down to the end of that table; the cell next to a form label (`Név:`). A lone *Név* or *Cím* header counts only if the column looks like personal data (product lists stay). Numbers in such columns become text, so formulas that use them stop calculating. |
| Your own lists | `mindig_takard.txt` (always remove), `soha_ne_takard.txt` (never remove) |

The "special categories" option (health, religion, origin …) is experimental and off by default:
it misses most such data. Mask these by hand.

## Hidden data it removes

| File | Removed or anonymized |
| --- | --- |
| Word | Tracked changes (accepted first, so deleted text is gone), comments and authors, document properties and dates, company / manager / template, custom properties, preview image, SharePoint metadata, attached template path, document variables, mail-merge source, editing IDs (rsid), printer settings, add-in data, ink, macros, embedded objects, EXIF of embedded images. Text in footnotes, endnotes, text boxes, headers, footers, content controls, field results, quoted text in field codes, drop-down list items, legacy form field defaults and help texts, equations, hyperlinks, image names and alt text, bookmark names, style names, chart and SmartArt text is anonymized. Cropped images are really cropped. |
| Excel | Cell comments, properties, preview image, pivot cache data, external link caches, macros. Sheet names, headers/footers, drop-down lists, defined names, table names, number formats, hyperlinks, text inside formulas, chart titles and numbers or dates stored as values in personal-data columns are anonymized. Hidden sheets, rows and invisible cells are anonymized and reported. |
| PDF | The output is rebuilt from page images: metadata, comments, attachments, form fields, hidden layers, white text and earlier versions do not get into it. Rotated pages and shifted page boxes are handled. If at least half of a page is an image, the page is read with OCR in addition to its text layer; on other pages the read-back described above compares the visible text with the text layer. QR codes and faces are covered. |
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
output is not read back and text inside images is not checked. At start the program tests
Tesseract (it runs, the Hungarian data is present, a test image is read). If Tesseract is installed
but the test fails, PDF and image processing stops with an error instead of producing an
unchecked file, and the start page shows the reason. If it is not on your PATH, set the
`TESSERACT` environment variable or put its path into a `tesseract_utvonal.txt` file next to the program.

## Models

The models are downloaded on first start from a fixed revision. Every model, tokenizer and
configuration file is verified with SHA-256 at every start.

| Model | Source | Size | License |
| --- | --- | --- | --- |
| EU-PII (int8 ONNX) | [bardsai/eu-pii-anonimization-multilang-v3](https://huggingface.co/bardsai/eu-pii-anonimization-multilang-v3) | 309 MB + 34 MB tokenizer | Apache-2.0 |
| Hungarian NER (int8 ONNX) | [daraboscs/nerkor-hubert-hungarian-onnx-int8](https://huggingface.co/daraboscs/nerkor-hubert-hungarian-onnx-int8), an ONNX export of [NYTK/named-entity-recognition-nerkor-hubert-hungarian](https://huggingface.co/NYTK/named-entity-recognition-nerkor-hubert-hungarian) | 111 MB | Apache-2.0 |
| Face detection (YuNet) | [opencv/face_detection_yunet](https://huggingface.co/opencv/face_detection_yunet) | 0.2 MB | MIT |

## Measured results

| Test | Result |
| --- | --- |
| Own Hungarian test set (30 files, 104 labelled items in visible text, 161 hidden or special places, 18 words that must stay) | 0 leaks found in the output files, 161/161 hidden places cleaned, 9/9 inflected names with one pseudonym, 18/18 words kept, 5 false positives out of 229 masked items |
| First reviewer's sample (8 fictional Hungarian documents, 140 items, names not in the test set) | before the fixes 131/140 (93.6%) masked, 10 false positives; after the fixes 132 of the 136 non-special items, 4 special-category items still missed |
| Second reviewer's sample (3 fictional Hungarian texts, 81 items, written to probe inflection and common-word surnames) | as reviewed 78/81 (96.3%), 2 false positives, 4 of 24 persons with more than one pseudonym; after the fixes 80/81 fully masked and 1 partly (a "szül.:" label left), 1 false positive, 3 of 24 persons with more than one pseudonym |
| Synthetic set: 400 Hungarian texts from `ai4privacy/pii-masking-openpii-1m` (validation), 2,142 items | 98.7% of items at least 80% covered (95% CI 98.2–99.2%), 97.2% character-level precision |

Caveats: "0 leaks" means that none of the labelled items of that test set is readable in the output
files; it is not a statement about other documents. The own test set and the reviewers' samples
were used while fixing, so results on them are optimistic. The EU-PII model was trained on the
training part of the ai4privacy dataset, so that result is favourable to it; expect roughly
93–97% on realistic Hungarian text. No other tool was run on the same data, so these numbers are
not a ranking. Scripts and results are in `tesztkeszlet/`.

Speed on a 2-core machine: about 6–7 s per dense PDF page (50 pages: about 5 minutes), about
13 s per scanned page, about 65 s for a 100 kB text file, about 35 s per 1,000 Excel rows; memory
stays around 0.9 GB regardless of page count. Almost all of the time is model inference on the CPU.

## Independent review

Independent agents reviewed the code in December 2026 (logic, goals, operation, security,
efficiency). Fixed and covered by tests:

- First round: rotated PDF pages and shifted page boxes were masked in the wrong place; an
  incorrect text layer of scanned PDFs was trusted; text in Word content controls and fields was
  skipped; images were dropped from edited Word paragraphs; Excel name columns, date cells and
  formula text were skipped; UTF-16 text files were misread; suffix stripping damaged names
  (*Kornél*, *Gellért*); name propagation masked ordinary words (*Vasbeton*, *Lakatosmunkák*);
  output files could overwrite each other; the local server accepted requests from other origins;
  uploaded originals were kept.
- Second round: a wrong text layer was trusted when less than half of the page was an image or the
  letters were outlines; a Tesseract that could not run (for example missing Hungarian data) gave
  an unmasked file without an error; Word drop-down items, form field data, field codes and
  equations were skipped; Excel header columns were masked past the end of the table and in
  product lists, and 9-digit amounts were taken for identifiers; inflected common-word surnames
  and names before *úr* were missed; sheet names and single common nouns were masked as names;
  originals could remain after a failed upload; two configuration files had no checksum.

## Limitations – check these manually

- Special categories of personal data (health, religion, origin, union membership).
- Black-ink signatures, black-and-white stamps, logos, licence plates in photos, barcodes other than QR.
- Text inside images embedded in Word or Excel (only QR codes and faces are covered there).
- Lower-case names, unusual identifiers (internal file numbers), partial addresses.
- Names that are also common words at the start of a sentence (*Hajnal öt órakor…*) are decided by
  context and can go either way; two people with the same name (father and son) may share a pseudonym,
  and one person can get two pseudonyms when the forms differ much.
- Tables without headers: the models see cells without context, so a name can be labelled as a
  place or company (it is still masked), and an occasional common word is masked.
- PDF read-back relies on OCR; it cannot find text the OCR cannot read.
- The `kimenet` folder is not cleaned automatically; delete old results yourself.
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

# Anonimizáló – local document anonymizer for Hungarian

Anonimizáló removes personal and business data from documents **on your own computer**.
It is my own self-developed tool: it combines two open recognition models with rule-based
checks, and it sends **no document data to the cloud**. The only network use is a one-time
download of the models from Hugging Face on first start.

**No install needed:** try the [free online PDF anonymizer that runs in your browser](https://www.daraboscsaba.com/en/tools/document-anonymizer/)
– the file is never uploaded. Hungarian page:
[PDF kitakarás és anonimizálás feltöltés nélkül](https://www.daraboscsaba.com/anonimizalo/).

> **Early version – always review the output before you share it.** No automatic tool finds
> everything. The code went through independent reviews in December 2026; the defects listed in
> [Independent review](#independent-review) are fixed and covered by tests. The tool has not been
> validated on real-world documents at scale.

Built for Hungarian construction and business documents (contracts, technical documents, budgets
and bills of quantities, minutes, bids, letters),
but it works on any Hungarian text, and the main model also covers 23 other EU languages.

## What it does

1. You start it, a local page opens in your browser (`http://127.0.0.1:8765`).
2. You drop in one or more documents and choose what to remove.
3. You get back the anonymized file and an internal list of what was removed.
4. **Review step (on by default):** the original and the anonymized text are shown side by side
   (Word, Excel, TXT/CSV paragraph by paragraph or cell by cell with the changed words highlighted;
   PDF and images page by page). Next to it is the list of everything that was masked, with a
   "do not mask this" checkbox for each item, and you can select any text in the original and add it
   as "mask this too". "Apply and rerun" processes the file again from the original with your
   changes; "Done" deletes the originals. Without the review step the original is deleted
   immediately after processing, as before; with it, it stays in a temporary folder until you
   press "Done" (or after 3 hours at the latest, or the next start).

Supported files: PDF (text and scanned), Word (.docx), Excel (.xlsx/.xlsm), images (JPG, PNG, TIFF,
BMP, WebP), TXT/MD/CSV; .doc, .xls, .rtf, .odt, .ods through a local LibreOffice, if installed.

- Data is replaced with pseudonyms (`[SZEMÉLY-1]`, `[CÉG-2]` …). Inflected forms of a name get the
  same pseudonym and keep the suffix: *Kovács Péternek* → `[SZEMÉLY-2]-nek`.
- The PDF output is image-based, so removed text cannot be recovered from it. After masking, every
  page is read back with OCR (needs Tesseract): known data that is still readable is masked again,
  and the visible words are compared with the PDF text layer. Words that are visible but missing
  from the text layer (text in images, outlined letters, a broken font table, a different hidden
  layer) are recognized from the OCR text; if the layer differs widely, the masking based on the
  layer is discarded and the page is processed again as a scanned page, with a warning.
  This check depends on OCR quality: blurred, very small or handwritten text can be missed.
- Names found in the document are also removed from the output file name.
- The uploaded original is kept only in a temporary folder and deleted after processing (with the
  review step: when you close the review), also when the upload or the processing fails. Output goes to the `kimenet` folder; the
  internal list (it contains the original data) goes to a `BELSO_ne_add_tovabb` subfolder.

## Restore original names after AI processing

For PDFs and images the tool also writes the anonymized text (`<name>_anonim_szoveg.txt`) and a machine-readable key
(`<name>_<type>_kulcs_BELSO.json`, internal – it can reverse the anonymization). Paste the reply of an AI service
into the *Restore* box of the UI, pick the key, and the placeholders (`[SZEMÉLY-2]-nek`) are replaced by the original
names, with Hungarian suffixes re-attached and harmonized (`Péternek`, `Annával`, `Kft.-nek`). Everything runs locally.
A short mention of a name may be expanded to the full name on restore; inflected forms are counted in the report so they
can be skimmed. The logic lives in `visszaallit.py` (plain Python, shared with the browser version).

## How it recognizes data

| Source | What it finds |
| --- | --- |
| EU-PII model | Names, companies, addresses, contact details, identifiers (24 EU languages, incl. Hungarian) |
| Hungarian NER model (huBERT) | Hungarian person, organization and place names |
| Rules | E-mail, phone, tax number, company registration number, bank account, IBAN, TAJ number, land registry number (hrsz.), licence plates, chamber numbers (MMK, MÉK, É 15-0482) and designer/expert licence numbers on drawing title blocks (SZÉS-1-T 05-1215, KÉ-K 09-0880, TUÉ.: 03-0908), mobile numbers whose "+" the OCR dropped (36301234567), official file numbers, birth dates, labelled fields ("név:", "tel:", "szerződésszám:", "ajánlatszám:", "jegyzőkönyv száma:", "sorszám:" – several labels in one line too), document numbers before "számú szerződés / ajánlat / jegyzőkönyv" |
| Propagation | Further occurrences of a found name with a real Hungarian suffix, also with a one-letter OCR error; further occurrences of a found contract, offer or file number written without spaces |
| Company short names | The short form (*Havasrét*) gets the pseudonym of the full name (*Havasrét Generál Zrt.*) when it is unambiguous |
| Kept on purpose | Manufacturer and product names (Ytong, Porotherm, Baumit …; about 150 built in, extend with `soha_ne_takard.txt`), standards (MSZ EN …), concrete and steel grades, drawing numbers, the field names of a drawing title block in Hungarian and English (DRAWING, CLIENT, TERVEZŐ NEVE, ENGEDÉLY SZÁM …), item codes, trade words before *munkák / szerkezetek* (*Lakatos munkák*) even if a person is called Lakatos, a brand used as a product name even if the same word also appears as a company (*Baumit Kft.* is masked, *Baumit MPI 25* stays), budget header words, and amounts unless the amount option is on |
| Honorifics and family forms | A capitalized word before *úr, asszony, doktor …*; inflected common-word surnames (*Kisnek*); family forms (*Lakatoséknál*) |
| Excel column headers | Every cell under a name, birth date, phone, ID or address header, down to the end of that table; the cell next to a form label (`Név:`). A lone *Név* or *Cím* header counts only if the column looks like personal data. Numbers in such columns become text, so formulas that use them stop calculating. |
| Excel tables in general | A cell has no sentence around it, so a one-word hit counts only if both models agree or a rule finds it; large numbers in price columns are not treated as identifiers. Short cells that look like a name are also recognized on their own, so a full name in a remarks column is found; a lone surname in such a cell usually is not. |
| Your own lists | `mindig_takard.txt` (always remove), `soha_ne_takard.txt` (never remove) |

The "special categories" option (health, religion, origin …) is experimental and off by default:
it misses most such data. Mask these by hand.

The **amount option** (off by default) masks amounts written with a currency (*412 650 000 Ft + ÁFA*,
*1.250.000,- Ft*, *12,5 millió Ft*) and, in Excel, numbers and formulas in price columns (the workbook
no longer calculates then). It does not mask bare numbers in a PDF table without a currency, or
amounts written out in words. The date option relies on the model only and was not measured.

## Hidden data it removes

| File | Removed or anonymized |
| --- | --- |
| Word | Tracked changes (accepted first, so deleted text is gone), comments and authors, document properties and dates, company / manager / template, custom properties, preview image, SharePoint metadata, attached template path, document variables, mail-merge source, editing IDs (rsid), printer settings, add-in data, ink, macros, embedded objects, EXIF of embedded images. Text in footnotes, endnotes, text boxes, headers, footers, content controls, field results, quoted text in field codes, drop-down list items, legacy form field defaults and help texts, equations, hyperlinks, image names and alt text, bookmark names, style names, chart and SmartArt text is anonymized. Cropped images are really cropped. |
| Excel | Cell comments, properties, preview image, pivot cache data, external link caches, macros. Sheet names, headers/footers, drop-down lists, defined names, table names, number formats, hyperlinks, text inside formulas, chart titles and numbers or dates stored as values in personal-data columns are anonymized. Hidden sheets, rows and invisible cells are anonymized and reported. |
| PDF | The output is rebuilt from page images: metadata, comments, attachments, form fields, hidden layers, white text and earlier versions do not get into it. Rotated pages (`/Rotate`) and shifted page boxes are handled. Image-based pages that were scanned upside down or sideways are turned upright before OCR, with or without a text layer (the text layer of a turned page is ignored); scans without a text layer that are skewed up to about 8° are straightened. The output page is upright. A warning is shown if such a page has content but hardly any readable text, or if part of it runs in another direction (a sideways table on an upright page) – that part may stay unmasked. A skewed picture pasted into a text page is read after straightening and masked with rotated boxes. If at least half of a page is an image, the page is read with OCR in addition to its text layer; on other pages the read-back described above compares the visible text with the text layer. QR codes and faces are covered. Large drawing sheets (pages well above A3 with a text layer, e.g. a 2100 × 841 mm floor plan) are rendered in tiles, which is many times faster for drawings with a million line elements, and keep their original size in the output. On such sheets the read-back only looks for known data that is still readable: the drawing itself (dimensions, hatching) would read as foreign text. Very large page images are read back in parallel tiles. |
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
| Own Hungarian test set, the program's regression tests (39 files, 125 labelled items in visible text, 209 hidden or special places, 57 items that must stay) | 0 leaks found in the output files, 209/209 hidden places cleaned, 11/11 inflected names with one pseudonym, 57/57 kept, 15 false positives out of 318 masked items (13 of them OCR misreadings of real data) |
| First reviewer's sample (8 fictional Hungarian documents, 140 items, names not in the test set) | before the fixes 131/140 (93.6%) masked, 10 false positives; after the fixes 132 of the 136 non-special items, 4 special-category items still missed |
| Second reviewer's sample (3 fictional Hungarian texts, 81 items, written to probe inflection and common-word surnames) | as reviewed 78/81 (96.3%), 2 false positives; after the fixes 80/81 fully masked and 1 partly, 1 false positive |
| Third reviewer's sample (8 fictional construction documents: contracts, scanned contract, budgets in Excel and PDF, minutes, technical description, letter; 216 items, 158 items that must stay) | as reviewed 209/216 (96.8%), 12 of 158 kept items damaged, about 21 false positives, company short names 0/7 consistent; after the fixes 213/216 by the same script (2 of the 3 are the kept lower-case words *lakatos*, *kőműves* matching a surname; 1 real miss: *Vitézt* at the start of a sentence), 0 of 158 kept items damaged, 7 false positives (all OCR misreadings of real data on the scanned page) |
| Fourth reviewer's sample (11 fictional construction documents, names not used before; 216 items, 142 items that must stay) | **as reviewed, before any tuning on it: 212/216 (98.1%)**, 138 of 142 kept items intact, 7 false positives, companies 7/7 and persons about 5/10 consistent; a 1,620-row budget without personal data came back with 0 of 14,631 cells changed. After the fixes 216/216 by the same script. Separate probes as reviewed: names in an Excel column 73/74, lone names in a remarks column 8/24 (after the fixes 18/24) |
| Synthetic set: 400 Hungarian texts from `ai4privacy/pii-masking-openpii-1m` (validation), 2,142 items | 98.7% of items at least 80% covered (95% CI 98.2–99.2%), 97.2% character-level precision |

Caveats: "0 leaks" means that none of the labelled items of that test set is readable in the output
files; it is not a statement about other documents. The own test set and the reviewers' samples
were used while fixing, so the "after the fixes" results on them are optimistic; the "as reviewed"
numbers are the fair ones, and the most recent one is the fourth reviewer's 98.1%. The EU-PII model was trained on the
training part of the ai4privacy dataset, so that result is favourable to it; expect roughly
93–97% on realistic Hungarian text. No other tool was run on the same data, so these numbers are
not a ranking. Scripts and results are in `tesztkeszlet/`.

Speed on a 2-core machine: about 6–7 s per dense PDF page (50 pages: about 4.5–5 minutes), about
15–20 s per dense scanned page, about 65–75 s for a 100 kB text file, about 3 minutes for a Word
file with 2,000 paragraphs, about 50 s per 1,000 Excel rows; memory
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
- Third round (focused on contracts, technical documents and budgets): pages scanned upside down or
  sideways came out unmasked without a warning, and skewed scans were masked beside the text; a
  page with a broken font table was warned about but data stayed readable; contract, offer and
  report numbers stayed in the text; budgets were over-masked (manufacturer names, header words,
  large amounts turned into text); the short name of a company got a different pseudonym than its
  full name; trade words disappeared when a person had the same surname; the amount option masked
  almost nothing; chamber numbers of the form *MMK 09-1234* were missed.
- Fourth round: an upside-down or sideways scan that has a text layer ("searchable PDF") stayed
  readable without a warning; one sideways direction was accepted as upright; of several labelled
  numbers in one line only the first was masked; labels such as *Jegyzőkönyv száma* and *Sorszám*
  were not known; a name alone in an Excel remarks cell mostly stayed; a brand disappeared from
  product names when a company of the same name was present; the one-letter OCR tolerance also
  ran on Word files; the drawing number before *számú terv* was masked; temporary page images
  could remain after an interrupted run.

## Limitations – check these manually

- Special categories of personal data (health, religion, origin, union membership).
- Black-ink signatures, black-and-white stamps, logos, licence plates in photos, barcodes other than QR.
- Text inside images embedded in Word or Excel (only QR codes and faces are covered there).
- Lower-case names, unusual identifiers without a label, partial addresses, a given name standing alone.
- A common-word surname with a short suffix at the start of a sentence (*Vitézt akadályoztatása esetén…*).
- A phone number broken across two lines in a multi-column PDF: the second half can stay.
- Scanned tables and poor scans: OCR misreads some phone numbers and e-mail addresses, and the misread form can stay.
- A lone surname in a spreadsheet cell without a name header; identifiers that contain spaces and have no label.
- Chamber numbers in rarer forms (*MV-É/A 16-20418*, *MÉK É3 01-5062*).
- A page where only a few lines have a broken text layer: the difference can stay below the warning threshold.
- A page with parts in two directions (upright header, sideways table): only one direction is read; a warning is shown.
- Scans skewed by more than about 8°, skewed scans that also have a text layer, pictures pasted in rotated by 90° or skewed by more than about 8°, very faint or tiny text in pictures.
- With the amount option on: bare numbers in PDF tables, amounts written in words, forms like *25 M Ft*, and prices on a sheet without a header row stay; a VAT-percentage column under a price-like header is masked.
- Names that are also common words at the start of a sentence (*Hajnal öt órakor…*) are decided by
  context and can go either way; two people with the same name (father and son) may share a pseudonym,
  and one person can get two pseudonyms when the forms differ much.
- Drawing title blocks are forms, not sentences: the models see labels and values without the column header
  that gives them meaning. Labels are kept and licence numbers are caught by rule, but an unusual value in a
  title block (a person's name in an unexpected field, a code that identifies a company) can still stay.
- Tables without headers: the models see cells without context, so a name can be labelled as a
  place or company (it is still masked), and an occasional common word is masked.
- PDF read-back relies on OCR; it cannot find text the OCR cannot read.
- The `kimenet` folder is not cleaned automatically; delete old results yourself.
- Excel: images and shapes may be dropped from the saved file; .xlsm is saved as .xlsx without macros.
- Multi-page TIFF and animated images are refused (save them as PDF).
- The masked area shows the length of the removed text, and kept suffixes reveal a little grammar.
- The start key of the local page is part of the download links, so it appears in the browser history
  of your own machine.
- No sandboxing: do not process files from untrusted sources. Limits: 300 MB upload, 200 MB unpacked
  Office file, 40 megapixels per PDF page.

## Roadmap

- Reversible pseudonymization: send the pseudonymized text to an AI, then write the real data
  back into the AI's answer – locally.
- Detection of hidden instructions for AI (prompt injection) in incoming documents.
- Browser version that runs fully on the visitor's machine: [browser-based document anonymizer](https://www.daraboscsaba.com/en/tools/document-anonymizer/).
- A held-out test set and a comparison with other tools on the same data.

## License

Code: [Apache-2.0](LICENSE). Model credits: see [NOTICE](NOTICE).
The user interface and messages are in Hungarian.

## Author

**Csaba Darabos** – architect and construction project director, building AI tools for
construction workflows.
[LinkedIn](https://www.linkedin.com/in/darabos-csaba) · [daraboscsaba.com – AI tools for construction](https://www.daraboscsaba.com)

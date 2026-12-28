# Common problems of OCR tools, and how this app does

Checked on 2026-12-27. Sources: the issue trackers of Tesseract, OCRmyPDF, PaddleOCR,
RapidOCR, Umi-OCR, NAPS2, EasyOCR, surya, marker, docling and gImageReader, and user
reviews of ABBYY FineReader and Adobe Scan.

## Found in our app and fixed

Errors are wrong characters. "Before" is version 0.6.

| Problem elsewhere | In our app before | Now |
|---|---|---|
| Turned pages, [docling 3839](https://github.com/docling-project/docling/issues/3839) | English page upside down: 74.1 %. Arabic page: 18.6 % | 0.4 % and 3.1 %, the same as upright |
| Crooked pages, [OCRmyPDF 1161](https://github.com/ocrmypdf/OCRmyPDF/issues/1161) | Tilted by 2°: 17.8 % | 0.4 % |
| Several languages, [Tesseract 1579](https://github.com/tesseract-ocr/tesseract/issues/1579) | With "English" chosen, Arabic, Greek and Japanese lines became gibberish or vanished | "Automatic" reads each line with the right model |
| Lost hyphens, [docling 6276](https://github.com/docling-project/docling/issues/6276) | "well-developed" became "welldeveloped" in the full text | Hyphen kept |
| Protected PDFs, [docling 1081](https://github.com/docling-project/docling/issues/1081) | Only an error message | The app asks for the password |

Added later: columns in the right order and tables, see
[sections and tables](sections-and-tables.md), with version 0.10. And with version 0.9: **searchable PDFs**, where other tools often store Arabic
backwards. Ours was read back in the right order by PDFium (Chrome) and by Apple's PDF
reader (Preview). Adobe Reader was not tested.

Found on the way:

- **Crash.** The app could stop when it drew several PDF pages at the same moment,
  because PDFium must not be used by two threads at once.
- **Lines read upside down.** RapidOCR checks every line for being upside down, and got
  it wrong on Greek and old German print. Without this check and with level pages:
  `el-eastern` 24.7 → 15.3 %, `el-lives` 19.3 → 16.9 %, `de-garden1897` 17.1 → 7.6 %,
  `de-tales` 4.6 → 0.9 %. Slightly worse: `el-gazette2020`, 57.3 → 58.0 %.
- **Find and replace** missed words and phrases that go on in the next line.

## Checked and fine

- Blank pages, grainy blank pages and a photo without text: PP-OCR and Nuqta invent
  nothing. Not tested with Qwen.
- Low resolution: an English page at 75 dpi has 0.5 % errors.

## Known limits

- Vertical Japanese pages that lie on their side are not recognised as turned, because
  they look like horizontal lines. In automatic mode, one of five such pages that was
  upside down was turned the wrong way too.
- The mixed-language test page is computer-made and clean. Real mixed scans are harder.
- A Greek word inside an English line still loses its old accents.

## Not fixed yet

- Memory use over very long runs was not measured in this round.

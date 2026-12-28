# OCR + LLM compared with a single LLM pass

Measured on 2026-12-27 on an Apple M4 with 16 GB, on all 32 test pages that have a
reference text. The LLM is Qwen3.5 4B in every approach.

| Approach | What happens |
|---|---|
| OCR only | PP-OCRv5 or v6 reads the page |
| OCR + LLM, text only | The LLM corrects the OCR text without seeing the page |
| OCR + LLM, with the scan | The LLM reads doubtful lines again, seeing their picture. Doubtful means a confidence below 0.9, which was fixed before the first run |
| LLM only | The LLM gets the whole page and writes down its text in one pass |

## Result

The single pass is by far the most accurate overall. All numbers are averages.

| Approach | Wrong characters | Missing text | Seconds per page | Best on |
|---|---|---|---|---|
| OCR only | 15.1 % | 7.4 % | 5 | 8 pages |
| OCR + LLM, text only | 15.2 % | 7.2 % | 69 | 3 pages |
| OCR + LLM, with the scan | 13.9 % | 6.4 % | 38 | 8 pages |
| **LLM only** | **5.9 %** | **1.4 %** | 52 | **23 pages** |

"Best on" counts ties for each approach that shares the first place.

Wrong characters by kind of page:

| Pages | OCR only | + LLM, text only | + LLM, with the scan | LLM only |
|---|---|---|---|---|
| Arabic print (6) | 26.1 % | 27.2 % | 21.8 % | **9.7 %** |
| German print, 1843 to 1915 (5) | 3.7 % | 3.8 % | 3.7 % | **2.1 %** |
| Greek print (5) | 24.6 % | 25.0 % | 24.2 % | **8.6 %** |
| Japanese print (5) | 14.9 % | 15.9 % | 14.7 % | **9.0 %** |
| English print (3) | **0.2 %** | 0.3 % | **0.2 %** | 0.4 % |
| Turkish print (2) | **0.8 %** | 0.9 % | **0.8 %** | 1.2 % |
| English handwriting (2) | 17.6 % | 13.6 % | 17.4 % | **1.9 %** |
| German handwriting (2) | 14.7 % | 14.0 % | 13.0 % | **6.2 %** |
| Turkish handwriting (2) | 22.1 % | 20.9 % | 19.5 % | **6.3 %** |

## Why

- **Correcting without the scan is guessing.** It improved 144 lines and damaged 128.
- **Correcting with the scan is safe but limited.** It improved 99 lines and damaged 7.
  It cannot bring back lines that OCR did not find, or repair a wrong reading order.
- **OCR does not know when it is wrong.** On handwriting, only 27 of 197 lines counted
  as doubtful. So all of them were read again in a second run: 15.0 % errors in 101
  seconds per page, against 4.8 % in 42 seconds for the single pass.
- **On clean modern print, OCR is enough.** It is slightly better there and 5 to 12
  times faster.

## What the single pass does not give

- No positions. The app needs them to link text and scan, so it still finds the lines
  with PP-OCR and lays the text of the LLM over them.
- No sign of doubt. A misread word looks as good as a right one. The app compares the
  text with what PP-OCR read there and keeps the agreement as confidence.

## What this means for the app

The app already works this way where it matters most: Arabic books are read by Nuqta, a
small specialised LLM (1.8 % in an earlier run on the same pages), and handwriting by
Qwen, both in one pass with positions from PP-OCR. Two changes follow from the results:

1. Greek, Japanese and old German print would gain from a single pass too, for about 35
   to 65 seconds per page instead of 2 to 5. Since version 0.8, "Accurate" does this.
2. The LLM should not correct text by itself without seeing the scan. The app does not
   do this.

## Limits of this comparison

- Only 2 pages per language of handwriting, so those numbers are rough.
- The single-pass texts were saved in an earlier run, while the Mac was partly short of
  memory. Its times may be somewhat too long. That run also got the pages without the
  small straightening of up to 1.5° that the other approaches had.
- One Greek page, a gazette with a watermark, has 58 % errors with OCR and 2.8 % with
  the LLM. It accounts for much of the Greek difference.
- A larger LLM may correct better. This compares what runs well on this Mac.

Repeat it with `ocrbench approaches qwen`, and `--every-line` for the second run.

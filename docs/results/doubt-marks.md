# Marks for words that may have been misread

Measured on 2026-12-28 on the 32 pages with a reference text, about 11,000 words (for
Japanese, characters), read by Qwen 4B, and by Nuqta 0.8B for Arabic.

## Which sign finds mistakes?

Two signs were tested, and both together:

- **Certainty:** how likely the model found each piece of text that it wrote.
- **Disagreement:** PP-OCR read the word differently.

Share of all mistakes found when only the most doubtful words are marked, and in
brackets how many of those marks are right:

| Words marked | Disagreement | Certainty | Both |
|---|---|---|---|
| 5 % | 13 % (28 %) | 26 % (53 %) | **30 % (63 %)** |
| 10 % | 21 % (22 %) | 41 % (42 %) | **46 % (48 %)** |
| 20 % | 48 % (25 %) | 60 % (31 %) | **67 % (35 %)** |

Disagreement is best on clean print and nearly useless on Arabic, where PP-OCR reads
badly. So it counts less on pages where the two differ often.

The weights were fitted on one half of the pages and tried on the other half, both ways.

## The three settings in the app

Each cell: words marked / mistakes found / marks that are right.

| Pages | Few (default) | More | Many |
|---|---|---|---|
| All | 7 / 36 / 56 % | 17 / 62 / 39 % | 29 / 79 / 28 % |
| Arabic print | 7 / 32 / 31 % | 20 / 62 / 21 % | 37 / 77 / 14 % |
| Old German print | 6 / 50 / 50 % | 12 / 60 / 31 % | 20 / 71 / 22 % |
| English print | 0 / 24 / 71 % | 1 / 38 / 80 % | 1 / 57 / 60 % |
| Turkish print | 5 / 71 / 70 % | 6 / 79 / 58 % | 12 / 83 / 31 % |
| Greek print | 11 / 21 / 74 % | 39 / 55 / 52 % | 64 / 79 / 45 % |
| Japanese print | 6 / 46 / 65 % | 10 / 55 / 48 % | 22 / 72 / 27 % |
| English handwriting | 9 / 42 / 45 % | 25 / 92 / 38 % | 46 / 92 / 20 % |
| German handwriting | 9 / 43 / 53 % | 21 / 74 / 40 % | 33 / 83 / 28 % |
| Turkish handwriting | 17 / 46 / 61 % | 46 / 78 / 39 % | 70 / 92 / 30 % |

**An unmarked word is not guaranteed to be right.** Even "Many" leaves about a fifth of
the mistakes unmarked. The app says so next to the marks.

## Fast reading

There, only PP-OCR reads the page, so its own confidence decides, letter by letter. That
is far better than its confidence for a whole line: on English print, the most doubtful
10 % of words hold 69 % of the mistakes, against 0 % when going by lines.

These weights were fitted on the same pages they were tried on, and without Greek, where
PP-OCR gets most words wrong. Old Greek print should be read accurately instead.

## Limits

- Mistakes are counted against reference texts that are not perfect. The Arabic text
  differs from the printed book in places, which counts as a mistake here.
- Text that the model left out can only be marked if PP-OCR read it clearly. The app then
  keeps PP-OCR's line and marks all of it. On the test pages this brought back a skipped
  column (`ja-court`, 16.5 to 10.3 %) and added a printed "Digitized by Google".
- Pages read by a cloud service get no marks, as not all of them report certainty. Your own
  server does, since version 0.12.
- Pages read before version 0.8 have no marks until they are read again.

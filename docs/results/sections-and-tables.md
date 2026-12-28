# Sections, reading order and tables

Measured on 2026-12-29.

## Finding the blocks of a page

Two layout models were compared by eye on 19 pages: print in six languages, handwriting,
vertical Japanese, a newspaper-like page and pages of a paper.

| | PP-DocLayoutV4 | docling heron |
|---|---|---|
| Size, time per page | 136 MB, 0.3 s | 171 MB, 0.2 s |
| Headings, captions, figures in print | good | good, and also knows list items |
| Handwriting | text blocks | often takes the whole page for a picture or a form |
| Vertical Japanese | columns kept together | breaks columns into pieces |
| Reading order | yes | no |

The app uses PP-DocLayoutV4. Both are under the Apache 2.0 licence and run on the
processor, so the graphics chip stays free.

## Reading order

Lines now follow the order of the blocks. With the same OCR text, the average error rate
of PP-OCR on the 32 reference pages fell from 15.4 to 13.0 %, and no page got worse by
more than 0.3 points:

| Page | Before | Now |
|---|---|---|
| Greek gazette with two columns | 58.0 % | 4.5 % |
| Japanese page with a title in the margin | 32.4 % | 14.5 % |
| German magazine page with a poem | 13.2 % | 8.4 % |

In the app as a whole, with automatic language, Fast mode went from 11.6 % (version 0.8) to
9.2 %. Accurate mode stays at 4.7 %, because the LLM already read columns in order.

## Tables

Rows and columns are worked out from where the words stand, without a model. The test
pages are from the Statistical Abstract of the United States (public domain). For the
modern edition, the text inside the PDF tells which cells are neighbours.

| Table | Size | Neighbours to the right | Neighbours below |
|---|---|---|---|
| 2012, page 9, table 3 | 17 x 9 | 98 % | 94 % |
| 2012, page 9, table 4 | 13 x 9 | 94 % | 94 % |
| 2012, page 9, table 5 | 20 x 6 | 99 % | 98 % |
| 2012, page 10 | 81 x 7 | 99 % | 98 % |
| 2012, page 18 | 53 x 10 | 100 % | 100 % |

The numbers are the share of true neighbours that were found. 96 to 100 % of the found
ones are right. Repeat this with `ocrbench tables`.

Two scans from 1900 were checked by eye. One gives all 8 columns. The other is printed
sideways: the app now turns it and finds the columns, but OCR missed some of the row
labels.

## Limits

- Headings of tables that go over several rows stay in several rows.
- Text that goes over several lines within a cell becomes several rows.
- Tables in handwriting were not tested.
- The block types were judged by eye, not counted. A wrong type can be corrected in the
  full text view.

# OCRLLM on the command line

Reads scans, photos and PDFs, and writes their text into files. It reads exactly as the
app does, and does not touch the documents in the app unless `--add` is given.

```bash
backend/.venv/bin/ocrllm scan.pdf                     # writes scan.docx next to it
backend/.venv/bin/ocrllm books -r -f pdf -o results   # a folder and all folders in it
backend/.venv/bin/ocrllm letter.jpg --accurate -f txt -f md
backend/.venv/bin/ocrllm scan.pdf --mark              # marks words that may be wrong
backend/.venv/bin/ocrllm page.png -o - | grep Invoice # prints the text
```

To type only `ocrllm`, add this line to `~/.zshrc`:

```bash
alias ocrllm="/path/to/OCRLLM/backend/.venv/bin/ocrllm"
```

On Windows the command is `backend\.venv\Scripts\ocrllm.exe`.

## Options

| Option | What it does |
|---|---|
| `-f`, `--format` | `docx` (usual), `pdf` (the scan with searchable text), `txt` or `md`. Can be given several times |
| `-r`, `--recursive` | also reads the folders inside a folder |
| `-o`, `--output` | a folder for the results. Keeps the structure of the folders. `-` prints the text |
| `--mark [few, more, many]` | marks words that may be wrong: yellow in Word and PDF, `(?)` in text and Markdown |
| `--report` | lists those words with their page and line |
| `--accurate` | for handwriting and old print, about five times slower |
| `--lang` | the language, if it is the same for all files. Usually found out by itself |
| `--pages 10-50` | only these pages. Also `3`, `10-` and `1,5-7` |
| `--server` | reads on the other computer that is set up in the app |
| `--gentle` | rests after each page |
| `--password` | asks for the password of locked PDFs |
| `--join-pages`, `--keep-lines`, `--headers` | as in the app's export |
| `--add` | also puts the files into the app, to correct them there |
| `--force` | reads again, and replaces files that exist |
| `--dry-run` | shows what would be read, and how long it may take |

## Good to know

- **An interrupted run goes on** where it stopped when the same command is run again.
  Pages that could not be read get another chance.
- **Files that exist are safe.** Only files that this command has written, and that nobody
  has changed since, are written again. Everything else needs `--force`. The scan itself is
  never replaced: a PDF next to its scan is called `scan.ocr.pdf`.
- **Texts are kept for a month** in the folder `cli` beside the app's documents. Another
  format or `--mark` therefore takes a moment, not another reading.
- **The app goes first.** While it reads pages on this computer, the command waits.
- **Marks are hints.** Unmarked words can be wrong too. See
  [how well the marks work](results/doubt-marks.md).
- **For scripts:** messages go to standard error, texts and lists to standard output. The
  exit code is 0 if all went well, 1 if something could not be read, 2 for wrong options,
  and 130 after Ctrl+C.

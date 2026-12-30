# Varak

Reads text from scans and photos on your own computer, and helps you correct it. The
scan is on the left, the text on the right, and both are linked word by word.

## Start

```bash
./dev.sh                       # the app in the browser, at http://127.0.0.1:5173
```

As a Mac app: `desktop/mac/build.sh`, then open `desktop/mac/dist/Varak.app`. For now it
needs this folder, because the backend runs from here. For Windows,
`desktop/windows/build.sh` makes a package that can be copied to another computer.

On the command line, for single files and whole folders, see [docs/cli.md](docs/cli.md):

```bash
backend/.venv/bin/varak books -r -f docx -o results
```

First-time setup needs Python 3.14, Node, `llama.cpp`, and Apple's Command Line Tools for the Mac app:

```bash
(cd backend && python3.14 -m venv .venv && .venv/bin/pip install --pre -e '.[dev,neural]')  # leave out neural on other systems
(cd frontend && npm install)
```

Models are downloaded into `models/` when they are first needed.

## Parts

| Folder | What it is |
|---|---|
| `backend/` | OCR, storage, search, chat. A local API, see its `openapi.json` |
| `frontend/` | The interface, in Svelte. Knows only the API |
| `desktop/` | The windows for Mac and Windows around the interface |
| `remote/` | A small server for another computer that does the heavy reading |
| `bench/` | Measures accuracy and speed of models and versions |

Documents and edits are kept in `~/Library/Application Support/Varak` on a Mac.
If you used the app when it was still called OCRLLM, they stay in the folder of that name.
Nothing is sent anywhere. Set `VARAK_DATA` to use another folder.

## Tests

```bash
(cd backend && .venv/bin/python -m pytest -q)
(cd bench && .venv/bin/python -m pytest -q)
(cd frontend && npm test && npm run check)
```

## Design

The interface follows Apple's guidelines for the Mac. Every decision and its alternatives:
[docs/design/2026-12-30-apple-ui.md](docs/design/2026-12-30-apple-ui.md)

## Results

- [OCR + LLM compared with a single LLM pass](docs/results/ocr-llm-vs-llm-only.md)
- [Marks for words that may have been misread](docs/results/doubt-marks.md)
- [Sections, reading order and tables](docs/results/sections-and-tables.md)
- [Highlights found on the scan](docs/results/highlights.md)
- [Common problems of OCR tools, and how this app does](docs/results/common-ocr-problems.md)
- `bench/.venv/bin/ocrbench history` compares the versions of this app

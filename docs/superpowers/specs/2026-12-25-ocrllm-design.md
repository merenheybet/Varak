# OCRLLM design

Date: 2026-12-25
Status: awaiting review of the written spec

## 1. Purpose

A desktop app for macOS and Windows that turns PDFs and images into corrected text. The scan is on the left and the text on the right. OCR and LLM correction run locally by default. The app marks the places a human should check.

**Users:** the author and a few people they know. No accounts, server or syncing.

**Content:** a mix. Arabic is mainly scanned pages of printed books. Latin script is a mix of handwriting and documents in English, German and Turkish. Greek and Japanese are also required. Handwritten Arabic is a low priority.

### Success criteria

- A user can import a document, work through its flags, and export corrected text without leaving the app.
- No document content leaves the computer without an explicit action by the user.
- Scrolling stays smooth and typing feels instant in a 500-page document while OCR is running, on an M4 Mac with 16 GB and on a typical Windows laptop.
- The default installation, including OCR models and one correction model, takes 5 GB or less. Handwriting and hard-page models are optional downloads that can be removed in the app. The page image cache has a size limit.
- The rest of the computer stays usable while the app works in the background (section 5.2).
- Numeric accuracy targets per script are set at the end of phase 1, from measured results.

## 2. Architecture

Three parts, each replaceable on its own:

| Part | Technology | Responsibility |
|---|---|---|
| Backend | Python, FastAPI, SQLite | All documents, processing, rules and storage |
| Frontend | Svelte 5, TypeScript | Display and input only |
| Shell | Tauri (fallback: Electron) | Window, installer, starting and stopping the backend |

OCR and LLM inference run in worker processes separate from the API process. The OCR process ends after 20 quiet seconds, which frees its memory. The API process itself needs about 70 to 160 MB. OCR models run through ONNX Runtime where possible. The LLM runs behind a replaceable runtime interface (section 3.5). Every required feature must work on both macOS and Windows without special hardware, so MLX and neural processors (NPUs) are optional accelerators.

### 2.1 Frontend/backend separation

The frontend must be replaceable without changing the backend.

- The only connection is a versioned local API under `/api/v1`: HTTP for requests, plus an event stream for progress and new results.
- The backend's OpenAPI document is the contract. Frontend types are generated from it, never written by hand. Event payloads are defined as schemas in the same document.
- `backend/`, `frontend/` and `shell/` are separate top-level folders with their own dependencies. None imports code from another.
- The frontend never reads the database, document files or models directly.
- Flagging, suggestion checks, version history, paragraph joining and export all live in the backend.
- The API describes documents, not screens. It has no endpoints shaped around a particular view and returns no HTML or CSS.
- The shell holds no document logic. The frontend also runs in a normal browser during development.
- Backend tests use the API with no frontend present.

**Why a web interface and not egui or Iced:** compared on 2026-12-27. The window with a 500-page document needs about 206 MB, including all WebKit processes. Small test windows needed 66 MB (egui) and 49 MB (Iced) without any scans. The difference is small next to a model of 3.7 GB, and both toolkits have open bugs in editing Arabic text (egui 8576, Iced 250 and 3294). This can be revisited if those change.

Conventions that any frontend must follow:

- **Positions** are polygons in page coordinates from 0 to 1, with the origin at the top left of the upright page.
- **Text offsets** count Unicode code points. JavaScript strings count UTF-16 units, so the frontend converts at the API boundary.
- **Text** is stored in logical order, not visual order. Each line has a direction: left-to-right, right-to-left or vertical.

### 2.2 Local security

The backend listens only on the loopback address, on a free port. The shell generates a random token per session, and every request must carry it, including those for images and events. The backend also checks the request origin. In development, a start script supplies the token.

## 3. Backend components

| Component | Responsibility |
|---|---|
| Importer | Turns PDFs and images into pages. Reuses embedded PDF text when it passes a quality check, otherwise queues OCR. The user can force OCR. |
| Page renderer | Renders and caches page images at several sizes. |
| OCR engines | One interface: page or region in; lines out with text, polygon, direction and optional confidence. |
| Flagger | Combines signals into flags with a level and a reason. |
| Corrector | Requests suggestions from the LLM and validates them. |
| Job queue | Runs work page by page with pause, resume, cancel and retry. The page being viewed goes first. |
| Model manager | Downloads models on first use, verifies checksums and records each licence. |
| Exporter | Builds output from the Reading form of the text. |

### 3.1 OCR engines

Initial candidates, to be decided in phase 1:

- **Print:** PP-OCR models. PaddleOCR-VL for hard layouts, if it runs on both systems.
- **Printed Arabic books:** a specialised vision model. It reads the whole page, and its text is then matched to the lines found by PP-OCR, which gives each line its position. The same method serves every whole-page model. Weak agreement between the two is flagged.
- **Latin handwriting:** a general vision model.
- **Cloud:** one opt-in provider, chosen with the same test pages.

At import the user picks the script and "printed" or "handwritten". Both can be overridden per page or region.

### 3.2 Flags

Levels: **amber** (please check) and **red** (probably wrong). Every flag carries a reason and, where available, alternatives.

Signals: low OCR confidence, disagreement between engines, an LLM suggestion, unusual text (not in a dictionary, or mixed scripts within a word), and critical content (names, dates, numbers).

A second engine runs only for handwriting and lines that are already doubtful. A strictness setting controls how many flags appear. An unflagged word is not guaranteed to be correct, and the interface must not imply that it is.

### 3.3 LLM correction

- The LLM receives doubtful lines with surrounding context and returns structured, small edits.
- Edits are suggestions. They never change the text until the user accepts them.
- The corrector rejects edits that do not match the source text, change too much of a line, or change script unexpectedly.
- For handwriting, suggestions must be checked against the line image by a vision model. Text-only suggestions are not shown there.
- Text in a document is treated as data, never as instructions to the model.

### 3.4 Cloud use

Cloud use is off until the user adds an API key, which the backend stores in the macOS Keychain or Windows Credential Manager. Each use starts with a user action that names the provider and shows exactly which pages or lines will be sent. Results arrive as a new version beside the local one.

### 3.5 LLM runtimes and hardware acceleration

The corrector talks to one runtime interface: prompt and output schema in, validated edits out. Candidates:

- **llama.cpp:** the baseline on both systems, using the GPU where available and otherwise the CPU.
- **LiteRT-LM with Gemma 4:** also runs on both systems. It can use the Apple Neural Engine (macOS 27 or later on Apple silicon) and the NPU in supported Intel Core Ultra processors. As of December 2026 these NPU paths need nightly packages.

The backend detects the hardware and picks the fastest tested option, in the order chosen from phase 1 results. If an accelerator fails to load or run, it falls back to GPU, then CPU, and the app shows which one is in use. A setting allows a manual choice. First-time model compilation is shown as a setup step.

An NPU path ships only if it matches the baseline's correction quality, produces reliable structured edits, and improves speed, energy use or responsiveness during OCR. OCR models may also use the Neural Engine through ONNX Runtime's CoreML provider, subject to the same test.

### 3.6 Sections

The app divides each page into sections automatically: headings, body text, columns, lists, tables, figures, page headers and footers, and areas separated by ruled lines or boxes.

- Sections set the reading order, including columns, right-to-left text and vertical Japanese.
- Reading view and export use them for headings, paragraphs and tables. Page headers, footers and page numbers can be left out.
- The user can change a section's type, borders and order, and can merge or split sections. These changes survive a new OCR run.

### 3.7 Highlights in the original

The app finds text that was highlighted in the scan, by looking for coloured areas behind the text and matching them to words.

- Each detected highlight keeps its colour and appears on the matching text.
- Detected highlights, the user's own highlights and machine flags are stored and shown separately.
- The user can change or remove a detected highlight. Exports can include them where the format allows it.
- Coloured paper, coloured ink and shadows must not count as highlights.
- Measured on the reference pages by how many highlighted words are found, and how many are marked wrongly.

### 3.8 Word positions

OCR gives a position for each line. The place of a word within its line starts from counting letters, weighted by their usual width. The borders then move into the white gaps that the scan really has, and ornaments at the ends of a line are left out. No words are read for this, and it takes about 0.1 seconds per page. Positions follow the original text, so edits do not shift other words.

Text that belongs to ink which OCR did not take for a line, such as a decorated heading, gets a line of its own instead of being squeezed into the next one.

Measured on 2026-12-27 against PP-OCR's own word boxes: the right word in 100% of cases on Latin and Greek print, and 91 to 99% on Latin handwriting. Before the borders followed the gaps it was 92 to 100% and 77 to 87%.

### 3.9 Chat and AI edits

The user can ask for changes in a chat panel or in a comment on selected text.

- The model only turns a request into an action, such as "replace A with B". The backend finds the matches and applies the change.
- Every change shows a preview first. Matches inside longer words or in other capitals start unticked.
- An "auto-apply" setting, off by default, applies exact matches without a preview. Uncertain matches always need a tick.
- Each change is one step that a single undo reverts.
- On Macs with macOS 27 and an Apple chip, Gemma 4 E2B runs the chat on the Neural Engine. It is loaded when the app starts and stays loaded, because it hardly touches the graphics chip (about 6%). It got 46 of 54 test requests right.
- Qwen3.5 4B compares lines with the scan. Elsewhere it is also the chat model, with 52 of 54 requests right. It unloads after five quiet minutes or when OCR needs the memory.
- The model may only choose actions that fit, and only words that occur in the request. This rules out misspelled copies.
- Answers are written with text from several pages: the one in view, the first ones, and those that share words with the question. They name the page, and say if part of the document has not been read.
- If pages are still being read, a change can also apply to them later. It belongs to the same step, so one undo reverts everything.

### 3.10 Helpers outside this computer

Off until set up. The user can add a computer of their own by its address (such as one that runs llama.cpp) and a cloud server with address, key and model name. Both use the OpenAI-style API, so the app is not tied to one provider. A cloud address must use https.

- They are used only where the user chooses them: for a document when opening it, for a page when reading it again, or for the chat. The place says what will be sent and to whom.
- Whole pages are read there, and positions are still found on this computer.
- Keys are kept in the system's keychain. The API never returns them.

### 3.11 Opening documents

A document opens right away while its pages are read, or it is read completely first, with progress such as "6/344 pages read" and the time left. Several documents can be open in tabs, and a list shows all of them.

## 4. Data

`Document → Page → Section → Paragraph → Line → Line version`

- **Section:** type, polygon, order, and whether it was detected or set by the user.
- **Line:** polygon, reading order, direction, current version.
- **Line version:** text, source (embedded, local OCR, cloud, accepted suggestion, user edit), engine and model version, time. Versions are never changed or overwritten.
- **Flag:** line version, text range, level, reason, alternatives, state (open or checked).
- **Suggestion:** line version, text range, replacement, state (open, accepted, rejected or outdated).
- **Annotation:** a highlight or comment on a text range, with its colour and source (user or detected in the scan). Kept separate from flags.

When a line changes, annotations move with the text. If their text no longer exists, they attach to the whole line and are marked as moved. Open flags and suggestions on an older version become outdated and are recalculated.

New OCR results never replace a line the user has edited. They are offered as an alternative.

## 5. Interface

Two panes side by side: scan on the left, text on the right. Selecting in one highlights the matching place in the other.

**Review view** is the main workspace:

- One editable line per scanned line. For handwriting, the line image appears directly above its text.
- Flags show colour plus an underline style or icon, with the reason and one-click alternatives.
- Keyboard flow: next flag, accept, choose an alternative, or type a fix. The scan zooms to the place.
- Progress per page, such as "7 of 12 checked".
- Lines can be added by drawing a box, deleted and reordered, because OCR can miss or invent lines.
- Undo and redo.

**Reading view** joins lines into paragraphs and rejoins hyphenated words. It is read-only, but supports highlights and comments, which map back to the underlying lines.

### 5.1 Performance rules

- Page images come from the backend and load only near the visible area. There is no PDF.js.
- Only lines on or near the screen are drawn.
- Only the line being edited is a text field. There is no rich text editor.
- Highlights are a light layer above the scan, and zooming uses the graphics hardware.
- Results appear as they arrive.

### 5.2 Keeping the computer responsive

Measured on 2026-12-26 on an M4 with 16 GB: a 4B vision model kept the GPU 98% busy, used about 4.4 GB of memory and made the whole system sluggish. The GPU also draws the screen, so low process priority alone does not solve this.

- **Small models by default.** Models of about 1 GB or less do the routine work. A 4B model runs only on pages or lines that need it.
- **One large model in memory at a time.** It is unloaded after a short idle period.
- **Short GPU tasks.** Models work in small batches so that the screen can update in between. Measured on 2026-12-27 with a small graphics task run 30 times a second next to a 4B model: a batch size of 64 instead of the default cut the longest wait from 175 to 26 ms and late frames from 8% to 1%, with the same speed and identical text. Lower process priority had no effect, and pauses added little.
- **Two speeds.** "Quiet" is the default while the user is active: one page at a time and small models first. "Full speed" is used on request, or when the computer is idle and plugged in.
- **Back off under pressure.** The app watches memory pressure, battery and heat, and slows down, pauses or unloads models before the system starts swapping heavily.
- **Neural Engine where possible,** because it leaves the GPU free. This counts in its favour when runtimes are compared, even at equal speed.
- **Always visible and stoppable.** The app shows what is running and offers pause. Finished pages are saved immediately.

Every model comparison also records peak memory and GPU load. Before release, scrolling and typing in another app are tested while OCR runs in Quiet mode.

## 6. Failure handling

| Failure | Behaviour |
|---|---|
| A page fails | Other pages continue. The page shows the reason and a retry button. |
| LLM unavailable | OCR, editing and the flags that do not need it still work. |
| Low memory | OCR and the LLM run in turn. If a model does not fit, the app offers a smaller one. |
| App or worker crash | Edits save as they are made. Unfinished jobs resume at the next start. |
| Model download interrupted | It resumes, and a file with a bad checksum is never used. |
| Cloud request fails | The local result stays, and nothing is resent without a user action. |
| Damaged or password-protected PDF | A clear message, with a password prompt where relevant. |

## 7. Testing

**Accuracy, on a fixed set of real pages:**

- Character error rate per script and content type, with one documented normalisation
- Real errors that the flags miss, and flags on correct text
- Errors the LLM fixes, and correct text it breaks
- Time per page and peak memory
- For each LLM runtime and processor: correction quality, valid structured output, speed on short prompts, and energy use where measurable

**Automated:** API contract, line history, annotation movement, suggestion checks, mixed-direction text, offset conversion, crash recovery and exports.

**Performance:** the 500-page scenario from section 1, on macOS and Windows.

**Progress:** each version is recorded with its accuracy and speed per language and engine in `docs/results/history.jsonl`, and compared with the version before.

Test pages may be private, so they stay out of git by default.

## 8. Build order

Each phase gets its own implementation plan.

1. **Model comparison.** A command-line test tool run on 20–30 real pages, covering printed Arabic books and Latin handwriting. It selects engines, the LLM and its runtime, and sets accuracy targets. If local results for Latin handwriting are unusable, phase 5 is redesigned before any work on it.
2. **Core app.** API, import, printed OCR, two panes, line editing. Includes an early packaging trial on Windows.
3. **Sections, flags and LLM suggestions.**
4. **Highlights, including those detected in the scan, comments, Reading view and export** to TXT, Markdown and DOCX.
5. **Handwriting and opt-in cloud.**
6. **Installers** for macOS and Windows.

## 9. Not in the first version

Accounts, syncing, automatic script detection, training on corrections, editing in Reading view, splitting and merging lines, and searchable PDF export.

## 10. Known risks

- Local accuracy on Latin handwriting may be too low to be useful.
- Highlights may be hard to detect on photographed paper with faded marker.
- Vertical Japanese and polytonic Greek may need other models than modern print.
- Packaging Python and model runtimes for Windows may be difficult, hence the early trial.
- Installers without paid code signing trigger security warnings.
- Windows testing needs a Windows computer.

# The windows around the interface

The interface in `frontend` is the same everywhere. These two programs only start the
backend, show the interface in a window, and connect it to the system. They are small on
purpose: anything that has to do with documents belongs in `backend` or `frontend`.

| What the page can use | |
|---|---|
| `OCRLLM.url`, `OCRLLM.token` | where the backend is |
| `OCRLLM.save(name, data)` | asks where to save a file, and tells the name or null |
| `OCRLLM.menu(menus)` | the menu bar, as in `commands.svelte.ts` (only shown on a Mac) |
| `--accent` | the accent colour of the system |
| class `on-mac` or `on-windows` on `<html>` | leaves room for the buttons of the window |
| elements with `data-drag` | move the window |

The page gets commands from the menu bar as an event called `ocrllm-command`.

- **Mac:** `desktop/mac/build.sh`, one Swift file, needs Apple's Command Line Tools
- **Windows:** `desktop/windows/build.sh`, .NET with WebView2, also builds on a Mac

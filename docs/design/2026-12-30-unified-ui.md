# One interface for Mac and Windows

Branch `unified-ui`, 2026-12-30. It follows the ideas of Apple's
[Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines),
not the look of macOS: content first, few controls, clear hierarchy, plain words. The same
interface runs in both windows and in a browser. The versions that imitate a system stay on
`apple-ui`, `mac-app` and `windows-app`.

A change can be asked for by its number, such as "U3: keep it at the top".

| | Decision | Why | Alternatives |
|---|---|---|---|
| U1 | Scan and text are two sheets on a calm desk. Only documents are bright | The eye goes to the text, not to frames | panes from edge to edge |
| U2 | One slim bar at the top: files, tabs, undo, panels, more | Saves height, which the pages need | a second row with labels |
| U3 | Everything about *how* a document is shown is in one strip at the bottom | One place to learn, close to the pages | in each pane; at the top |
| U4 | Marked words are checked in that strip, with the word **enlarged from the scan** | Comparing needs no search on the page | next to the word, where it covers others |
| U5 | Files are a shelf with covers | A cover is recognised faster than a file name | a table, better for hundreds of files |
| U6 | Lines are set plainly, the full text like a book | Lines are for comparing, the full text is for reading | one typeface for both |
| U7 | Find, highlights and chat share one drawer | They are used one at a time | windows that float |
| U8 | The accent colour of the system is used for the main button, the current page and the pointer | It is the user's choice | a colour of the app's own |
| U9 | Nothing is blurred or see-through | The graphics chip is needed for reading | glass, as in macOS |
| U10 | Symbols and menus are drawn by the app | They look the same everywhere | those of each system |

In a narrow window, the page strip, the percentages and the text size give way first. All of
them stay in the menus and on the keyboard.

## Functions

Checked by using each one in Safari's engine and comparing with the backend.

- **Files:** open by button, by dropping, from the Finder; language, quality, reader,
  password, read first; search, sort, tabs, read failed or all pages again, delete
- **Reading:** progress, pause, gently, time left, open early; a single page again in four ways
- **Scan:** zoom by button, keyboard, pinch and Ctrl+wheel; pointer linked with the text
- **Text:** lines and full text, size, typing with Return and Escape, what was read
  originally, printed page numbers, kinds of sections, tables
- **Marked words:** how many, next, previous, confirm, correct, fix all, skip
- **Selected text:** seven colours, notes, check against the scan, ask
- **Panels:** find and replace with uncertain matches; highlights by colour and origin; chat
  with previews, ticks, own server or cloud
- **Everything else:** undo and redo, export in four formats, backups, settings

Not tested: VoiceOver, and the Windows window, which has only been compiled so far.

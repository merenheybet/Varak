# Varak for Windows

Windows 10 or 11, 64 bit.

1. Unpack `Varak-windows.zip`, for example to `C:\Varak`. The path should not need
   administrator rights.
2. Install Python if it is missing: `winget install Python.Python.3.13`
3. For Arabic, handwriting and the chat: `winget install ggml.llamacpp`
4. In the unpacked folder: `powershell -ExecutionPolicy Bypass -File setup.ps1`
5. Start Varak with the icon on the desktop.

The program is not signed, so Windows warns at the first start: *More info*, *Run anyway*.
Models are downloaded when they are needed for the first time.

If something goes wrong, `%LOCALAPPDATA%\Varak` has two files that tell what happened:
`app.log` from the window and `backend.log` from the backend.

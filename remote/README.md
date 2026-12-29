# The models on another computer

`ocr_server.py` lets a computer with a graphics card do the heavy reading for the app. It
replaces `llama-server` where that cannot be installed: it is one Python file, and all it
needs goes into an environment.

## Set it up

Copy this folder to the other computer. It needs Python 3.11 to 3.13 and up to 20 GB of
free space: about 11 GB for the models, the rest for PyTorch.

```bash
python3 -m venv env
env/bin/pip install -r requirements.txt
env/bin/python ocr_server.py
```

It prints an address and a key. Enter both in the app under **Settings**, "Your own
computer", and press **Save and test**. The field for the model can stay empty.

The key is a new one at every start. To keep one, choose a long one yourself:
`--key SOMETHING-LONG`.

## If the app cannot reach it

A firewall often blocks the port. If you can log in with SSH, no open port is needed, and
the pages travel encrypted:

```bash
env/bin/python ocr_server.py --host 127.0.0.1        # on the other computer
ssh -N -L 8080:127.0.0.1:8080 NAME@OTHER-COMPUTER    # on this one
```

The address in the app is then `http://127.0.0.1:8080`. Without SSH, pages and key are
sent unencrypted, so use that only in a network you trust.

## Which models it uses

| Graphics memory | For everything but Arabic | For Arabic |
|---|---|---|
| more than 13 GB | Qwen3.5 4B | Nuqta 0.8B |
| 6 to 13 GB | Qwen3.5 4B, packed into 4 bits | Nuqta 0.8B |
| less | Qwen3.5 2B, packed into 4 bits | Nuqta 0.8B |

Other choices: `--general Qwen/Qwen3.5-2B` for a smaller model, `--no-arabic` to leave out
Nuqta, `--folder PATH` to keep the models somewhere else, `--port NUMBER`.

For every page, the script prints how long it took to take in the picture and to write the
text. The package `flash-linear-attention` mainly speeds up the first part, so on a page
with much text it makes little difference.

With a graphics card, the script reads up to 4 pages in the same steps, and the app sends
the next ones meanwhile. A single page is not faster, but a book is. If memory runs short,
the script goes on with smaller groups by itself. `--pages-at-once NUMBER` changes it.

Without a graphics card it works too, but a page can take many minutes.

## What was tested

On a Mac, with the app connected to it: two Arabic pages came out as accurate as with
`llama-server` (3.1 and 1.1 % errors), and chat, streaming and the key work. Three
pages read together gave the same text as one by one, except for one letter. **Not tested:**
NVIDIA cards, 4 bits and the faster package, for lack of such a computer.

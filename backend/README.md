# Backend

The local API of Varak. Any frontend can use it: `openapi.json` is the contract.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest -q
VARAK_TOKEN=dev .venv/bin/python -m varak
```

Every request needs the header `Authorization: Bearer <token>`. After changing the
API, renew the contract:

```bash
.venv/bin/python -m varak --openapi > openapi.json
```

"""Helpers outside this computer: an own server, or one in the cloud. Off until set up.

Keys are kept in the keychain of the system, never in a file and never sent back to
the interface.
"""

import json
from pathlib import Path
from urllib.parse import urlsplit

import keyring

SERVICE = "Varak"
# Keys that were saved before the app got its name.
OLD_SERVICE = "OCRLLM"
EMPTY = {"server": {"url": "", "model": ""}, "cloud": {"url": "", "model": ""}}


class Keychain:
    def get(self, name: str) -> str | None:
        for service in (SERVICE, OLD_SERVICE):
            if key := keyring.get_password(service, name):
                return key
        return None

    def set(self, name: str, key: str) -> None:
        keyring.set_password(SERVICE, name, key)

    def delete(self, name: str) -> None:
        for service in (SERVICE, OLD_SERVICE):
            if keyring.get_password(service, name) is not None:
                keyring.delete_password(service, name)


class Settings:
    def __init__(self, file: Path, keys=None):
        self._file = file
        self._keys = keys or Keychain()

    def _load(self) -> dict:
        saved = json.loads(self._file.read_text("utf-8")) if self._file.exists() else {}
        return {name: values | saved.get(name, {}) for name, values in EMPTY.items()}

    def public(self) -> dict:
        """What the interface may know."""
        values = self._load()
        for name in values:
            values[name]["has_key"] = bool(self._keys.get(name))
            values[name]["ready"] = bool(values[name]["url"])
        return values

    def update(self, name: str, changes: dict, key: str | None) -> None:
        """key None leaves the key as it is, an empty one removes it."""
        if changes.get("url"):
            changes["url"] = clean_url(changes["url"], "https" if name == "cloud" else "http")
            if name == "cloud" and not changes["url"].startswith("https://"):
                raise ValueError("A cloud server needs an address with https")
        values = self._load()
        values[name] |= changes
        self._file.write_text(json.dumps(values, indent=1), "utf-8")
        if key:
            self._keys.set(name, key.strip())
        elif key == "":
            self._keys.delete(name)

    def private(self, name: str) -> dict:
        """Everything needed to connect."""
        return self._load()[name] | {"kind": name, "key": self._keys.get(name) or ""}


def clean_url(text: str, usual: str = "http") -> str:
    """Accepts "192.168.0.12:8080" as well as a full address."""
    text = text.strip().rstrip("/")
    if "://" not in text:
        text = f"{usual}://{text}"
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("This is not a valid address")
    return text.removesuffix("/v1")

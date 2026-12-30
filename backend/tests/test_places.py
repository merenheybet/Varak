from varak import places
from varak.settings import Keychain


def test_documents_from_before_the_new_name_stay_in_use(tmp_path, monkeypatch):
    monkeypatch.delenv("VARAK_DATA", raising=False)
    monkeypatch.setattr(places, "user_data_dir", lambda name, **_: str(tmp_path / name))
    assert places.data_folder() == tmp_path / "Varak"
    assert places.library(tmp_path / "Varak").name == "varak.db"
    (tmp_path / "OCRLLM").mkdir()
    (tmp_path / "OCRLLM/ocrllm.db").touch()
    assert places.data_folder() == tmp_path / "OCRLLM"
    assert places.library(tmp_path / "OCRLLM").name == "ocrllm.db"
    monkeypatch.setenv("VARAK_DATA", str(tmp_path / "own"))
    assert places.data_folder() == tmp_path / "own"


def test_saved_keys_are_still_found(monkeypatch):
    saved = {("OCRLLM", "server"): "old"}
    ring = "varak.settings.keyring"
    monkeypatch.setattr(f"{ring}.get_password", lambda *x: saved.get(x))
    monkeypatch.setattr(f"{ring}.set_password", lambda a, b, key: saved.update({(a, b): key}))
    monkeypatch.setattr(f"{ring}.delete_password", lambda *x: saved.pop(x))
    keys = Keychain()
    assert keys.get("server") == "old"
    keys.set("server", "new")
    assert keys.get("server") == "new"
    keys.delete("server")
    assert keys.get("server") is None

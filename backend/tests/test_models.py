from ocrllm.ocr import models


def test_forget_deletes_only_this_models_files(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    repo = tmp_path / "models--org--repo"
    (repo / "blobs").mkdir(parents=True)
    snapshot = repo / "snapshots" / "abc"
    snapshot.mkdir(parents=True)
    for name in ("mine", "other"):
        (repo / "blobs" / name).write_bytes(b"12345")
        (snapshot / name).symlink_to(repo / "blobs" / name)

    model = models.Model("org/repo", "mine")
    assert model.forget() == 5
    assert model.forget() == 0
    assert [p.name for p in (repo / "blobs").iterdir()] == ["other"]
    assert [p.name for p in snapshot.iterdir()] == ["other"]

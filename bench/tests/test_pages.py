import pytest
from PIL import Image

from ocrbench.pages import load_image, load_manifest
from ocrllm.ocr.images import MAX_SIDE, fit_megapixels


def write_manifest(folder, language="en", copies=1):
    Image.new("RGB", (40, 20), "white").save(folder / "a.pdf")
    entry = f'[[page]]\nid = "a"\nfile = "a.pdf"\nlanguage = "{language}"\nkind = "print"\n'
    path = folder / "manifest.toml"
    path.write_text(entry * copies, "utf-8")
    return path


def test_loads_page_and_renders_pdf_at_300_dpi(tmp_path):
    [page] = load_manifest(write_manifest(tmp_path))
    assert page.truth_text() is None
    width, height = load_image(page).size
    assert abs(width - 40 * 300 / 72) <= 1 and abs(height - 20 * 300 / 72) <= 1


def test_huge_pages_are_limited(tmp_path):
    path = write_manifest(tmp_path)
    Image.new("RGB", (1000, 2400), "white").save(tmp_path / "a.pdf")
    [page] = load_manifest(path)
    assert page.script == "latin"
    assert abs(max(load_image(page).size) - MAX_SIDE) <= 1


def test_reads_truth(tmp_path):
    [page] = load_manifest(write_manifest(tmp_path))
    page.truth.parent.mkdir()
    page.truth.write_text("hello\n", "utf-8")
    assert page.truth_text() == "hello"


@pytest.mark.parametrize("options", [{"language": "klingon"}, {"copies": 2}])
def test_rejects_bad_manifest(tmp_path, options):
    with pytest.raises(ValueError):
        load_manifest(write_manifest(tmp_path, **options))


def test_fit_megapixels():
    width, height = fit_megapixels(Image.new("RGB", (600, 800)), 2.4).size
    assert width * height == pytest.approx(2_400_000, rel=0.01)

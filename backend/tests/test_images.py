import subprocess
import sys

from PIL import Image

# In a process of its own, because a crash would end the tests.
CODE = """
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ocrllm.ocr.images import load_page, page_aspects

file = Path(sys.argv[1])
with ThreadPoolExecutor(8) as pool:
    pages = list(pool.map(lambda i: load_page(file, i % 4 + 1).size, range(120)))
    list(pool.map(lambda i: page_aspects(file), range(60)))
assert len(set(pages)) == 1
print("fine")
"""


def test_many_pages_can_be_drawn_at_once(tmp_path):
    pages = [Image.effect_noise((600, 800), 60).convert("RGB") for _ in range(4)]
    pages[0].save(tmp_path / "a.pdf", save_all=True, append_images=pages[1:])
    run = subprocess.run(
        [sys.executable, "-c", CODE, str(tmp_path / "a.pdf")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert run.stdout.strip() == "fine", f"{run.returncode} {run.stderr[-300:]}"

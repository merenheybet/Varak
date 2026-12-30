import os
import socket
import subprocess
import sys
import time

import httpx


def test_backend_ends_with_its_parent(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    command = [sys.executable, "-m", "ocrllm", "--port", str(port), "--with-parent"]
    process = subprocess.Popen(
        [*command, "--data", str(tmp_path)],
        stdin=subprocess.PIPE,
        env=os.environ | {"OCRLLM_TOKEN": "t"},
    )
    try:
        for _ in range(100):
            try:
                url = f"http://127.0.0.1:{port}/api/v1/queue"
                answer = httpx.get(url, headers={"Authorization": "Bearer t"})
                break
            except httpx.TransportError:
                time.sleep(0.1)
        assert answer.json() == {"paused": False, "reason": None, "gentle": False}
        process.stdin.close()
        assert process.wait(10) == 0
    finally:
        process.kill()

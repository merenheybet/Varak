"""Starts the backend: python -m ocrllm"""

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

import uvicorn
from platformdirs import user_data_dir

from ocrllm.api import create_app


class Server(uvicorn.Server):
    """Ends open event streams first, or they would hold up the shutdown."""

    def handle_exit(self, sig, frame):
        self.config.app.state.events.close()
        super().handle_exit(sig, frame)


def main() -> None:
    parser = argparse.ArgumentParser(prog="ocrllm")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--data", type=Path, default=Path(user_data_dir("OCRLLM", appauthor=False))
    )
    parser.add_argument(
        "--openapi", action="store_true", help="print the API contract and stop"
    )
    args = parser.parse_args()
    # The token arrives in the environment, because other users of this computer
    # can see command lines.
    token = os.environ.get("OCRLLM_TOKEN") or secrets.token_urlsafe(32)
    if args.openapi:
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            contract = create_app(Path(folder), token, read=lambda task: []).openapi()
        json.dump(contract, sys.stdout, indent=1, ensure_ascii=False)
        print()
        return
    if not os.environ.get("OCRLLM_TOKEN"):
        print(f"token: {token}", flush=True)
    app = create_app(args.data, token)
    Server(
        uvicorn.Config(app, host="127.0.0.1", port=args.port, access_log=False)
    ).run()


if __name__ == "__main__":
    main()

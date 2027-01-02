"""Download the two local models from the npm registry and verify them. Standard library only.

python scripts/fetch_models.py [--dest models]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import NamedTuple

MAX_BYTES = 200 * 1024 * 1024
NOTE = """{title}
Source: {url}
Licence: Apache-2.0, as declared by that npm package (a third-party republication).
Licence text: https://www.apache.org/licenses/LICENSE-2.0
The files match the SHA-256 hashes pinned in this repository. They were not checked against Hugging Face.
"""


class Model(NamedTuple):
    name: str
    title: str
    url: str
    files: dict[str, tuple[str, str]]  # file name -> (path inside the tarball, SHA-256)


_EMBED = "package/payload/Xenova/all-MiniLM-L6-v2/"
_JUDGE = "package/models/Xenova/ms-marco-MiniLM-L-6-v2/"
MODELS = {
    "minilm": Model(
        "all-MiniLM-L6-v2",
        "all-MiniLM-L6-v2, int8-quantised ONNX (Xenova export), with its tokenizer.",
        "https://registry.npmjs.org/context-fern-model/-/context-fern-model-1.0.0.tgz",
        {
            "model_quantized.onnx": (
                _EMBED + "onnx/model_quantized.onnx",
                "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
            ),
            "tokenizer.json": (_EMBED + "tokenizer.json", "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0"),
        },
    ),
    "reranker": Model(
        "ms-marco-MiniLM-L-6-v2",
        "ms-marco-MiniLM-L-6-v2, ONNX (Xenova export), with its tokenizer. Trained on MS MARCO, whose own terms are for research.",
        "https://registry.npmjs.org/kontexta-reranker-model/-/kontexta-reranker-model-1.1.0.tgz",
        {
            "model.onnx": (_JUDGE + "onnx/model.onnx", "c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870"),
            "tokenizer.json": (_JUDGE + "tokenizer.json", "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"),
        },
    ),
}


def fetch(model: Model, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    # Work beside the destination so that the final rename is atomic.
    with tempfile.TemporaryDirectory(dir=dest, prefix=".fetch-") as work:
        archive = Path(work) / "package.tgz"
        with urllib.request.urlopen(model.url, timeout=120) as response, archive.open("wb") as out:  # noqa: S310 (fixed https URL)
            if not response.geturl().startswith("https://"):
                raise RuntimeError("refusing a non-HTTPS redirect")
            total = 0
            while block := response.read(1 << 20):
                total += len(block)
                if total > MAX_BYTES:
                    raise RuntimeError("download is larger than expected")
                out.write(block)
        # Members are looked up by exact name and copied to names chosen here, so tar paths never reach the filesystem.
        with tarfile.open(archive, "r:gz") as tar:
            for filename, (member_name, expected) in model.files.items():
                member = tar.getmember(member_name)
                if not member.isfile() or member.size > MAX_BYTES:
                    raise RuntimeError(f"unexpected archive entry for {filename}")
                staged = Path(work) / filename
                with tar.extractfile(member) as source, staged.open("wb") as out:
                    shutil.copyfileobj(source, out)
                if hashlib.sha256(staged.read_bytes()).hexdigest() != expected:
                    raise RuntimeError(f"SHA-256 mismatch for {filename}")
        for filename in model.files:  # only after every file has been verified
            os.replace(Path(work) / filename, dest / filename)
    (dest / "LICENSE-NOTE.txt").write_text(NOTE.format(title=model.title, url=model.url), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=Path(__file__).resolve().parents[1] / "models")
    dest = parser.parse_args().dest
    for folder, model in MODELS.items():
        try:
            fetch(model, dest / folder)
        except (OSError, KeyError, RuntimeError, tarfile.TarError) as error:
            print(f"fetching {model.name} failed: {error}", file=sys.stderr)
            return 1
        print(f"verified {model.name} in {dest / folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

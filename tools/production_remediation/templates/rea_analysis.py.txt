"""Read real artifact bytes; do not invent disassembly or readiness findings."""
import hashlib
from pathlib import Path


class REAInspector:
    @staticmethod
    def inspect_binary(target_path: str) -> dict:
        path = Path(target_path)
        if not path.is_file():
            raise FileNotFoundError(target_path)
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
                size += len(block)
        return {
            "target": str(path),
            "sha256": digest.hexdigest(),
            "size_bytes": size,
            "disassembly_verdict": "NOT_PERFORMED",
            "production_ready": False,
        }

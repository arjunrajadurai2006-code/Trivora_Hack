"""Private local/cloud storage management for AutoScientist experimental checkpoints."""

from __future__ import annotations

import shutil
import tarfile
from pathlib import Path

from configuration.settings import Settings, get_settings


class ModelCheckpointStorage:
    """Stores experimental AutoScientist checkpoints outside PostgreSQL."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.base_dir = self.settings.resolved_model_cache_dir / "checkpoints"
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def get_archive_path(self, run_id: str) -> Path:
        safe_id = "".join(ch for ch in run_id if ch.isalnum() or ch in ("-", "_"))
        return self.base_dir / f"{safe_id}.tgz"

    def extract_checkpoint(self, archive_path: Path, run_id: str) -> Path:
        """Safely extract a downloaded AutoScientist .tgz checkpoint archive."""
        safe_id = "".join(ch for ch in run_id if ch.isalnum() or ch in ("-", "_"))
        target_dir = self.base_dir / safe_id
        if target_dir.exists():
            shutil.rmtree(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        with tarfile.open(archive_path, "r:gz") as tar:
            resolved_target = target_dir.resolve()
            for member in tar.getmembers():
                member_path = (target_dir / member.name).resolve()
                if not str(member_path).startswith(str(resolved_target)):
                    raise ValueError(f"Unsafe path traversal in checkpoint archive: {member.name}")
            tar.extractall(path=target_dir, filter="data")

        return target_dir

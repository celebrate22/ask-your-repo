"""Read application settings from environment variables."""

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Runtime settings; database credentials are hidden from repr output."""

    database_url: str = field(repr=False)
    allowed_repository_root: Path | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        """Read and validate database and allowed-repository settings."""
        database_url = os.environ.get("DATABASE_URL")
        if database_url is None or not database_url.strip():
            raise ValueError("DATABASE_URL must be set to a non-empty database URL")

        repository_root = os.environ.get("ALLOWED_REPOSITORY_ROOT")
        if repository_root is None or not repository_root.strip():
            raise ValueError(
                "ALLOWED_REPOSITORY_ROOT must be set to a repository directory"
            )
        root_path = Path(repository_root.strip()).expanduser().resolve()
        if not root_path.is_dir():
            raise ValueError(
                f"ALLOWED_REPOSITORY_ROOT is not an existing directory: {root_path}"
            )

        return cls(
            database_url=database_url.strip(),
            allowed_repository_root=root_path,
        )

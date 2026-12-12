import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Config:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("STUDIO_DATA_DIR") or ".studio-data").resolve())
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))
    public_base_url: str = field(
        default_factory=lambda: os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:5173").rstrip("/")
    )
    encryption_key: str | None = field(default_factory=lambda: os.getenv("STUDIO_ENCRYPTION_KEY"))
    environment_workspace: str = field(default_factory=lambda: os.getenv("STUDIO_PROVIDER_WORKSPACE", ""))
    lease_seconds: int = 180
    permit_http: bool = field(default_factory=lambda: os.getenv("STUDIO_LOCAL_HTTP") == "1")

    @property
    def dsn(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'studio.db').as_posix()}"

    @property
    def secure_cookie(self) -> bool:
        if self.public_base_url.startswith("https://"):
            return True
        if self.permit_http and self.public_base_url.startswith(("http://127.0.0.1:", "http://localhost:")):
            return False
        raise RuntimeError("Use HTTPS or explicitly enable local HTTP on a loopback address.")

"""Everything that differs between a laptop and the cloud comes from the environment."""
from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field


def _list(name: str, default: str) -> list[str]:
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    # One PostgreSQL per shard. Each may have a read-only copy that answers the heavy reads.
    databases: list[str] = field(default_factory=lambda: _list("DATABASE_URLS", "postgresql://sherlost:sherlost@localhost:5432/sherlost"))
    replicas: list[str] = field(default_factory=lambda: _list("DATABASE_REPLICA_URLS", ""))
    redis: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    vectors: str = field(default_factory=lambda: os.getenv("QDRANT_URL", "http://localhost:6333"))
    vectors_key: str = field(default_factory=lambda: os.getenv("QDRANT_API_KEY", ""))
    s3_url: str = field(default_factory=lambda: os.getenv("S3_ENDPOINT", ""))
    s3_bucket: str = field(default_factory=lambda: os.getenv("S3_BUCKET", "sherlost"))
    eyes: str = field(default_factory=lambda: os.getenv("EYES_URL", "http://localhost:9000"))
    models: str = field(default_factory=lambda: os.getenv("MODELS_DIR", "models"))
    threads: int = field(default_factory=lambda: int(os.getenv("VISION_THREADS", "2")))
    secret: str = field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    demo: bool = field(default_factory=lambda: _flag("DEMO", "0"))
    url: str = field(default_factory=lambda: os.getenv("PUBLIC_URL", "http://localhost:8080").rstrip("/"))  # how people reach the app
    # smtp://name:password@host:587, or smtps:// for port 465. Without it, or with "off", no mail is sent and nobody has to confirm an address.
    mail: str = field(default_factory=lambda: os.getenv("MAIL_URL", "").removeprefix("off"))
    mail_from: str = field(default_factory=lambda: os.getenv("MAIL_FROM", "Sherlost <hello@sherlost.example>"))
    mailbox: str = field(default_factory=lambda: os.getenv("MAILBOX_URL", ""))  # the test mailbox on a laptop
    contact: str = field(default_factory=lambda: os.getenv("CONTACT", ""))  # the address on the privacy page for questions
    google_id: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_ID", ""))
    google_secret: str = field(default_factory=lambda: os.getenv("GOOGLE_CLIENT_SECRET", ""))
    # Any other provider that speaks OpenID Connect, such as the sign-in of a university.
    sso_name: str = field(default_factory=lambda: os.getenv("SSO_NAME", ""))
    sso_issuer: str = field(default_factory=lambda: os.getenv("SSO_ISSUER", "").rstrip("/"))
    sso_id: str = field(default_factory=lambda: os.getenv("SSO_CLIENT_ID", ""))
    sso_secret: str = field(default_factory=lambda: os.getenv("SSO_CLIENT_SECRET", ""))
    max_upload: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "15")) * 1024 * 1024)
    max_queue: int = field(default_factory=lambda: int(os.getenv("MAX_QUEUE", "5000")))
    copy: str = field(default_factory=socket.gethostname)

    @property
    def borrowed(self) -> bool:
        """The address comes from share.sh, and it is another one tomorrow."""
        return self.url.endswith(".trycloudflare.com")

    @property
    def test_mailbox(self) -> str:
        """Where to read the mails of a laptop. Empty as soon as mail goes to a real server."""
        return self.mailbox if ":1025" in self.mail else ""

    def __post_init__(self):
        if len(self.secret) < 32:
            raise SystemExit("SECRET_KEY is missing or shorter than 32 characters. Create one with: openssl rand -hex 32")
        if self.replicas and len(self.replicas) != len(self.databases):
            raise SystemExit("DATABASE_REPLICA_URLS needs one address for each address in DATABASE_URLS, in the same order.")

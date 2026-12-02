import os
from pathlib import Path
from typing import Literal
from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_PROJECT_ROOT / ".env")

TransportType = Literal["stdio", "sse", "streamable-http"]
_VALID_TRANSPORTS = {"stdio", "sse", "streamable-http"}


class Settings:
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    DEBUG: bool = os.getenv("DEBUG", "false").lower() == "true"
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    HOST: str = os.getenv("HOST", "127.0.0.1")
    PORT: int = int(os.getenv("PORT", "8000"))
    MCP_TRANSPORT: TransportType = os.getenv("MCP_TRANSPORT", "stdio")  # type: ignore[assignment]

    def validate(self) -> None:
        if not self.DATABASE_URL:
            raise RuntimeError("DATABASE_URL is not set in .env")
        if self.MCP_TRANSPORT not in _VALID_TRANSPORTS:
            raise RuntimeError(
                f"Invalid MCP_TRANSPORT={self.MCP_TRANSPORT!r}; "
                f"expected one of {sorted(_VALID_TRANSPORTS)}"
            )


settings = Settings()

import ipaddress
import re
from typing import List, Optional

import pytz
from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict

# Values copied verbatim from .env.example are not real credentials.
_PLACEHOLDER = re.compile(r"your[_/]", re.IGNORECASE)


class Settings(BaseSettings):
    """Application settings with environment variable support"""

    # Application
    APP_NAME: str = "Subdomain Monitor"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = False

    # Database
    DB_HOST: str = "localhost"
    DB_PORT: int = Field(27017, ge=1, le=65535)
    DB_NAME: str = "subdomain_monitor"
    DB_USER: Optional[str] = None
    DB_PWD: Optional[str] = None
    COLLECTION_NAME: str = "domains"

    # DNS Resolvers
    DNS_RESOLVERS: List[str] = ["1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4"]

    # Notifications
    SLACK_WEBHOOK: Optional[str] = None
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    TELEGRAM_CHAT_ID: Optional[str] = None

    # Monitoring
    MONITOR_INTERVAL_MINUTES: int = Field(60, ge=1)
    MAX_WORKERS: int = Field(10, ge=1)
    DNS_TIMEOUT: int = Field(5, ge=1)

    # Analysis of new subdomains
    WILDCARD_FILTER_ENABLED: bool = True
    TAKEOVER_CHECK_ENABLED: bool = True
    TAKEOVER_HTTP_TIMEOUT: int = Field(5, ge=1)

    # Notification digests
    NOTIFY_MAX_MESSAGE_CHARS: int = Field(3500, ge=500, le=4000)
    NOTIFY_MAX_PER_DOMAIN: int = Field(50, ge=1)

    # Metrics
    METRICS_ENABLED: bool = True

    # Scheduler
    ENABLE_SCHEDULER: bool = False
    SCHEDULER_TIMEZONE: str = "UTC"

    # API
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: List[str] = ["*"]

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=True,
    )

    @field_validator(
        "DB_USER",
        "DB_PWD",
        "SLACK_WEBHOOK",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        mode="before",
    )
    @classmethod
    def _empty_is_unset(cls, v):
        """docker-compose passes unset variables as empty strings."""
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v

    @field_validator("SLACK_WEBHOOK", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
    @classmethod
    def _not_placeholder(cls, v, info):
        if v and _PLACEHOLDER.search(v):
            raise ValueError(
                f"{info.field_name} still has the placeholder value from "
                ".env.example; set a real value or leave it empty"
            )
        return v

    @field_validator("SLACK_WEBHOOK")
    @classmethod
    def _slack_is_https(cls, v):
        if v and not v.startswith("https://"):
            raise ValueError("SLACK_WEBHOOK must be an https:// URL")
        return v

    @field_validator("DNS_RESOLVERS")
    @classmethod
    def _resolvers_are_ips(cls, v):
        if not v:
            raise ValueError("DNS_RESOLVERS must not be empty")
        for item in v:
            try:
                ipaddress.ip_address(item)
            except ValueError:
                raise ValueError(f"DNS_RESOLVERS: {item!r} is not an IP address")
        return v

    @field_validator("SCHEDULER_TIMEZONE")
    @classmethod
    def _timezone_is_known(cls, v):
        try:
            pytz.timezone(v)
        except pytz.UnknownTimeZoneError:
            raise ValueError(f"SCHEDULER_TIMEZONE: unknown timezone {v!r}")
        return v

    @model_validator(mode="after")
    def _telegram_needs_both(self):
        if bool(self.TELEGRAM_BOT_TOKEN) != bool(self.TELEGRAM_CHAT_ID):
            raise ValueError(
                "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set together"
            )
        return self

    @model_validator(mode="after")
    def _db_credentials_pair(self):
        if bool(self.DB_USER) != bool(self.DB_PWD):
            raise ValueError("DB_USER and DB_PWD must be set together")
        return self

    @property
    def slack_enabled(self) -> bool:
        return bool(self.SLACK_WEBHOOK)

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.TELEGRAM_BOT_TOKEN and self.TELEGRAM_CHAT_ID)

    def warnings(self) -> List[str]:
        """Non-fatal configuration problems, logged at startup."""
        found = []
        if not (self.slack_enabled or self.telegram_enabled):
            found.append(
                "No notification channel configured (SLACK_WEBHOOK or "
                "TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID): new subdomains "
                "will be stored but never announced"
            )
        return found

    @property
    def mongodb_url(self) -> str:
        """Build MongoDB connection URL"""
        if self.DB_USER and self.DB_PWD:
            return (
                f"mongodb://{self.DB_USER}:{self.DB_PWD}@{self.DB_HOST}:{self.DB_PORT}"
            )
        return f"mongodb://{self.DB_HOST}:{self.DB_PORT}"


def _load_settings() -> Settings:
    """Fail fast with a readable message when the configuration is invalid."""
    try:
        return Settings()
    except ValidationError as e:
        lines = []
        for err in e.errors():
            where = ".".join(str(p) for p in err["loc"]) or "configuration"
            msg = err["msg"].removeprefix("Value error, ")
            lines.append(f"  - {where}: {msg}")
        raise SystemExit("Invalid configuration:\n" + "\n".join(lines)) from None


settings = _load_settings()

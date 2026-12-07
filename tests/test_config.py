import pytest
from pydantic import ValidationError

from src.core.config import Settings


def make(**kw):
    return Settings(_env_file=None, **kw)


def test_defaults_are_valid():
    s = make()
    assert not s.slack_enabled and not s.telegram_enabled
    assert s.warnings()  # no notifier configured


def test_empty_strings_count_as_unset():
    # docker-compose passes unset variables as ""
    s = make(SLACK_WEBHOOK="", TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID="")
    assert s.SLACK_WEBHOOK is None and not s.telegram_enabled


@pytest.mark.parametrize(
    "kw",
    [
        {"SLACK_WEBHOOK": "http://hooks.example/x"},
        {"SLACK_WEBHOOK": "https://hooks.slack.com/services/YOUR/WEBHOOK/URL"},
        {"TELEGRAM_BOT_TOKEN": "123:abc"},
        {"TELEGRAM_CHAT_ID": "42"},
        {"TELEGRAM_BOT_TOKEN": "your_bot_token", "TELEGRAM_CHAT_ID": "1"},
        {"DB_USER": "admin"},
        {"MONITOR_INTERVAL_MINUTES": 0},
        {"MAX_WORKERS": 0},
        {"DNS_RESOLVERS": ["dns.google"]},
        {"DNS_RESOLVERS": []},
        {"SCHEDULER_TIMEZONE": "Mars/Olympus"},
        {"DB_PORT": 70000},
    ],
)
def test_invalid_configuration_is_rejected(kw):
    with pytest.raises(ValidationError):
        make(**kw)


def test_valid_notifier_configuration():
    s = make(
        SLACK_WEBHOOK="https://hooks.slack.com/services/T000/B000/XXXX",
        TELEGRAM_BOT_TOKEN="123:abc",
        TELEGRAM_CHAT_ID="42",
        SCHEDULER_TIMEZONE="Europe/Paris",
    )
    assert s.slack_enabled and s.telegram_enabled
    assert not s.warnings()

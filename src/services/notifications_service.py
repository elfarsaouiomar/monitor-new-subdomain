import logging

from requests import RequestException, post

from src.core import metrics
from src.core.config import settings

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10


class Notifications:
    headers = {"Content-Type": "application/json"}

    def _record(self, channel: str, ok: bool) -> bool:
        metrics.NOTIFICATIONS.labels(channel, "success" if ok else "error").inc()
        return ok

    def _check(self, channel: str, response) -> bool:
        if response.status_code == 429:
            logger.error(f"{channel} rate limit: {response.status_code} {response.text}")
        if response.status_code != 200:
            logger.error(f"{channel}: {response.status_code} {response.text}")
            return self._record(channel, False)
        return self._record(channel, True)

    def telegram(self, message) -> bool:
        """Send message to Telegram. Returns True on success."""

        url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"

        # Plain text: subdomains often contain "_", which breaks Markdown parsing
        # and makes Telegram reject the whole message.
        params = {"text": f"🆕 {message}", "chat_id": settings.TELEGRAM_CHAT_ID}

        try:
            response = post(
                url=url, params=params, headers=self.headers, timeout=REQUEST_TIMEOUT
            )
        except RequestException as e:
            # The URL embeds the bot token, so log only the exception type.
            logger.error(f"telegram: request failed ({type(e).__name__})")
            return self._record("telegram", False)
        return self._check("telegram", response)

    def slack(self, message) -> bool:
        """Send message to Slack. Returns True on success."""

        data = {"text": f":new: {message}"}

        try:
            response = post(
                url=settings.SLACK_WEBHOOK,
                json=data,
                headers=self.headers,
                timeout=REQUEST_TIMEOUT,
            )
        except RequestException as e:
            logger.error(f"slack: request failed ({type(e).__name__})")
            return self._record("slack", False)
        return self._check("slack", response)

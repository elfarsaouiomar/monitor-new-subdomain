"""Subdomain takeover detection.

A subdomain is a takeover candidate when its CNAME points to a third-party
service where the target resource no longer exists, so anyone could claim it.
Two signals are used:

* dangling: the CNAME target does not resolve (NXDOMAIN);
* fingerprint: the hosting service answers with its "unclaimed" error page.

Results are *candidates* and must be verified manually before acting on them.

Safety: subdomains come from public certificate logs and are therefore
attacker-influenced. The HTTP probe only runs for CNAMEs that match a known
service, connects to the already-resolved IP (no second DNS lookup) and
refuses non-public addresses, so it cannot be steered at internal hosts.
"""

import asyncio
import ipaddress
import logging
import re
from dataclasses import dataclass
from typing import Callable, Optional, Pattern, Tuple

import requests

from src.core.config import settings
from src.models.domain import DNSRecord
from src.services import dns_utils

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 64 * 1024
USER_AGENT = "monitor-new-subdomain/2.0 (takeover-check)"


@dataclass(frozen=True)
class ServiceSignature:
    """Hosting service that can leave a dangling resource behind."""

    name: str
    cname_pattern: Pattern[str]
    # Lower-case fragments of the service's "unclaimed" error page.
    # Empty: the service is only detected through a dangling CNAME.
    body_markers: Tuple[str, ...] = ()


SIGNATURES: Tuple[ServiceSignature, ...] = (
    ServiceSignature(
        "AWS S3",
        re.compile(r"\.s3[.-][a-z0-9.-]*amazonaws\.com$"),
        ("nosuchbucket",),
    ),
    ServiceSignature(
        "GitHub Pages",
        re.compile(r"\.github\.io$"),
        ("there isn't a github pages site here",),
    ),
    ServiceSignature(
        "Heroku",
        re.compile(r"\.(herokuapp|herokudns|herokussl)\.com$"),
        ("no such app",),
    ),
    ServiceSignature(
        "Shopify",
        re.compile(r"\.myshopify\.com$"),
        ("sorry, this shop is currently unavailable",),
    ),
    ServiceSignature(
        "Fastly",
        re.compile(r"\.fastly\.net$"),
        ("fastly error: unknown domain",),
    ),
    ServiceSignature(
        "Bitbucket",
        re.compile(r"\.bitbucket\.io$"),
        ("repository not found",),
    ),
    ServiceSignature(
        "Surge",
        re.compile(r"\.surge\.sh$"),
        ("project not found",),
    ),
    ServiceSignature(
        "Azure",
        re.compile(
            r"\.(azurewebsites\.net|cloudapp\.azure\.com|cloudapp\.net"
            r"|trafficmanager\.net|blob\.core\.windows\.net)$"
        ),
    ),
)


@dataclass(frozen=True)
class TakeoverFinding:
    subdomain: str
    cname_target: str
    kind: str  # "fingerprint" | "dangling"
    severity: str  # "high" | "medium"
    service: Optional[str] = None
    evidence: str = ""

    def describe(self) -> str:
        service = f" [{self.service}]" if self.service else ""
        return (
            f"{self.subdomain} -> {self.cname_target}{service}: "
            f"{self.evidence} ({self.severity})"
        )


def match_service(cname_target: str) -> Optional[ServiceSignature]:
    target = cname_target.rstrip(".").lower()
    for signature in SIGNATURES:
        if signature.cname_pattern.search(target):
            return signature
    return None


def is_public_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_global
    except ValueError:
        return False


def fetch_body(ip: str, host: str, timeout: int) -> str:
    """GET ``http://<ip>/`` with a Host header; no redirects, size-capped."""
    try:
        with requests.get(
            f"http://{ip}/",
            headers={"Host": host, "User-Agent": USER_AGENT},
            timeout=timeout,
            allow_redirects=False,
            stream=True,
        ) as response:
            raw = response.raw.read(MAX_BODY_BYTES, decode_content=True)
            return raw.decode("utf-8", errors="replace")
    except requests.RequestException as e:
        logger.debug(f"Takeover probe failed for {host}: {e}")
        return ""


class TakeoverService:
    """Check new subdomains for takeover candidates."""

    def __init__(self, http_fetch: Callable[[str, str, int], str] = fetch_body):
        self._http_fetch = http_fetch

    def check_sync(self, record: DNSRecord) -> Optional[TakeoverFinding]:
        """Blocking check of one resolved subdomain."""
        if not record.CNAME:
            return None

        target = record.CNAME[0].rstrip(".").lower()
        signature = match_service(target)

        resolver = dns_utils.build_resolver()
        ips, status = dns_utils.lookup(resolver, target, "A")

        if status == dns_utils.NXDOMAIN:
            return TakeoverFinding(
                subdomain=record.subdomain,
                cname_target=target,
                kind="dangling",
                severity="high" if signature else "medium",
                service=signature.name if signature else None,
                evidence="CNAME target does not exist (NXDOMAIN)",
            )

        if not signature or not signature.body_markers:
            return None

        # Probe only the validated public address(es) of the subdomain.
        public_ips = [ip for ip in (record.A or []) if is_public_ip(ip)]
        if not public_ips or len(public_ips) != len(record.A or []):
            return None

        body = self._http_fetch(
            public_ips[0], record.subdomain, settings.TAKEOVER_HTTP_TIMEOUT
        ).lower()
        for marker in signature.body_markers:
            if marker in body:
                return TakeoverFinding(
                    subdomain=record.subdomain,
                    cname_target=target,
                    kind="fingerprint",
                    severity="high",
                    service=signature.name,
                    evidence=f"{signature.name} reports an unclaimed resource",
                )
        return None

    async def check(self, record: DNSRecord) -> Optional[TakeoverFinding]:
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(None, self.check_sync, record)
        except Exception as e:  # never let one subdomain break a run
            logger.warning(f"Takeover check failed for {record.subdomain}: {e}")
            return None


takeover_service = TakeoverService()

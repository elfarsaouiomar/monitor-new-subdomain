"""DNS helpers shared by the monitoring and takeover services.

All functions here are blocking: call them through ``run_in_executor`` from
async code.
"""

import secrets
from dataclasses import dataclass, field
from typing import FrozenSet, List, Optional, Tuple

import dns.exception
import dns.resolver

from src.core.config import settings
from src.models.domain import DNSRecord

# Lookup outcomes
OK = "ok"
NXDOMAIN = "nxdomain"
NO_ANSWER = "noanswer"
ERROR = "error"


def build_resolver() -> dns.resolver.Resolver:
    """Build a resolver configured from settings."""
    resolver = dns.resolver.Resolver()
    resolver.nameservers = settings.DNS_RESOLVERS
    resolver.timeout = settings.DNS_TIMEOUT
    resolver.lifetime = settings.DNS_TIMEOUT
    return resolver


def lookup(
    resolver: dns.resolver.Resolver, name: str, rtype: str
) -> Tuple[List[str], str]:
    """Resolve ``name``/``rtype`` and return ``(answers, outcome)``."""
    try:
        answers = resolver.resolve(name, rtype)
        return [str(rdata) for rdata in answers], OK
    except dns.resolver.NXDOMAIN:
        return [], NXDOMAIN
    except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return [], NO_ANSWER
    except (dns.exception.DNSException, OSError):
        return [], ERROR


@dataclass(frozen=True)
class WildcardInfo:
    """Answers returned for names that cannot exist (wildcard DNS)."""

    A: FrozenSet[str] = field(default_factory=frozenset)
    CNAME: FrozenSet[str] = field(default_factory=frozenset)

    @property
    def active(self) -> bool:
        return bool(self.A or self.CNAME)


def detect_wildcard(
    domain: str,
    resolver: Optional[dns.resolver.Resolver] = None,
    probes: int = 2,
) -> WildcardInfo:
    """Detect wildcard DNS by resolving random labels under ``domain``.

    A random label should never exist. If it resolves, the zone has a
    wildcard record and every answer collected is remembered.
    """
    resolver = resolver or build_resolver()
    a_answers: set = set()
    cname_answers: set = set()

    for _ in range(probes):
        probe = f"wildcard-check-{secrets.token_hex(8)}.{domain}"
        a, _status = lookup(resolver, probe, "A")
        cname, _status = lookup(resolver, probe, "CNAME")
        a_answers.update(a)
        cname_answers.update(cname)

    return WildcardInfo(frozenset(a_answers), frozenset(cname_answers))


def matches_wildcard(record: DNSRecord, wildcard: WildcardInfo) -> bool:
    """True if ``record`` only holds answers the wildcard already returns."""
    if not wildcard.active:
        return False
    a = set(record.A or [])
    cname = set(record.CNAME or [])
    if not a and not cname:
        return False
    return a <= wildcard.A and cname <= wildcard.CNAME

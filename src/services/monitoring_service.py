import asyncio
import logging
import time
from datetime import datetime
from typing import Callable, List, Optional, Set

from src.core import metrics
from src.core.config import settings
from src.db.repository import repository
from src.models.domain import DNSRecord
from src.services import dns_utils
from src.services.certspotter_service import CertSpotter
from src.services.crtsh_service import Crtsh
from src.services.digest import DomainScan, build_digest
from src.services.notifications_service import Notifications
from src.services.takeover_service import TakeoverService, takeover_service
from src.services.threatminer_service import Threatminer

logger = logging.getLogger(__name__)


class MonitoringService:
    """Service for subdomain monitoring operations"""

    def __init__(self, takeover: Optional[TakeoverService] = None):
        self.crtsh = Crtsh()
        self.certspotter = CertSpotter()
        self.threatminer = Threatminer()
        self.notifications = Notifications()
        self.takeover = takeover or takeover_service

    async def _run_source(
        self, name: str, func: Callable[[str], List[str]], domain: str
    ) -> List[str]:
        """Query one discovery source; a failing source must not hide the others."""
        loop = asyncio.get_running_loop()
        start = time.perf_counter()
        try:
            result = await loop.run_in_executor(None, func, domain)
            metrics.SOURCE_REQUESTS.labels(name, "success").inc()
            return list(result or [])
        except Exception as e:
            metrics.SOURCE_REQUESTS.labels(name, "error").inc()
            logger.error(f"Source {name} failed for {domain}: {e}")
            return []
        finally:
            metrics.SOURCE_DURATION.labels(name).observe(time.perf_counter() - start)

    async def discover_subdomains(self, domain: str) -> Set[str]:
        """Discover subdomains from multiple sources"""
        logger.info(f"Discovering subdomains for {domain}")

        # threatminer is disabled: re-add it here to enable it
        sources = {
            "crtsh": self.crtsh.get_subdomains,
            "certspotter": self.certspotter.get_subdomains,
        }
        results = await asyncio.gather(
            *(self._run_source(name, func, domain) for name, func in sources.items())
        )

        all_subdomains = {sub for result in results for sub in result}
        logger.info(f"Found {len(all_subdomains)} subdomains for {domain}")
        return all_subdomains

    def _resolve_dns_sync(self, subdomain: str) -> Optional[DNSRecord]:
        resolver = dns_utils.build_resolver()
        record = DNSRecord(subdomain=subdomain)

        a_records, _ = dns_utils.lookup(resolver, subdomain, "A")
        cname_records, _ = dns_utils.lookup(resolver, subdomain, "CNAME")
        record.A = a_records or None
        record.CNAME = cname_records or None

        # Return only if we found something
        if record.A or record.CNAME:
            return record
        return None

    async def resolve_dns(self, subdomain: str) -> Optional[DNSRecord]:
        """Resolve DNS records for subdomain"""
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(None, self._resolve_dns_sync, subdomain)
        except Exception as e:
            logger.debug(f"DNS resolution failed for {subdomain}: {e}")
            return None

    async def analyze_new_subdomains(self, domain: str, new_subdomains: List[str]):
        """Resolve new subdomains, drop wildcard matches, look for takeovers.

        Returns ``(records, takeovers, wildcard_filtered, not_analyzed)``.
        """
        loop = asyncio.get_running_loop()
        limit = settings.NOTIFY_MAX_PER_DOMAIN
        candidates = new_subdomains[:limit]
        not_analyzed = len(new_subdomains) - len(candidates)

        wildcard = dns_utils.WildcardInfo()
        if settings.WILDCARD_FILTER_ENABLED:
            wildcard = await loop.run_in_executor(None, dns_utils.detect_wildcard, domain)
            if wildcard.active:
                logger.info(f"Wildcard DNS detected for {domain}")

        semaphore = asyncio.Semaphore(settings.MAX_WORKERS)

        async def resolve(sub: str) -> Optional[DNSRecord]:
            async with semaphore:
                return await self.resolve_dns(sub)

        resolved = [r for r in await asyncio.gather(*map(resolve, candidates)) if r]

        records = [r for r in resolved if not dns_utils.matches_wildcard(r, wildcard)]
        wildcard_filtered = len(resolved) - len(records)
        if wildcard_filtered:
            metrics.WILDCARD_FILTERED.inc(wildcard_filtered)
            logger.info(f"Ignored {wildcard_filtered} wildcard match(es) for {domain}")

        takeovers = []
        if settings.TAKEOVER_CHECK_ENABLED:

            async def check(record: DNSRecord):
                async with semaphore:
                    return await self.takeover.check(record)

            takeovers = [t for t in await asyncio.gather(*map(check, records)) if t]
            for finding in takeovers:
                metrics.TAKEOVER_FINDINGS.labels(
                    finding.service or "unknown", finding.severity
                ).inc()
                logger.warning(f"Possible takeover: {finding.describe()}")

        return records, takeovers, wildcard_filtered, not_analyzed

    async def scan_domain(self, domain: str) -> Optional[DomainScan]:
        """Find new subdomains for a domain and store them (no notification)."""
        logger.info(f"Monitoring {domain}")

        existing = await repository.find_one(domain)
        if not existing:
            logger.warning(f"Domain {domain} not found")
            return None

        current_subdomains = await self.discover_subdomains(domain)
        old_subdomains = set(existing.get("subdomains", []))
        new_subdomains = sorted(current_subdomains - old_subdomains)

        scan = DomainScan(
            domain=domain,
            notify_slack=existing.get("notify_slack", False),
            notify_telegram=existing.get("notify_telegram", False),
        )
        if not new_subdomains:
            return scan

        await repository.update_subdomains(domain, new_subdomains)
        metrics.NEW_SUBDOMAINS.inc(len(new_subdomains))
        logger.info(f"Found {len(new_subdomains)} new subdomains for {domain}")

        scan.new_total = len(new_subdomains)
        (
            scan.records,
            scan.takeovers,
            scan.wildcard_filtered,
            scan.not_analyzed,
        ) = await self.analyze_new_subdomains(domain, new_subdomains)
        return scan

    async def dispatch_notifications(self, scans: List[DomainScan]) -> None:
        """Send one batched digest per channel for all scans."""
        loop = asyncio.get_running_loop()
        limit = settings.NOTIFY_MAX_MESSAGE_CHARS
        alerting = [s for s in scans if s.has_alerts]

        channels = (
            ("slack", settings.slack_enabled, self.notifications.slack,
             [s for s in alerting if s.notify_slack]),
            ("telegram", settings.telegram_enabled, self.notifications.telegram,
             [s for s in alerting if s.notify_telegram]),
        )
        for name, enabled, send, selected in channels:
            if not enabled or not selected:
                continue
            for message in build_digest(selected, limit):
                await loop.run_in_executor(None, send, message)

    async def add_domain(
        self, domain: str, notify_slack: bool = False, notify_telegram: bool = False
    ) -> dict:
        """Add domain and discover initial subdomains"""
        # Check if exists
        exists = await repository.exists(domain)
        if exists:
            raise Exception("Domain already exists")

        # Discover subdomains
        subdomains = await self.discover_subdomains(domain)

        # Add to database
        domain_data = {
            "domain": domain,
            "subdomains": list(subdomains),
            "notify_slack": notify_slack,
            "notify_telegram": notify_telegram,
        }

        result = await repository.add_domain(domain_data)
        logger.info(f"Added domain {domain} with {len(subdomains)} subdomains")

        return result

    async def monitor_domain(self, domain: str) -> int:
        """Monitor single domain for new subdomains"""
        scan = await self.scan_domain(domain)
        if scan is None:
            return 0
        await self.dispatch_notifications([scan])
        return scan.new_total

    async def monitor_all_domains(self) -> dict:
        """Monitor all domains in database, then send one digest per channel"""
        logger.info("Starting monitoring for all domains")

        domains = await repository.get_all_domains_list()
        logger.info(f"Monitoring {len(domains)} domains")

        # Monitor domains concurrently with limit
        semaphore = asyncio.Semaphore(settings.MAX_WORKERS)

        async def scan_with_semaphore(domain):
            async with semaphore:
                return await self.scan_domain(domain)

        results = await asyncio.gather(
            *(scan_with_semaphore(d) for d in domains), return_exceptions=True
        )

        scans = [r for r in results if isinstance(r, DomainScan)]
        errors = sum(1 for r in results if isinstance(r, Exception))
        for domain, r in zip(domains, results):
            if isinstance(r, Exception):
                logger.error(f"Monitoring {domain} failed: {r}")

        notification_error = None
        try:
            await self.dispatch_notifications(scans)
        except Exception as e:
            notification_error = e
            errors += 1
            logger.error(f"Sending notifications failed: {e}")

        total_new = sum(s.new_total for s in scans)
        takeovers = sum(len(s.takeovers) for s in scans)

        outcome = "error" if errors else "success"
        metrics.RUNS.labels(outcome).inc()
        metrics.LAST_RUN_TIMESTAMP.set_to_current_time()

        logger.info(
            f"Monitoring complete: {total_new} new subdomains, "
            f"{takeovers} takeover candidates, {errors} errors"
        )

        result = {
            "domains_monitored": len(domains),
            "new_subdomains_found": total_new,
            "takeover_candidates": takeovers,
            "errors": errors,
            "timestamp": datetime.utcnow(),
        }
        if notification_error:
            result["notification_error"] = str(notification_error)
        return result


# Global service instance
monitoring_service = MonitoringService()

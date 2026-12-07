import pytest
from unittest.mock import AsyncMock

from src.core.config import settings
from src.models.domain import DNSRecord
from src.services import dns_utils
from src.services.monitoring_service import MonitoringService
from src.services.takeover_service import TakeoverFinding


class FakeTakeover:
    def __init__(self, findings=None):
        self.findings = findings or {}

    async def check(self, record):
        return self.findings.get(record.subdomain)


@pytest.fixture
def env(monkeypatch):
    """Service wired to fakes: no DB, no network."""
    sent = {"slack": [], "telegram": []}

    service = MonitoringService(takeover=FakeTakeover())
    service.notifications.slack = lambda m: sent["slack"].append(m) or True
    service.notifications.telegram = lambda m: sent["telegram"].append(m) or True

    docs = {
        "a.com": {"domain": "a.com", "subdomains": ["old.a.com"],
                  "notify_slack": True, "notify_telegram": False},
        "b.com": {"domain": "b.com", "subdomains": [],
                  "notify_slack": True, "notify_telegram": False},
    }
    found = {
        "a.com": {"old.a.com", "new.a.com", "wild.a.com"},
        "b.com": {"x.b.com"},
    }

    from src.services import monitoring_service as module

    repo = module.repository
    monkeypatch.setattr(repo, "get_all_domains_list", AsyncMock(return_value=list(docs)))
    monkeypatch.setattr(repo, "find_one", AsyncMock(side_effect=lambda d: docs[d]))
    update = AsyncMock(return_value=True)
    monkeypatch.setattr(repo, "update_subdomains", update)

    async def discover(domain):
        return found[domain]

    async def resolve(sub):
        ip = "203.0.113.7" if sub.startswith("wild") else "198.51.100.1"
        return DNSRecord(subdomain=sub, A=[ip])

    monkeypatch.setattr(service, "discover_subdomains", discover)
    monkeypatch.setattr(service, "resolve_dns", resolve)
    monkeypatch.setattr(
        dns_utils,
        "detect_wildcard",
        lambda domain: dns_utils.WildcardInfo(A=frozenset({"203.0.113.7"}))
        if domain == "a.com" else dns_utils.WildcardInfo(),
    )
    monkeypatch.setattr(settings, "SLACK_WEBHOOK", "https://hooks.example/x")
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", None)
    monkeypatch.setattr(settings, "TELEGRAM_CHAT_ID", None)
    return service, sent, update


@pytest.mark.asyncio
async def test_one_digest_for_all_domains_and_wildcard_filtered(env):
    service, sent, update = env
    result = await service.monitor_all_domains()

    assert result["domains_monitored"] == 2
    assert result["new_subdomains_found"] == 3  # new.a.com, wild.a.com, x.b.com
    assert result["errors"] == 0

    # wildcard match is stored (not rediscovered next run) but not announced
    update.assert_any_call("a.com", ["new.a.com", "wild.a.com"])
    assert len(sent["slack"]) == 1
    digest = sent["slack"][0]
    assert "new.a.com" in digest and "x.b.com" in digest
    assert "wild.a.com" not in digest
    assert sent["telegram"] == []


@pytest.mark.asyncio
async def test_takeover_is_reported_and_counted(env):
    service, sent, _ = env
    service.takeover = FakeTakeover(
        {
            "x.b.com": TakeoverFinding(
                subdomain="x.b.com",
                cname_target="gone.s3.amazonaws.com",
                kind="dangling",
                severity="high",
                service="AWS S3",
                evidence="CNAME target does not exist (NXDOMAIN)",
            )
        }
    )
    result = await service.monitor_all_domains()

    assert result["takeover_candidates"] == 1
    assert "Possible takeovers" in sent["slack"][0]


@pytest.mark.asyncio
async def test_one_failing_domain_does_not_stop_the_others(env, monkeypatch):
    service, sent, _ = env
    original = service.discover_subdomains

    async def flaky(domain):
        if domain == "a.com":
            raise RuntimeError("boom")
        return await original(domain)

    monkeypatch.setattr(service, "discover_subdomains", flaky)
    result = await service.monitor_all_domains()

    assert result["errors"] == 1
    assert "x.b.com" in sent["slack"][0]


@pytest.mark.asyncio
async def test_failing_source_keeps_results_of_the_others():
    service = MonitoringService()
    service.crtsh.get_subdomains = lambda d: (_ for _ in ()).throw(RuntimeError("down"))
    service.certspotter.get_subdomains = lambda d: ["a.example.com"]

    assert await service.discover_subdomains("example.com") == {"a.example.com"}

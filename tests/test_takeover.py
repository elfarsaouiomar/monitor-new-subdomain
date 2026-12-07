import pytest

from src.models.domain import DNSRecord
from src.services import dns_utils
from src.services.takeover_service import (
    TakeoverService,
    is_public_ip,
    match_service,
)


@pytest.fixture
def fake_dns(monkeypatch):
    """Control what the CNAME target resolves to."""
    state = {"status": dns_utils.OK}

    monkeypatch.setattr(dns_utils, "build_resolver", lambda: object())
    monkeypatch.setattr(
        dns_utils,
        "lookup",
        lambda resolver, name, rtype: (
            (["198.51.100.9"] if state["status"] == dns_utils.OK else []),
            state["status"],
        ),
    )
    return state


def make_service(body="", calls=None):
    def fetch(ip, host, timeout):
        if calls is not None:
            calls.append((ip, host))
        return body

    return TakeoverService(http_fetch=fetch)


@pytest.mark.parametrize(
    "target,service",
    [
        ("my-bucket.s3.amazonaws.com", "AWS S3"),
        ("my-bucket.s3-website-us-east-1.amazonaws.com.", "AWS S3"),
        ("org.github.io", "GitHub Pages"),
        ("app.herokuapp.com", "Heroku"),
        ("site.azurewebsites.net", "Azure"),
    ],
)
def test_match_service(target, service):
    assert match_service(target).name == service


def test_match_service_unknown_and_lookalike():
    assert match_service("cdn.example.net") is None
    assert match_service("github.io.evil.com") is None


def test_no_cname_means_no_finding(fake_dns):
    record = DNSRecord(subdomain="a.example.com", A=["93.184.216.34"])
    assert make_service().check_sync(record) is None


def test_dangling_known_service_is_high(fake_dns):
    fake_dns["status"] = dns_utils.NXDOMAIN
    record = DNSRecord(
        subdomain="a.example.com", CNAME=["site.azurewebsites.net."]
    )
    finding = make_service().check_sync(record)
    assert finding.kind == "dangling"
    assert finding.severity == "high"
    assert finding.service == "Azure"


def test_dangling_unknown_target_is_medium(fake_dns):
    fake_dns["status"] = dns_utils.NXDOMAIN
    record = DNSRecord(subdomain="a.example.com", CNAME=["gone.example.org."])
    finding = make_service().check_sync(record)
    assert finding.severity == "medium"
    assert finding.service is None


def test_fingerprint_detected(fake_dns):
    calls = []
    service = make_service("<Code>NoSuchBucket</Code>", calls)
    record = DNSRecord(
        subdomain="a.example.com",
        A=["93.184.216.34"],
        CNAME=["bucket.s3.amazonaws.com."],
    )
    finding = service.check_sync(record)
    assert finding.kind == "fingerprint"
    assert finding.service == "AWS S3"
    # connects to the validated IP, with the subdomain as Host header
    assert calls == [("93.184.216.34", "a.example.com")]


def test_healthy_service_has_no_finding(fake_dns):
    record = DNSRecord(
        subdomain="a.example.com",
        A=["93.184.216.34"],
        CNAME=["org.github.io."],
    )
    assert make_service("<html>Welcome</html>").check_sync(record) is None


def test_private_address_is_never_probed(fake_dns):
    calls = []
    record = DNSRecord(
        subdomain="a.example.com",
        A=["127.0.0.1"],
        CNAME=["bucket.s3.amazonaws.com."],
    )
    assert make_service("NoSuchBucket", calls).check_sync(record) is None
    assert calls == []


def test_mixed_public_and_private_addresses_are_not_probed(fake_dns):
    calls = []
    record = DNSRecord(
        subdomain="a.example.com",
        A=["93.184.216.34", "10.0.0.5"],
        CNAME=["bucket.s3.amazonaws.com."],
    )
    assert make_service("NoSuchBucket", calls).check_sync(record) is None
    assert calls == []


@pytest.mark.parametrize(
    "ip,public",
    [("8.8.8.8", True), ("10.1.2.3", False), ("169.254.169.254", False),
     ("127.0.0.1", False), ("not-an-ip", False)],
)
def test_is_public_ip(ip, public):
    assert is_public_ip(ip) is public

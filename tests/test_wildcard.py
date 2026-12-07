from src.models.domain import DNSRecord
from src.services import dns_utils
from src.services.dns_utils import WildcardInfo, detect_wildcard, matches_wildcard


def test_detect_wildcard_collects_answers(monkeypatch):
    def fake_lookup(resolver, name, rtype):
        assert name.startswith("wildcard-check-")
        if rtype == "A":
            return ["203.0.113.7"], dns_utils.OK
        return [], dns_utils.NO_ANSWER

    monkeypatch.setattr(dns_utils, "lookup", fake_lookup)
    info = detect_wildcard("example.com", resolver=object())

    assert info.active
    assert info.A == {"203.0.113.7"}
    assert info.CNAME == frozenset()


def test_detect_wildcard_absent(monkeypatch):
    monkeypatch.setattr(
        dns_utils, "lookup", lambda r, n, t: ([], dns_utils.NXDOMAIN)
    )
    assert not detect_wildcard("example.com", resolver=object()).active


def test_record_matching_wildcard_is_filtered():
    wildcard = WildcardInfo(A=frozenset({"203.0.113.7"}))
    record = DNSRecord(subdomain="x.example.com", A=["203.0.113.7"])
    assert matches_wildcard(record, wildcard)


def test_record_with_other_ip_is_kept():
    wildcard = WildcardInfo(A=frozenset({"203.0.113.7"}))
    record = DNSRecord(subdomain="x.example.com", A=["198.51.100.1"])
    assert not matches_wildcard(record, wildcard)


def test_cname_record_is_kept_when_wildcard_has_no_cname():
    wildcard = WildcardInfo(A=frozenset({"203.0.113.7"}))
    record = DNSRecord(
        subdomain="x.example.com", A=["203.0.113.7"], CNAME=["other.example.net."]
    )
    assert not matches_wildcard(record, wildcard)


def test_no_wildcard_never_matches():
    record = DNSRecord(subdomain="x.example.com", A=["203.0.113.7"])
    assert not matches_wildcard(record, WildcardInfo())

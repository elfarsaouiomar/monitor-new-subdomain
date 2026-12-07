from src.models.domain import DNSRecord
from src.services.digest import DomainScan, build_digest
from src.services.takeover_service import TakeoverFinding


def scan(domain, subs, **kw):
    return DomainScan(
        domain=domain,
        new_total=len(subs),
        records=[DNSRecord(subdomain=s, A=["198.51.100.1"]) for s in subs],
        **kw,
    )


def test_nothing_to_report():
    assert build_digest([DomainScan(domain="example.com")], 3500) == []


def test_single_message_for_several_domains():
    messages = build_digest(
        [scan("a.com", ["x.a.com"]), scan("b.com", ["y.b.com", "z.b.com"])], 3500
    )
    assert len(messages) == 1
    assert "3 new subdomain(s) across 2 domain(s)" in messages[0]
    assert "x.a.com" in messages[0] and "z.b.com" in messages[0]


def test_duplicates_are_reported_once():
    messages = build_digest([scan("a.com", ["x.a.com"]), scan("a.com", ["x.a.com"])], 3500)
    assert messages[0].count("• x.a.com") == 1


def test_takeovers_come_first_and_are_not_repeated():
    finding = TakeoverFinding(
        subdomain="x.a.com",
        cname_target="b.s3.amazonaws.com",
        kind="fingerprint",
        severity="high",
        service="AWS S3",
        evidence="unclaimed",
    )
    messages = build_digest([scan("a.com", ["x.a.com", "y.a.com"], takeovers=[finding])], 3500)
    text = messages[0]
    assert text.index("Possible takeovers") < text.index("━ a.com")
    assert text.count("x.a.com") == 1


def test_long_digest_is_split_within_limit():
    subs = [f"host{i:04d}.a.com" for i in range(400)]
    messages = build_digest([scan("a.com", subs)], 1000)
    assert len(messages) > 1
    assert all(len(m) <= 1000 for m in messages)
    assert messages[0].startswith(f"(part 1/{len(messages)})")
    joined = "\n".join(messages)
    assert all(s in joined for s in subs)

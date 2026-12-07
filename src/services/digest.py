"""Build batched notification digests."""

from dataclasses import dataclass, field
from typing import List

from src.models.domain import DNSRecord
from src.services.takeover_service import TakeoverFinding


@dataclass
class DomainScan:
    """Outcome of scanning one domain for new subdomains."""

    domain: str
    new_total: int = 0
    records: List[DNSRecord] = field(default_factory=list)
    takeovers: List[TakeoverFinding] = field(default_factory=list)
    wildcard_filtered: int = 0
    not_analyzed: int = 0
    notify_slack: bool = False
    notify_telegram: bool = False

    @property
    def has_alerts(self) -> bool:
        return bool(self.records or self.takeovers)


def build_digest(scans: List[DomainScan], max_chars: int) -> List[str]:
    """Merge scans into as few messages as possible, each <= ``max_chars``.

    A subdomain appears at most once, even if reported by several scans.
    """
    seen: set = set()
    takeover_lines: List[str] = []
    domain_blocks: List[List[str]] = []
    total = 0

    for scan in scans:
        for finding in scan.takeovers:
            if finding.subdomain in seen:
                continue
            seen.add(finding.subdomain)
            takeover_lines.append(f"• {finding.describe()}")

        records = [r for r in scan.records if r.subdomain not in seen]
        seen.update(r.subdomain for r in records)
        total += len(records)
        if not records:
            continue

        block = [f"━ {scan.domain} ({len(records)} new)"]
        for record in records:
            block.append(f"• {record.subdomain}")
            if record.A:
                block.append(f"  A: {', '.join(record.A)}")
            if record.CNAME:
                block.append(f"  CNAME: {', '.join(record.CNAME)}")
        if scan.not_analyzed:
            block.append(f"  (+{scan.not_analyzed} more not analyzed)")
        domain_blocks.append(block)

    if not takeover_lines and not domain_blocks:
        return []

    lines: List[str] = [
        f"🔍 {total + len(takeover_lines)} new subdomain(s) across "
        f"{len({s.domain for s in scans if s.has_alerts})} domain(s)",
    ]
    if takeover_lines:
        lines.append("")
        lines.append(f"🚨 Possible takeovers ({len(takeover_lines)}) - verify manually")
        lines.extend(takeover_lines)
    for block in domain_blocks:
        lines.append("")
        lines.extend(block)

    return _chunk(lines, max_chars)


def _chunk(lines: List[str], max_chars: int) -> List[str]:
    # Leave room for the "(part i/n)" prefix added when splitting.
    budget = max_chars - 20
    chunks: List[List[str]] = [[]]
    size = 0
    for line in lines:
        if len(line) > budget:
            line = line[: budget - 1] + "…"
        extra = len(line) + 1
        if size + extra > budget and chunks[-1]:
            chunks.append([])
            size = 0
        chunks[-1].append(line)
        size += extra

    messages = ["\n".join(c).strip("\n") for c in chunks]
    if len(messages) == 1:
        return messages
    n = len(messages)
    return [f"(part {i}/{n})\n{m}" for i, m in enumerate(messages, start=1)]

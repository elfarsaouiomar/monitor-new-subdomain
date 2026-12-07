"""Prometheus metrics.

Labels are deliberately limited to low-cardinality values (source, service,
outcome). Domain and subdomain names are never used as labels, so scraping
``/metrics`` does not leak the list of monitored targets.
"""

from prometheus_client import Counter, Gauge, Histogram

PREFIX = "subdomain_monitor"

DOMAINS = Gauge(f"{PREFIX}_domains", "Number of monitored domains")
SUBDOMAINS = Gauge(f"{PREFIX}_subdomains", "Number of known subdomains")

NEW_SUBDOMAINS = Counter(
    f"{PREFIX}_new_subdomains_total", "New subdomains discovered"
)
WILDCARD_FILTERED = Counter(
    f"{PREFIX}_wildcard_filtered_total",
    "New subdomains left out of alerts because they match a wildcard record",
)
TAKEOVER_FINDINGS = Counter(
    f"{PREFIX}_takeover_findings_total",
    "Possible subdomain takeovers found",
    ["service", "severity"],
)

SOURCE_REQUESTS = Counter(
    f"{PREFIX}_source_requests_total",
    "Discovery source calls",
    ["source", "outcome"],
)
SOURCE_DURATION = Histogram(
    f"{PREFIX}_source_duration_seconds",
    "Discovery source call duration",
    ["source"],
)

RUNS = Counter(
    f"{PREFIX}_runs_total", "Full monitoring runs", ["outcome"]
)
LAST_RUN_TIMESTAMP = Gauge(
    f"{PREFIX}_last_run_timestamp_seconds",
    "Unix time of the last completed monitoring run",
)

NOTIFICATIONS = Counter(
    f"{PREFIX}_notifications_total",
    "Notification messages sent",
    ["channel", "outcome"],
)

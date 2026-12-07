# Monitor New Subdomain

```
                        ███╗   ███╗███╗   ██╗███████╗
                        ████╗ ████║████╗  ██║██╔════╝
                        ██╔████╔██║██╔██╗ ██║███████╗
                        ██║╚██╔╝██║██║╚██╗██║╚════██║
                        ██║ ╚═╝ ██║██║ ╚████║███████║
                        ╚═╝     ╚═╝╚═╝  ╚═══╝╚══════╝

                        @omarelfarsaoui · version 2.0.1
```

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.x-blue.svg)
[![Tests](https://github.com/elfarsaouiomar/monitor-new-subdomain/actions/workflows/tests.yml/badge.svg)](https://github.com/elfarsaouiomar/monitor-new-subdomain/actions/workflows/tests.yml)
[![CodeQL](https://github.com/elfarsaouiomar/monitor-new-subdomain/actions/workflows/codeql.yml/badge.svg)](https://github.com/elfarsaouiomar/monitor-new-subdomain/actions/workflows/codeql.yml)

A production-ready subdomain monitoring system with both API and CLI interfaces.

> **Legal:** only monitor domains you own or are authorized to assess.

## Features

- 🔍 Automatic subdomain discovery from multiple sources (crt.sh, CertSpotter; see [Sources](#sources))
- 🔔 Real-time notifications (Slack, Telegram), batched into one digest per run
- 🚨 Subdomain takeover detection (dangling CNAMEs and unclaimed-service fingerprints)
- 🌫️ Wildcard DNS filtering, so `*.example.com` records don't flood your alerts
- 📈 Prometheus metrics at `/metrics`
- ✅ Configuration validated at startup (fails fast with a readable error)
- 🌐 RESTful API with FastAPI
- 💻 Powerful CLI for automation
- 📊 MongoDB storage with async operations
- 🐳 Docker support for easy deployment
- 🧪 Comprehensive test coverage

## Quick Start

### Using Docker (Recommended)

```bash
# Start services
docker-compose up -d

# API will be available at http://localhost:8000
# MongoDB at localhost:27017
```

### Manual Installation

```bash
# Install dependencies
pip install -r requirements.txt

# Copy environment file
cp .env.example .env

# Edit .env with your settings
nano .env

# Start API
uvicorn src.api.main:app --reload

# Or use CLI
python cli.py --help
```

## API Usage

### Add Domain
```bash
curl -X POST "http://localhost:8000/api/v1/domains" \
  -H "Content-Type: application/json" \
  -d '{"domain": "example.com"}'
```

### List Domains
```bash
curl "http://localhost:8000/api/v1/domains"
```

### Get Subdomains
```bash
curl "http://localhost:8000/api/v1/domains/example.com/subdomains"
```

### Trigger Monitoring
```bash
curl -X POST "http://localhost:8000/api/v1/monitoring/check-all"
```

### Get Statistics
```bash
curl "http://localhost:8000/api/v1/monitoring/stats"
```

## CLI Usage

### Add single domain
```bash
python cli.py --add example.com --slack --telegram
```

### Import from file
```bash
python cli.py --import-file domains.txt
```

### List all domains
```bash
python cli.py --list-domains
```

### List subdomains for domain
```bash
python cli.py --list-subdomains example.com
```

### Run monitoring
```bash
python cli.py --monitor
```

### Export all subdomains
```bash
python cli.py --export
```

### Delete domain
```bash
python cli.py --delete example.com
```

## Configuration

Edit `.env` file:

```env
# Database
DB_HOST=localhost
DB_PORT=27017
DB_NAME=subdomain_monitor

# Notifications (leave empty to disable a channel)
SLACK_WEBHOOK=https://hooks.slack.com/services/T000/B000/XXXX
TELEGRAM_BOT_TOKEN=123456:your-real-token
TELEGRAM_CHAT_ID=123456789

# Monitoring
MONITOR_INTERVAL_MINUTES=60
MAX_WORKERS=10

# Analysis of new subdomains
WILDCARD_FILTER_ENABLED=true
TAKEOVER_CHECK_ENABLED=true
TAKEOVER_HTTP_TIMEOUT=5

# Digests
NOTIFY_MAX_MESSAGE_CHARS=3500   # split longer digests (Telegram limit is 4096)
NOTIFY_MAX_PER_DOMAIN=50        # new subdomains analyzed per domain and run

# Metrics
METRICS_ENABLED=true

# Scheduler (see "Scheduled Monitoring")
ENABLE_SCHEDULER=false
SCHEDULER_TIMEZONE=UTC
```

### Startup validation

Invalid settings stop the app immediately with a list of problems, for example:

```
Invalid configuration:
  - SLACK_WEBHOOK: SLACK_WEBHOOK must be an https:// URL
```

Checked: Slack webhook is `https://`, Telegram token and chat id are set together,
`.env.example` placeholders are rejected, numeric ranges, resolver IPs and the
scheduler timezone. A warning is logged if no notification channel is configured.

## Takeover detection

For every new subdomain with a CNAME, the monitor reports a **candidate** when:

- the CNAME target does not exist (`NXDOMAIN`): high severity for known services
  (AWS S3, GitHub Pages, Heroku, Shopify, Fastly, Bitbucket, Surge, Azure), medium otherwise;
- a known service answers with its "unclaimed resource" page (fingerprint).

Candidates appear first in the digest. **Always verify manually** before acting.
The fingerprint list is in `src/services/takeover_service.py` and was written from
publicly documented error pages of each service; the idea follows the public
[can-i-take-over-xyz](https://github.com/EdOverflow/can-i-take-over-xyz) research.

The HTTP probe is limited to known services, connects to the already-resolved public IP
(no second DNS lookup) and never targets private or loopback addresses, because
subdomains come from public certificate logs and can be attacker-controlled.

## Wildcard DNS filtering

Before alerting, the monitor resolves random labels under the domain. If they resolve,
new subdomains that return only the same answers are stored but not announced.
Limitation: wildcards that rotate across many IPs may not be fully detected.

## Notification digests

One run produces one message per channel covering all domains (split into parts
under `NOTIFY_MAX_MESSAGE_CHARS`), with each subdomain listed once.

## Metrics

`GET /metrics` exposes Prometheus metrics, all prefixed `subdomain_monitor_`:
`domains`, `subdomains`, `new_subdomains_total`, `takeover_findings_total{service,severity}`,
`wildcard_filtered_total`, `source_requests_total{source,outcome}`,
`source_duration_seconds{source}`, `runs_total{outcome}`, `last_run_timestamp_seconds`,
`notifications_total{channel,outcome}`. Domain names are never used as labels.

The endpoint is unauthenticated: keep it off the public internet or set `METRICS_ENABLED=false`.

## Sources

| Source | API key | Status |
|--------|---------|--------|
| [crt.sh](https://crt.sh) | No | ✅ Active |
| [CertSpotter](https://certspotter.com) | No | ✅ Active |
| [ThreatMiner](https://www.threatminer.org) | No | ⏸️ Implemented, currently disabled |
| Sublist3r | No | 📝 Planned |
| VirusTotal | Yes | 📝 Planned |
| Facebook CT | Yes | 📝 Planned |
| Spyse (CertDB) | Yes | 📝 Planned |
| BufferOver | No | 📝 Planned |
| ThreatCrowd | No | 📝 Planned |
| AnubisDB | No | 📝 Planned |
| Urlscan.io | No | 📝 Planned |
| SecurityTrails | Yes | 📝 Planned |

## API Documentation

Visit http://localhost:8000/docs for interactive API documentation (Swagger UI).

Visit http://localhost:8000/redoc for ReDoc documentation.

## Architecture

```
┌─────────────┐
│   FastAPI   │
│     API     │
└──────┬──────┘
       │
┌──────▼──────────────┐
│  Monitoring Service │
│  (Business Logic)   │
└──────┬──────────────┘
       │
┌──────▼──────────┐
│   Repository    │
│  (MongoDB I/O)  │
└──────┬──────────┘
       │
┌──────▼──────┐
│   MongoDB   │
└─────────────┘
```

## Development

### Run tests
Tests need a MongoDB (they use a separate `monitoring_test` database):
```bash
docker-compose up -d mongodb
pytest tests/ -v
```
CI runs the same suite on every push and pull request (`.github/workflows/tests.yml`).

### Code formatting
```bash
black src/
isort src/
```

### Type checking
```bash
mypy src/
```

## Production Deployment

### With Docker
```bash
docker-compose up -d
```

> The API has no built-in authentication. Do not expose it publicly without a reverse proxy or firewall, and never commit your `.env` file.

### With systemd
Create `/etc/systemd/system/subdomain-monitor.service`:

```ini
[Unit]
Description=Subdomain Monitor API
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=/opt/subdomain-monitor
Environment="PATH=/opt/subdomain-monitor/venv/bin"
ExecStart=/opt/subdomain-monitor/venv/bin/uvicorn src.api.main:app --host 0.0.0.0 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

Then:
```bash
sudo systemctl enable subdomain-monitor
sudo systemctl start subdomain-monitor
```

## Scheduled Monitoring

The API includes an integrated scheduler that can automatically monitor all domains at regular intervals.

### Enable Scheduler

In your `.env` file:
```env
ENABLE_SCHEDULER=true
MONITOR_INTERVAL_MINUTES=60  # Check every 60 minutes
SCHEDULER_TIMEZONE=UTC
```

Then restart the API:
```bash
uvicorn src.api.main:app --reload
```

### Scheduler API Endpoints

#### Get Scheduler Status
```bash
curl "http://localhost:8000/api/v1/scheduler/status"
```

Response:
```json
{
  "enabled": true,
  "running": true,
  "interval_minutes": 60,
  "timezone": "UTC",
  "next_run": "2026-01-01T15:00:00",
  "current_time": "2026-01-01T14:23:45"
}
```

#### List Scheduled Jobs
```bash
curl "http://localhost:8000/api/v1/scheduler/jobs"
```

#### Manually Trigger Monitoring Now
```bash
curl -X POST "http://localhost:8000/api/v1/scheduler/trigger"
```

#### Pause Scheduler
```bash
curl -X POST "http://localhost:8000/api/v1/scheduler/pause"
```

#### Resume Scheduler
```bash
curl -X POST "http://localhost:8000/api/v1/scheduler/resume"
```

### How It Works

1. **Automatic Monitoring**: When enabled, the scheduler runs `monitor_all_domains()` at the configured interval
2. **No Overlaps**: The scheduler prevents overlapping runs (max 1 instance)
3. **Missed Runs**: If a run is missed (e.g., server restart), it combines them into one
4. **Grace Period**: 5-minute grace period for delayed starts
5. **Logging**: All runs are logged with detailed statistics

### Monitoring Intervals

Choose based on your needs:
- **Every 5 minutes**: `MONITOR_INTERVAL_MINUTES=5` (High frequency, more API calls)
- **Every hour**: `MONITOR_INTERVAL_MINUTES=60` (Recommended for most use cases)
- **Every 6 hours**: `MONITOR_INTERVAL_MINUTES=360` (Low frequency)
- **Daily**: `MONITOR_INTERVAL_MINUTES=1440` (Once per day)

### View Logs

```bash
# Docker
docker-compose logs -f api
```

You'll see:
```
2026-01-01 14:00:00 - INFO - ============================================================
2026-01-01 14:00:00 - INFO - Starting scheduled monitoring job at 2026-01-01 14:00:00
2026-01-01 14:00:00 - INFO - ============================================================
2026-01-01 14:05:23 - INFO - Scheduled monitoring completed:
2026-01-01 14:05:23 - INFO -   - Domains monitored: 15
2026-01-01 14:05:23 - INFO -   - New subdomains found: 3
2026-01-01 14:05:23 - INFO -   - Errors: 0
```

### Alternative: Using Cron

If you prefer not to use the built-in scheduler, you can use cron instead:

```bash
# Edit crontab
crontab -e

# Add (runs every hour)
0 * * * * cd /path/to/project && /path/to/python cli.py --monitor

# Or use curl to trigger API endpoint
0 * * * * curl -X POST http://localhost:8000/api/v1/monitoring/check-all
```

## License

Released under the [MIT License](LICENSE).

## Contributing

Pull requests are welcome!

## Feedback and issues
***[Create new issue](https://github.com/elfarsaouiomar/monitor-new-subdomain/issues/new)***

## inspired from https://github.com/yassineaboukir/sublert

### Todo
 * ~~add output file~~
 * ~~add Docker~~
 * Add snyk
 * Add API authentication
 * Re-enable ThreatMiner and add more sources (see [Sources](#sources))

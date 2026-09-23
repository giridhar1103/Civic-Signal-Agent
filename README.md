# Civic Signal Agent

A public data notebook for understanding changes in Manhattan residential noise reports. Explore unusual days, compare ZIP codes and problem details with earlier matching weekdays, and request a short research brief linked to the underlying evidence.

The site is available at https://giriworks.com/civic-signal-agent/. Its frontend, Python backend, data storage and deployment files live together here. The portfolio's Cloudflare Pages site forwards this path to the standalone backend, so the project stays under the main website address. It has no runtime frontend dependencies and does not share the portfolio application's process or ports.

## Run locally

Requires Python 3.11 or newer. The charts and evidence explorer need no Python packages or model credentials.

```bash
git clone https://github.com/giridhar1103/Civic-Signal-Agent.git
cd Civic-Signal-Agent
python3 -m civic_signal sync
python3 -m civic_signal serve --port 8012
```

Open http://127.0.0.1:8012/. The default study is residential noise in Manhattan. The interface is designed for this study. The CLI also accepts borough and complaint arguments for separate data experiments; those are not additional selectable studies in this interface.

The sync downloads 210 calendar days of aggregated counts. The latest source date and today are excluded from analysis. Historical charts show the most recent 90 eligible days, with a 30-day view available. The database and generated briefs are ignored by Git.

## What you can do

- Inspect daily counts alongside a same-weekday baseline.
- Sort unusual days by departure from baseline or by date.
- Compare every reported ZIP code and problem detail with its historical mean, including decreases and missing labels.
- Read a generated brief with expandable evidence references and a concrete follow-up question.
- Inspect source dates, snapshot time, retrieval time and publication lag.
- Download daily CSV data or the full evidence bundle as JSON.

## How the comparisons work

The overall baseline is the median of the previous eight matching weekdays. A day is flagged when its count exceeds the baseline by at least 25%, at least 10 reports, and at least three robust scale units. The scale is the maximum of 1, 1.4826 times median absolute deviation, or the square root of the baseline.

This is a screening heuristic, not a calibrated probability, causal model or validated forecast. Comparison dates precede the selected date. Missing days inside the daily series are filled with zero; an upstream outage can violate that assumption.

Category baselines are the **mean** across those eight weekdays so that category changes can be added. They are deliberately distinct from the overall median screen. Rows with no ZIP code or problem detail are kept as `Not recorded`. A category with no records on a comparison day contributes zero for that day.

311 requests measure reporting, not every incident or unique incidents. Reporting access, duplicate reports, category definitions and publication delays affect the numbers. The app does not infer neighborhood safety, service quality, response time or causes. Weather, events and holidays are not tested.

## Research briefs

The backend uses the locally authenticated Codex CLI in headless mode:

1. A model chooses a line of inquiry from the selected day's metrics.
2. The server queries the hourly timing of reports for the leading category in that chosen dimension.
3. It receives deterministic comparisons, the hourly follow-up and explicit evidence IDs.
4. It writes a brief using a strict output schema.
5. The server validates evidence references and caches the result by study evidence.

The default model matches the existing server setup, `gpt-5.6-sol`. Override it with `CIVIC_MODEL`. Authenticate the CLI in the service account before requesting briefs. Credentials stay on the server and must never be committed. See the [official non-interactive documentation](https://learn.chatgpt.com/docs/non-interactive-mode).

Model calls use a read-only sandbox, disabled shell and patch tools, an isolated temporary working directory, no user configuration, and no free-form public prompt. Each model call has a 100-second deadline and the process group is killed on timeout. Only one new brief runs at a time, with a global limit of 12 starts per hour. Existing briefs can be read without another model call. Generated prose may still contain mistakes; reference validation is not a factual guarantee.

## Freshness and reliability

The [NYC 311 dataset](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9) is published daily. This is not a real-time stream. The newest date with matching reports is withheld conservatively, but older records can still change.

The current check reads a recent 70-day window and replaces revised counts, including dates that no longer appear. It is cached for 30 minutes. Category evidence is cached for six hours. Historical snapshots refresh through the supplied daily systemd timer. The server reads the database on each historical request, so a sync does not require a restart. Database replacement is transactional.

The source client retries transient failures and rejects responses that reach the query row limit. Errors leave the saved study available. No fabricated fallback data is used. `NYC_OPEN_DATA_APP_TOKEN` is optional for public source requests.

## Verification

```bash
python3 -m unittest discover -s tests -v
node --check civic_signal/static/app.js
```

Browser checks use Playwright:

```bash
npm ci
npx playwright install chromium
CIVIC_URL=http://127.0.0.1:8012/ npm run test:browser
```

The browser test checks navigation, mobile overflow, data tables, exports and the evidence view. It does not start a paid model run. A real headless brief was also verified during deployment. Local screenshots and test output are stored under `artifacts/` and excluded from Git.

## Deployment

The server uses localhost port **8012**, separately from existing applications. The `deploy/` directory contains the systemd web service, daily sync service and timer, and a narrowly scoped nginx location. Adapt absolute paths and service account for another host. This host uses its existing authenticated service account for the headless integration.

```bash
systemctl status civic-signal.service
systemctl status civic-signal-sync.timer
journalctl -u civic-signal.service --since today
```

The scheduled refresh runs at 10:15 UTC with up to five minutes of jitter. The Python service listens privately on `127.0.0.1:8012`. The main website's Cloudflare Pages Function forwards `/civic-signal-agent/` requests to the existing `api.giriworks.com` backend. Its route implementation lives in the separate MyWebsiteHost repository. The API hostname is an internal upstream address; share the main site URL with visitors.

Health check: `/api/health`. Read endpoints: `/api/overview`, `/api/current`, `/api/evidence?day=YYYY-MM-DD`. Briefs start with `POST /api/brief` and a JSON `day`; poll the returned ID at `/api/brief/{id}`.

## Repository history

The project lives in [giridhar1103/Civic-Signal-Agent](https://github.com/giridhar1103/Civic-Signal-Agent). Its history preserves the original development commits and the repository initialization. The public site is served through [MyWebsiteHost](https://github.com/giridhar1103/MyWebsiteHost). No generated datasets, credentials, browser artifacts or model session logs belong in the repository.

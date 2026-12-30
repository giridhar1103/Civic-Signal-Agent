<p align="center">
  <img src="docs/images/hero.png" alt="Civic Signal: 90 days of Manhattan residential noise reports, with October 31 standing out at 624 reports against a baseline of 346" width="100%">
</p>

# Civic Signal

[![Project checks](https://github.com/giridhar1103/Civic-Signal-Agent/actions/workflows/checks.yml/badge.svg)](https://github.com/giridhar1103/Civic-Signal-Agent/actions/workflows/checks.yml)

Civic Signal reads New York City's 311 data and looks for days when Manhattan residents reported far more noise than usual. Pick one of those days and it shows which ZIP codes and which kinds of noise account for the change. It can also write a short research brief in which every finding links back to the numbers behind it.

**[Open the live app](https://giriworks.com/civic-signal-agent/)**

![Opening October 31 from the overview, then checking a finding in its brief against the source row](docs/images/demo.gif)

## One day, start to finish

Between September 29 and December 27, 2026, Manhattan logged 18,250 residential noise reports. Seven days passed the screen for an unusual rise. The busiest was Saturday, October 31.

| | October 31 | Eight earlier Saturdays |
| --- | ---: | ---: |
| All residential noise | **624** | 346 (median) |
| Loud Music/Party | **514** | 233.4 (mean) |
| Banging/Pounding | 68 | 69.1 (mean) |
| ZIP code 10003 | **64** | 14.8 (mean) |

So the rise was music and parties, while banging stayed where it normally is. The hourly query then shows when those reports came in.

![Loud Music/Party reports by hour on October 31, peaking at 118 at 11 pm against a mean of 39](docs/images/oct-31-hourly.png)

It was Halloween, which is the obvious guess. The app does not make that claim, because it has no event or weather data to test it with.

These figures were retrieved on December 29, 2026. The city can still revise them.

## A look around

**Overview.** Daily counts against the same-weekday baseline. Flagged days are marked in orange, and any point opens that day.

![Overview page with summary figures and the 90-day chart](docs/images/overview.png)

**Investigate a day.** Every ZIP code and problem detail compared with its own history, including the ones that fell.

![Evidence page for October 31, 2026 with ZIP code and problem detail tables](docs/images/evidence.png)

**Research brief.** Each finding carries the records it cites. This one came from a local run on December 29, 2026.

![Research brief for October 31 with two evidence records expanded](docs/images/brief.png)

<details>
<summary><b>On a phone</b></summary>
<br>

![Three phone views: overview, chart and evidence table](docs/images/mobile.png)

</details>

## How it works

![Architecture: a daily sync into SQLite, then evidence, an hourly follow-up and a checked brief for each day](docs/images/architecture.png)

**Finding unusual days.** Each day is compared with the median of the previous eight matching weekdays, so Saturdays are only judged against Saturdays. It is flagged when all three of these hold:

- at least 25% above the baseline
- at least 10 more reports than the baseline
- at least 3 robust scale units above it, where the unit is the largest of 1, 1.4826 × the median absolute deviation, and the square root of the baseline

**Explaining the change.** ZIP codes and problem details use the mean of those eight weekdays, so their changes add up. Rows with no value stay in the table as `Not recorded`.

**Writing a brief.** This part is a small [LangGraph](https://github.com/langchain-ai/langgraph) graph with four steps: choose, check timing, write, check. A model picks which breakdown deserves a closer look, the server pulls hourly timing for its top category, and a second call writes up to three findings. Each one has to cite evidence IDs from the supplied records, or the brief is rejected. The model never calculates the figures. Finished briefs are cached, only one is written at a time, and starts are capped at 12 an hour.

**Keeping dates honest.** The city publishes this data daily, so it is not live. The newest day may still be filling in and is held back. The app shows the source date and retrieval time next to the results.

## Run it locally

You need Python 3.11 or newer. There is no build step.

```bash
git clone https://github.com/giridhar1103/Civic-Signal-Agent.git
cd Civic-Signal-Agent
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m civic_signal sync
.venv/bin/python -m civic_signal serve
```

Open http://127.0.0.1:8012. `sync` downloads 210 days of daily counts into a local SQLite file.

The charts, evidence tables and exports work without a model. To write briefs, set `OPENAI_API_KEY` before starting the server.

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Lets the app write briefs. |
| `CIVIC_MODEL` | Model used for briefs. The default is `gpt-6-sol`. |
| `OPENAI_BASE_URL` | Optional. Another endpoint that accepts OpenAI API requests. |
| `NYC_OPEN_DATA_APP_TOKEN` | Optional app token for the city's API. |

<details>
<summary><b>API and deployment</b></summary>
<br>

| Endpoint | Returns |
| --- | --- |
| `GET /api/overview` | 90 days of counts, baselines and flags |
| `GET /api/current` | Latest eligible day, checked against the source |
| `GET /api/evidence?day=YYYY-MM-DD` | ZIP code and problem detail comparisons |
| `POST /api/brief` with `{"day": "YYYY-MM-DD"}` | Starts a brief and returns its ID |
| `GET /api/brief/{id}` | Progress or the finished brief |
| `GET /api/health` | Service status |

[`deploy/`](deploy) has example systemd units for the web service and the daily sync, plus an nginx location block. Change the paths and the service account to match your host.

</details>

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The unit tests cover the baseline and its thresholds, missing dates, revised source data, query escaping and the hourly comparison. One checks that later data cannot change an earlier day's result. The brief is tested from request to finished file against a stand-in model server, so no API key is needed.

Browser checks run against a local server that has been synced:

```bash
npm ci
npx playwright install chromium
CIVIC_URL=http://127.0.0.1:8012/ npm run test:browser
```

## Limits

- A 311 request is a report. Several can describe the same party, and plenty of noise is never reported.
- The screen is a rule of thumb. It gives no probability and makes no forecast.
- Weather, holidays and events are not tested, so the app can show where a rise came from but not why it happened.
- A missing date counts as zero reports, which would be wrong during an outage at the source.
- The reference check confirms that cited records exist. The wording is generated and can still misread them.
- The interface covers one study: residential noise in Manhattan. `sync` accepts `--borough` and `--complaint` for other experiments.

## Built with

Python, SQLite, plain JavaScript and CSS, the Socrata API behind NYC Open Data, LangGraph and LangChain with the OpenAI API for briefs, and Playwright for browser checks.

## Links

- [Live app](https://giriworks.com/civic-signal-agent/)
- [Project write-up](https://giriworks.com/project/10)
- [NYC 311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9), the source dataset

Built by [Giridhar Achuthananda](https://github.com/giridhar1103).

# Bzzoiro season tables and knockout results

Production publisher for Hooshball using Bzzoiro Football API v2, GitHub Actions and Telegram.

## Coverage

- Current season resolved dynamically from each competition's season dates.
- League tables: Premier League, La Liga, Serie A, Bundesliga and Ligue 1.
- Domestic cups: FA Cup, EFL Cup, Copa del Rey, Coppa Italia, DFB-Pokal and Coupe de France.
- UEFA: Champions League, Europa League and Conference League league-phase tables plus knockout rounds after the league phase.
- Existing Persian poster design and home-right RTL score ordering are retained.

## Publishing rules

### League tables

- Checks the current and previous Tehran calendar days on each run, so a missed run can be recovered.
- Converts Bzzoiro UTC event timestamps to Asia/Tehran before assigning a match to a day.
- A table is eligible only after all fixtures listed for that competition on that local date are terminal: finished or cancelled. A live, upcoming, unresolved or postponed fixture without a replacement keeps the table waiting.
- Each league/group table is checked at most once per local date.
- It publishes only if the standings fingerprint differs from the last successfully sent version. Unchanged tables are logged but not posted.

### Knockout rounds

- Each competition stage is treated as one round, such as all Round of 16 fixtures.
- A round is eligible only when every listed fixture in that stage is terminal and at least one match has finished.
- A changed final result produces an updated poster; identical results are skipped.
- Existing domestic early-round and UEFA pre-league qualification exclusions remain in place.

### Duplicate protection and logs

- state.json stores daily checks, pending deliveries and last successfully sent fingerprints.
- Before a Telegram send, a delivery is reserved and committed to the repository. After successful delivery, the state is committed again.
- A delivery left as pending is deliberately not retried automatically: Telegram may have accepted the image even if the runner lost the response. Check the channel and resolve the pending record before clearing it.
- Runs are serialized to prevent concurrent state writes.
- Every run uploads production_report.json, production_report.md and generated posters. Logs identify WAITING, NOT_DUE, UNCHANGED, SENT, PENDING, SKIPPED and ERROR states.

## Automation

The workflow runs every 30 minutes and can also be started manually. Its timezone for match-day grouping is Asia/Tehran, regardless of the GitHub runner's UTC clock.

Workflow file: .github/workflows/bzzoiro-standings-test.yml

## Required repository secrets

- BZZOIRO_API_KEY
- TELEGRAM_BOT_TOKEN
- TELEGRAM_CHAT_ID

The workflow needs contents: write to persist state.json between runs.

## Local run

Install requirements, set the three environment variables above, then run:

    python -m unittest discover -s tests -v
    python production.py

## Data-use note

Bzzoiro's current v4.0 licence (effective 1 October 2026) allows display within your own applications, websites and dashboards, but separately prohibits redistributing raw data in whole or substantial part as a standalone dataset, feed or database. It does not expressly settle whether a public Telegram channel is covered by the permitted display use. Obtain written confirmation from Bzzoiro before enabling public-channel publication. API access alone is not permission to redistribute the data.

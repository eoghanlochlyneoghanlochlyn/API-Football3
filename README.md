# Bzzoiro standings & cups test

A one-off GitHub Actions test for the 2025/26 season. It discovers competition and season IDs from Bzzoiro instead of hardcoding IDs, then renders the standings and knockout results as Hooshball-branded image posters and sends them to Telegram.

## Coverage

- League tables: Premier League, La Liga, Serie A, Bundesliga, Ligue 1
- Domestic cup knockout results: FA Cup and EFL Cup (Carabao Cup) in England, plus Copa del Rey, Coppa Italia, DFB-Pokal, and Coupe de France
- UEFA league-phase tables: Champions League, Europa League, Conference League
- UEFA knockout stages after the league phase, including the post-league playoff round; only preliminary/qualification stages before the league phase are excluded
- Domestic cup rounds start after the preliminary and first rounds
- Match posters use Persian right-to-left team order (home team on the right), while preserving home-away score order
- Two-legged knockout ties show each leg separately; the second leg also shows the aggregate score and penalty shootout result when present
- Persian competition, round, stage, season, and Telegram caption labels, using the project's shared translation values
- Standings rows use the API's zone type (and any supplied zone color) to distinguish European qualification, direct promotion, promotion playoffs, and relegation; the color legend appears below the table
- Telegram photo captions end with `🧠⚽️ @Hooshball`

## GitHub Actions secrets

Configure these repository secrets before running:

- `BZZOIRO_API_KEY`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Run **Bzzoiro season tables test** manually from Actions. The workflow does not run on a schedule. For the first test, set `TELEGRAM_CHAT_ID` to a private test chat, not the public Hooshball channel.

## Important data-use note

Bzzoiro's current data licence permits display in your own applications and dashboards, but prohibits redistributing raw data in whole or substantial part as a standalone dataset/feed/database. A public Telegram post containing full raw standings or extensive match data may fall into that prohibited category. Confirm that your intended Telegram publication is permitted before using this as a production publisher. This workflow is a test harness; it does not claim that public redistribution is licensed.

## Local run

```bash
pip install -r requirements.txt
export BZZOIRO_API_KEY="..."
export TELEGRAM_BOT_TOKEN="..."
export TELEGRAM_CHAT_ID="..."
python test_bzzoiro.py
```

The workflow runs syntax checks and regression tests before calling the API. The script writes `artifacts/test_report.json`, `artifacts/test_report.md`, and generated poster images under `artifacts/posters/`. Posters use the same dark navy/teal Hooshball visual identity as the existing football poster projects.

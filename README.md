# odds-data-pump

A small set of Python utilities and runners to collect, clean and persist sports betting odds and player prop data (NFL game lines and player props) into parquet datasets used by downstream models and analysis.

This repository focuses on ingesting raw odds data, transforming it into a stable parquet layout under `data/processed`, and providing small runner scripts to produce / refresh those datasets.

## Quick facts

- Language: Python
- Dependencies: pinned in `requirements.txt`
- Main entry points: `event_odds_runner.py`, `player_props_runner.py` and helpers under `src/`
- Data layout: raw files under `data/raw` and final parquet outputs under `data/processed`

## Install

1. Create and activate a virtual environment:

2. Install dependencies:

```
pip install -r requirements.txt
```

## Project structure (important files)

- `event_odds_runner.py` - top-level runner that processes event/game level odds into the processed dataset
- `player_props_runner.py` - top-level runner for player prop data
- `consts.py` - global constants used by the scripts
- `src/` - utility modules and alternative runners (`action_games_runner.py`, `action_props_runner.py`, `utils.py`)
- `data/raw/` - raw input data (organized by sport/year/day)
- `data/processed/football/nfl/` - final parquet datasets (game_lines and player_props)
- `requirements.txt` - Python dependencies

## Data layout

Example layout found in the repo:

- `data/raw/football/nfl/game_lines/<year>/<week>/...`  raw dumps per week
- `data/processed/football/nfl/game_lines/<year>.parquet`  compiled per-year parquet files
- `data/processed/football/nfl/player_props/<year>.parquet`  compiled player props per year

When adding new raw data, follow the same directory structure and re-run the appropriate runner to regenerate the processed parquet files.

## Usage

Run the runners from the repository root. 

## Odds capture time

Each pull saves its observed game lines or props to a separate Parquet file in
`data/raw/football/nfl/<kind>/<season>/<week>/observations/` before the runners
build their usual latest-line files. Captures keep the provider, event and book
IDs, market, line and price, the UTC fetch time (`observed_at`), and the provider's
scheduled start as seen in that pull (`kickoff`). An odds capture records what was
observable to this collector. The provider's schedule can differ from actual
kickoff, and archived quotes alone cannot establish independent forecast publication.

Use these commands from the repo root to report coverage and replay a cutoff offline.

```sh
python -m src.vintage --season 2026
python -m src.vintage --season 2026 --cutoff 2026-12-27T17:00:00Z --output replay.parquet
```

Coverage counts capture rows and distinct events by season, market kind and
vintage. Legacy processed files appear separately with unknown vintage because
their `last_updated` field does not carry trustworthy timezone and kickoff
evidence. A replay takes the latest capture per provider, event and book at or
before the cutoff, strictly before the captured schedule's kickoff. Rows with
unknown timing, in-play quotes and inferred opening lines stay out of replay.
After a reschedule, earlier observations retain the start time recorded on that
pull.

## Contributing

Open a PR with a clear description of changes. If adding data formats, include one small sample raw file and an automated test that the loader can parse it.


# Lead Enrichment Pipeline

A web app that accepts a CSV of companies, enriches each row using external data sources and multi-step AI processing, and emails the completed CSV back.

## Architecture

```
CSV Upload → Flask backend → Background thread
  ↓
  For each company (parallel, 3 at a time):
    1. Scrape website        → Firecrawl
    2. Google search results  → SerpAPI
    3. Recent news           → GNews
    4. AI Call 1: extract structured profile (industry, ICP, size, offering, news)
    5. AI Call 2: generate sales angles + risk signals from profile
  ↓
Write enriched CSV → Email via SendGrid
```

## Data Sources

| Source | What it provides |
|--------|-----------------|
| Firecrawl | Clean text from company websites |
| SerpAPI | Google search snippets and context |
| GNews | Recent news headlines and summaries |
| GPT-4o-mini | Structured extraction + sales intelligence |

## Running Locally

```bash
pip install -r requirements.txt
cp .env.example .env   # add your keys
python app.py
```

Then open `http://localhost:5000`.

## Deploying

Hosted on Render. Start command:

```
gunicorn app:app --bind 0.0.0.0:$PORT
```

Set environment variables in the Render dashboard.

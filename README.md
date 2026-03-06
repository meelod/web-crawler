# WebCrawler - Analogous Document Discovery

A prototype tool that discovers all versions of a recurring document or report from a given source URL.

## Setup

### Prerequisites
- [uv](https://docs.astral.sh/uv/) (Python package manager) - `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Node.js 18+

### Backend
```bash
cd backend
uv venv --python 3.12
uv pip install -e "."

# Create .env with your Gemini API key
cp .env.example .env
# Edit .env: GEMINI_API_KEY=...

# Run
.venv/bin/uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

The frontend runs at `http://localhost:5173` and proxies API calls to the backend at `http://localhost:8000`.

## Architecture

```
React Frontend (Vite + TS) → FastAPI Backend (Python)
        ↕ SSE                       ↓
   Live progress         Pipeline Orchestrator
                         ├── Crawler (httpx)
                         ├── Analyzer (Gemini API)
                         └── Aggregator (dedupe, rank)
```

### Pipeline Stages

1. **Crawl** - Fetch the seed URL with httpx; extract links. Discovery strategies:
   - Year sibling URLs (if path contains a year): generate other years, HEAD-check.
   - Archive/listing links: score by keywords, follow top 5.
   - Parent path listing: walk up URL path, keep parents with 3+ PDF links.
   - Site search when a title hint is provided (detect form, try common query params).

2. **Filter** - Same-domain only; heuristic score (path, report keywords, year, full-edition cues; penalties for section/table URLs). Keep top `max_candidates`.

3. **Analyze Seed** - One representative document (seed PDF or page): extract text from PDF or send PDF bytes to Gemini; or use page HTML / URL+title. Get `SeriesIdentity` (series name, publisher, recurrence, key topics, naming patterns).

4. **Match Candidates** - Batch only: send candidates in chunks (URL + anchor + context) to Gemini. LLM returns is_match, confidence, reasoning per candidate. No PDF download in this step.

5. **Aggregate** - Drop low confidence; deduplicate by URL; fill missing dates from URL; sort by date then confidence.

### Key Design Decisions

**Crawl**: Direct PDF vs HTML seed; year siblings, archive links, parent listings, site search. No BFS and no Playwright (httpx only).

**Filter**: Deterministic pre-filter so the LLM sees a bounded, relevance-biased set.

**Match**: Single-tier batch matching; prompt instructs LLM to treat naming variation across years as same series.

**Rate limiting**: Per-domain delay between requests. SSE streams progress and partial results to the frontend.

## Example Usage

| Input | Expected Behavior |
|-------|------------------|
| `https://www.eia.gov/totalenergy/data/monthly/` | Finds all Monthly Energy Review PDFs |
| `https://www.nbim.no/en/news-and-insights/reports/2024/annual-report-2024` | Discovers annual reports from other years via URL sibling generation |
| Title: "The Demographic Outlook" + `https://www.cbo.gov` | Uses site search (if form detected) to find CBO demographic outlook reports |
| `https://files.customs.gov.vn/CustomsCMS/...pdf` | Starts from a direct PDF, probes parent directories for sibling reports |

## Project Structure

```
backend/
  app/
    main.py              # FastAPI app
    config.py            # Environment settings
    models.py            # Pydantic models
    api/routes.py        # REST + SSE endpoints
    crawler/             # Web crawling and link extraction
    analyzer/            # Gemini LLM integration
    aggregator/          # Result scoring and deduplication
    pipeline/            # Orchestrates the full discovery workflow
    utils/               # HTTP client, PDF tools, URL helpers
frontend/
  src/
    App.tsx              # Main app
    hooks/useDiscovery.ts # SSE streaming hook
    components/          # SearchForm, ProgressIndicator, ResultCard, ResultsList
```

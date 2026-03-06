from pathlib import Path

from pydantic_settings import BaseSettings


ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    # Gemini API key used for seed analysis and candidate matching.
    gemini_api_key: str = ""
    # Primary model used for all Gemini calls.
    gemini_model: str = "gemini-2.5-flash"
    # Optional comma-separated fallback models used when primary retries are exhausted.
    gemini_fallback_models: str = ""
    # Enables explicit [TRACE ...] terminal prints for interview/debug visibility.
    trace_enabled: bool = True
    # Maximum BFS depth when following same-domain page links.
    max_crawl_depth: int = 2
    # Hard cap on total fetched pages in one discovery run.
    max_pages: int = 20
    # Number of top-scored links forwarded to Gemini matching.
    max_candidates: int = 50
    # Cap on additional links collected by expansion strategies after seed extraction.
    max_links: int = 200
    # Minimum delay between requests to the same domain (politeness + rate protection).
    request_delay_seconds: float = 0.5

    model_config = {
        "env_file": str(ENV_FILE),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()

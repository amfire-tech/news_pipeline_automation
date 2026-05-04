from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── News Sources ───────────────────────────────────────
    newsapi_key: str = ""
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = "NewsPipeline/1.0"

    # ── Database ───────────────────────────────────────────
    database_url: str = "sqlite:///./data/news.db"

    # ── Pipeline ───────────────────────────────────────────
    scheduler_interval_minutes: int = 30
    max_stories_per_run: int = 100
    min_credibility_score: int = 40

    # ── Geographic Focus ───────────────────────────────────
    # Comma-separated ISO 3166-1 alpha-2 country codes, e.g. "IN,US,GB"
    geo_countries: str = "IN"
    # Comma-separated Google Trends sub-region codes, e.g. "IN-MH,IN-DL,IN-KA"
    geo_states: str = "IN-MH,IN-DL,IN-KA,IN-TN,IN-GJ"

    # ── Logging ────────────────────────────────────────────
    log_level: str = "INFO"

    @property
    def countries_list(self) -> list[str]:
        return [c.strip().upper() for c in self.geo_countries.split(",")
                if c.strip() and c.strip().upper() != "GLOBAL"]

    @property
    def states_list(self) -> list[str]:
        return [s.strip().upper() for s in self.geo_states.split(",") if s.strip()]

    @property
    def secret_values(self) -> list[str]:
        """Returns all secret strings so the logger can redact them."""
        return [
            v for v in [
                self.newsapi_key,
                self.reddit_client_id,
                self.reddit_client_secret,
            ]
            if v and len(v) > 4
        ]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached singleton — raises clearly on missing/invalid values."""
    return Settings()

import requests
from datetime import datetime, timezone
from dateutil import parser as dateparser

from ..utils.base import BaseSource, RawStory
from ..config.settings import get_settings
from ..utils.rate_limiter import get_limiter
from ..utils.retry import with_retry

NEWSAPI_URL = "https://newsapi.org/v2/top-headlines"
# Free tier: 100 req/day. Cap per-run to 2 countries to stay safe.
MAX_COUNTRIES_PER_RUN = 2


class NewsAPISource(BaseSource):
    name = "newsapi"

    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()
        self.limiter = get_limiter("newsapi")

    def fetch(self) -> list[RawStory]:
        if not self.settings.newsapi_key:
            self.logger.warning("NEWSAPI_KEY not set — skipping NewsAPI source.")
            return []

        countries = self.settings.countries_list[:MAX_COUNTRIES_PER_RUN]
        if not countries:
            countries = ["IN"]

        all_stories: list[RawStory] = []
        for country in countries:
            try:
                batch = self._fetch_headlines(country)
                all_stories.extend(batch)
            except Exception as exc:
                self.logger.error(f"NewsAPI fetch failed for {country}: {exc}")

        self.logger.info(f"NewsAPI: {len(all_stories)} articles across {len(countries)} countries")
        return all_stories

    @with_retry(max_attempts=3, base_delay=2.0, circuit_name="newsapi")
    def _fetch_headlines(self, country: str) -> list[RawStory]:
        self.limiter.acquire()

        params: dict = {
            "apiKey": self.settings.newsapi_key,
            "pageSize": 50,
            "language": "en",
            "country": country.lower(),
        }

        resp = requests.get(NEWSAPI_URL, params=params, timeout=15)
        resp.raise_for_status()
        articles = resp.json().get("articles", [])

        # Fallback: country returned nothing — try global (language=en only)
        if not articles:
            self.logger.info(f"NewsAPI: no results for country={country}, retrying without country filter")
            self.limiter.acquire()
            fallback = {
                "apiKey": self.settings.newsapi_key,
                "pageSize": 50,
                "language": "en",
            }
            resp2 = requests.get(NEWSAPI_URL, params=fallback, timeout=15)
            resp2.raise_for_status()
            articles = resp2.json().get("articles", [])
            # Global fallback — country is unknown
            country = ""

        stories: list[RawStory] = []
        for art in articles:
            title = (art.get("title") or "").strip()
            url   = (art.get("url") or "").strip()
            if not title or not url or title == "[Removed]":
                continue

            pub_raw = art.get("publishedAt")
            try:
                published_at = dateparser.parse(pub_raw) if pub_raw else datetime.now(timezone.utc)
            except Exception:
                published_at = datetime.now(timezone.utc)

            stories.append(RawStory(
                title=title,
                url=url,
                source_name=art.get("source", {}).get("name", self.name),
                published_at=published_at,
                summary=art.get("description") or "",
                author=art.get("author") or "",
                image_url=art.get("urlToImage") or "",
                country=country,
                geo_region="",
                extra={"content_preview": (art.get("content") or "")[:200]},
            ))

        self.logger.info(f"NewsAPI: {len(stories)} articles (country={country or 'global'})")
        return stories

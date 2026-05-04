import time
from datetime import datetime, timezone

from ..utils.base import BaseSource, RawStory
from ..config.settings import get_settings
from ..utils.rate_limiter import get_limiter
from ..utils.retry import with_retry

TRENDS_RSS_URL = "https://trends.google.com/trending/rss"


class GoogleTrendsSource(BaseSource):
    name = "google_trends"

    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()
        self.limiter = get_limiter("google_trends")

    def fetch(self) -> list[RawStory]:
        geos = self.settings.countries_list + self.settings.states_list
        if not geos:
            geos = ["IN"]

        all_stories: list[RawStory] = []
        for geo in geos:
            try:
                batch = self._fetch_trends_for_geo(geo)
                all_stories.extend(batch)
                if len(geos) > 1:
                    time.sleep(0.5)  # be respectful with multiple geo requests
            except Exception as exc:
                self.logger.warning(f"GoogleTrends: geo={geo} failed: {exc}")

        self.logger.info(f"GoogleTrends: {len(all_stories)} stories across {len(geos)} geos")
        return all_stories

    @with_retry(max_attempts=3, base_delay=2.0, circuit_name="google_trends")
    def _fetch_trends_for_geo(self, geo: str) -> list[RawStory]:
        try:
            import feedparser
        except ImportError:
            self.logger.error("feedparser not installed — run: pip install feedparser")
            return []

        self.limiter.acquire()
        url = f"{TRENDS_RSS_URL}?geo={geo}"
        feed = feedparser.parse(url)

        if feed.bozo and not feed.entries:
            raise RuntimeError(f"Google Trends RSS parse error for {geo}: {feed.bozo_exception}")

        # Derive country from geo code (e.g. "IN-MH" → "IN", "US" → "US")
        country = geo.split("-")[0] if geo else ""

        stories: list[RawStory] = []
        for rank, entry in enumerate(feed.entries, start=1):
            title = (entry.get("title") or "").strip()
            if not title:
                continue

            link = (entry.get("link") or "").strip()
            if not link:
                link = f"https://www.google.com/search?q={title.replace(' ', '+')}"

            summary = entry.get("summary") or entry.get("ht_news_item_snippet") or ""

            approx_traffic = getattr(entry, "ht_approx_traffic", "")
            if not approx_traffic:
                for tag in entry.get("tags", []):
                    if "approx_traffic" in str(tag.get("term", "")):
                        approx_traffic = tag["term"]
                        break

            stories.append(RawStory(
                title=title,
                url=link,
                source_name=self.name,
                published_at=datetime.now(timezone.utc),
                summary=str(summary)[:500],
                image_url="",
                country=country,
                geo_region=geo if "-" in geo else "",
                trending_rank=rank,
                extra={"approx_traffic": str(approx_traffic), "geo": geo},
            ))

        self.logger.info(f"GoogleTrends: {len(stories)} trending topics (geo={geo})")
        return stories

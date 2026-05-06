"""
scrapers/base.py (FIXED) — Robust price parsing, validation, and debug logging
"""
import aiohttp
import asyncio
import random
import re
from abc import ABC, abstractmethod

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36",
]

BASE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-IN,en-GB;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Cache-Control": "max-age=0",
    "DNT": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
    "Connection": "keep-alive",
}


class BaseScraper(ABC):
    site_name: str = ""
    base_url: str = ""
    timeout: int = 15
    debug: bool = False

    def _headers(self):
        """Return headers with random user-agent."""
        return {
            **BASE_HEADERS,
            "User-Agent": random.choice(USER_AGENTS),
        }

    async def fetch_html(self, url: str, session: aiohttp.ClientSession, retries: int = 3) -> str | None:
        """
        Fetch HTML with aggressive retries, exponential backoff, and user-agent rotation.
        """
        for attempt in range(retries + 1):
            try:
                if attempt > 0:
                    wait_time = 2 ** attempt
                    if self.debug:
                        print(f"[{self.site_name}] Retry {attempt}/{retries}, waiting {wait_time}s")
                    await asyncio.sleep(wait_time)
                
                headers = self._headers()
                
                async with session.get(
                    url, 
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                    ssl=False, 
                    allow_redirects=True,
                ) as resp:
                    if resp.status == 200:
                        html = await resp.text(errors="replace")
                        if html and len(html) > 500:
                            if self.debug:
                                print(f"[{self.site_name}] Fetched {len(html)} chars")
                            return html
                        else:
                            if self.debug:
                                print(f"[{self.site_name}] HTML too short ({len(html)} chars)")
                    elif resp.status in (403, 429):
                        print(f"[{self.site_name}] Rate limited (HTTP {resp.status}), attempt {attempt+1}/{retries+1}")
                    else:
                        if self.debug:
                            print(f"[{self.site_name}] HTTP {resp.status}")
                        
            except asyncio.TimeoutError:
                print(f"[{self.site_name}] Timeout attempt {attempt+1}/{retries+1}")
            except Exception as e:
                print(f"[{self.site_name}] Exception: {type(e).__name__}: {str(e)[:100]}")
        
        print(f"[{self.site_name}] Failed to fetch after {retries+1} attempts")
        return None

    def parse_price(self, raw: str) -> float:
        """
        Robust price parsing from various formats.
        Handles: "₹10,000.50", "10000", "$99.99", "Price: ₹5000", etc.
        """
        if not raw:
            return 0.0
        
        raw_str = str(raw).strip()
        if not raw_str:
            return 0.0
        
        # Remove currency symbols, commas, and whitespace
        cleaned = re.sub(r'[₹\u20b9$£€,\s]', '', raw_str)
        
        # Extract first number (handles ranges, descriptive text, etc.)
        match = re.search(r'(\d+(?:\.\d{1,2})?)', cleaned)
        
        if match:
            try:
                price_str = match.group(1)
                price = float(price_str)
                
                # Sanity checks: price should be positive and reasonable
                if 0 < price < 100000000:
                    if self.debug:
                        print(f"[{self.site_name}] Parsed price {price} from '{raw_str}'")
                    return price
                else:
                    if self.debug:
                        print(f"[{self.site_name}] Price {price} out of range")
            except ValueError:
                pass
        
        # Debug: log failures
        print(f"[{self.site_name}] ⚠️  Could not parse price from: '{raw_str[:100]}'")
        return 0.0

    def _get_valid_text(self, element) -> str | None:
        """
        Extract and validate text from BeautifulSoup element.
        Returns text if valid and non-empty, None otherwise.
        """
        if not element:
            return None
        
        text = element.get_text(strip=True) if hasattr(element, 'get_text') else str(element).strip()
        
        if text and len(text.strip()) > 0:
            return text
        
        return None

    @abstractmethod
    async def search(self, query: str, session: aiohttp.ClientSession) -> list[dict]: ...

    @abstractmethod
    async def scrape_product(self, url: str, session: aiohttp.ClientSession) -> dict: ...

    def _result(self, **kwargs) -> dict:
        """Build standardized result dictionary."""
        return {
            "site": self.site_name,
            "title": kwargs.get("title", ""),
            "price": kwargs.get("price", 0),
            "original_price": kwargs.get("original_price", 0),
            "rating": kwargs.get("rating", 0),
            "reviews": kwargs.get("reviews", ""),
            "link": kwargs.get("link", ""),
            "delivery": kwargs.get("delivery", ""),
            "delivery_date": kwargs.get("delivery_date", ""),
            "image": kwargs.get("image", ""),
            "search_title": kwargs.get("search_title", kwargs.get("title", "")),
            "in_stock": kwargs.get("in_stock", True),
            "is_mock": kwargs.get("is_mock", False),
        }

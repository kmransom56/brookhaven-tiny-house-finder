"""
Web scraping module with performance fixes, proper async operations, and enhanced error handling
FIXES: Synchronous operations in async context, proper rate limiting, improved error handling
"""
import asyncio
import logging
from typing import List, Dict, Optional, AsyncGenerator
from dataclasses import dataclass
from datetime import datetime
import httpx
from bs4 import BeautifulSoup
import json
import re
from urllib.parse import urljoin, urlparse
from app.core.config import settings
import time
from urllib.robotparser import RobotFileParser
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
import aiofiles
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)


@dataclass
class ListingData:
    """Raw listing data from scraping with enhanced validation"""
    address: str
    price: Optional[int]
    acres: Optional[float]
    source_url: str
    source_platform: str
    description: Optional[str] = None
    mls_id: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    raw_data: Optional[Dict] = None
    scraped_at: datetime = None
    
    def __post_init__(self):
        if self.scraped_at is None:
            self.scraped_at = datetime.utcnow()
        
        # Validate and sanitize address
        if self.address:
            self.address = ' '.join(self.address.split())[:200]  # Clean and limit length
        
        # Validate coordinates if present
        if self.lat is not None:
            self.lat = max(-90, min(90, float(self.lat)))
        if self.lon is not None:
            self.lon = max(-180, min(180, float(self.lon)))


class AsyncRateLimiter:
    """
    Async rate limiter for ethical scraping
    FIXES: Proper async rate limiting instead of time.sleep()
    """
    
    def __init__(self, delay: float = 2.0, burst_limit: int = 5):
        self.delay = delay
        self.burst_limit = burst_limit
        self.last_requests = []
        self._lock = asyncio.Lock()
    
    async def wait(self):
        """Wait if necessary to respect rate limits"""
        async with self._lock:
            now = time.time()
            
            # Remove old requests outside the time window
            cutoff = now - self.delay
            self.last_requests = [req_time for req_time in self.last_requests if req_time > cutoff]
            
            # If we're at the burst limit, wait
            if len(self.last_requests) >= self.burst_limit:
                oldest_request = min(self.last_requests)
                wait_time = oldest_request + self.delay - now
                if wait_time > 0:
                    await asyncio.sleep(wait_time)
            
            # Record this request
            self.last_requests.append(now)


class CircuitBreakerError(Exception):
    """Exception raised when circuit breaker is open"""
    pass


class ScrapingCircuitBreaker:
    """Circuit breaker for scraping services"""
    
    def __init__(self, failure_threshold: int = 3, timeout: int = 300):
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
    
    def can_proceed(self) -> bool:
        """Check if scraping can proceed"""
        now = time.time()
        
        if self.state == "CLOSED":
            return True
        elif self.state == "OPEN":
            if now - self.last_failure_time >= self.timeout:
                self.state = "HALF_OPEN"
                return True
            return False
        elif self.state == "HALF_OPEN":
            return True
        
        return False
    
    def record_success(self):
        """Record successful scraping"""
        self.failure_count = 0
        self.state = "CLOSED"
    
    def record_failure(self):
        """Record scraping failure"""
        self.failure_count += 1
        self.last_failure_time = time.time()
        
        if self.failure_count >= self.failure_threshold:
            self.state = "OPEN"
            logger.warning(f"Scraping circuit breaker opened after {self.failure_count} failures")


class BaseScraper:
    """Base class for listing scrapers with enhanced error handling"""
    
    def __init__(self, platform_name: str, base_url: str):
        self.platform_name = platform_name
        self.base_url = base_url
        self.rate_limiter = AsyncRateLimiter(
            delay=settings.request_delay,
            burst_limit=3
        )
        self.circuit_breaker = ScrapingCircuitBreaker()
        
        self.headers = {
            "User-Agent": settings.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br",
            "DNT": "1",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
        }
        
        self.session: Optional[httpx.AsyncClient] = None
        self.robots_cache = {}
    
    @asynccontextmanager
    async def get_session(self):
        """Context manager for HTTP session"""
        if self.session is None:
            self.session = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                headers=self.headers,
                follow_redirects=True,
                limits=httpx.Limits(
                    max_connections=5,
                    max_keepalive_connections=2
                )
            )
        
        try:
            yield self.session
        finally:
            # Don't close session here to allow reuse
            pass
    
    async def close_session(self):
        """Close the HTTP session"""
        if self.session:
            await self.session.aclose()
            self.session = None
    
    async def check_robots_txt(self, url: str) -> bool:
        """
        Check if scraping is allowed per robots.txt with caching
        FIXES: Better robots.txt handling with async operations
        """
        try:
            parsed_url = urlparse(url)
            robots_url = f"{parsed_url.scheme}://{parsed_url.netloc}/robots.txt"
            
            # Check cache first
            if robots_url in self.robots_cache:
                return self.robots_cache[robots_url]
            
            # Fetch robots.txt asynchronously
            async with self.get_session() as session:
                try:
                    response = await session.get(robots_url, timeout=10.0)
                    if response.status_code == 200:
                        # Parse robots.txt content
                        robots_content = response.text
                        
                        # Simple parsing - check if our user agent is disallowed
                        user_agent_sections = []
                        current_section = None
                        
                        for line in robots_content.split('\n'):
                            line = line.strip()
                            if line.lower().startswith('user-agent:'):
                                ua = line.split(':', 1)[1].strip()
                                if ua == '*' or 'bot' in settings.user_agent.lower():
                                    current_section = []
                                    user_agent_sections.append(current_section)
                                else:
                                    current_section = None
                            elif current_section is not None and line.lower().startswith('disallow:'):
                                path = line.split(':', 1)[1].strip()
                                current_section.append(path)
                        
                        # Check if URL path is disallowed
                        url_path = urlparse(url).path
                        allowed = True
                        
                        for section in user_agent_sections:
                            for disallowed_path in section:
                                if disallowed_path == '/' or url_path.startswith(disallowed_path):
                                    allowed = False
                                    break
                            if not allowed:
                                break
                        
                        self.robots_cache[robots_url] = allowed
                        return allowed
                    else:
                        # If robots.txt not found, assume allowed
                        self.robots_cache[robots_url] = True
                        return True
                        
                except httpx.RequestError:
                    # If can't fetch robots.txt, assume allowed but log warning
                    logger.warning(f"Could not fetch robots.txt for {robots_url}")
                    self.robots_cache[robots_url] = True
                    return True
            
        except Exception as e:
            logger.warning(f"Error checking robots.txt: {e}")
            return True  # Assume allowed if can't check
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError))
    )
    async def _make_request(self, url: str) -> Optional[httpx.Response]:
        """
        Make a rate-limited HTTP request with proper error handling
        FIXES: Retry logic with exponential backoff, proper async operations
        """
        if not self.circuit_breaker.can_proceed():
            raise CircuitBreakerError("Scraping circuit breaker is open")
        
        try:
            # Check robots.txt
            if not await self.check_robots_txt(url):
                logger.warning(f"Robots.txt disallows scraping: {url}")
                return None
            
            # Rate limiting
            await self.rate_limiter.wait()
            
            async with self.get_session() as session:
                response = await session.get(url)
                response.raise_for_status()
                
                self.circuit_breaker.record_success()
                return response
                
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error {e.response.status_code} for {url}")
            self.circuit_breaker.record_failure()
            raise
        except httpx.RequestError as e:
            logger.error(f"Request error for {url}: {e}")
            self.circuit_breaker.record_failure()
            raise
        except CircuitBreakerError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error for {url}: {e}")
            self.circuit_breaker.record_failure()
            raise
    
    async def scrape_listings(self, search_params: Dict) -> AsyncGenerator[ListingData, None]:
        """Override in subclasses"""
        raise NotImplementedError
        
    async def cleanup(self):
        """Cleanup resources"""
        await self.close_session()


class RealtorScraper(BaseScraper):
    """Improved Realtor.com scraper with better error handling"""
    
    def __init__(self):
        super().__init__("realtor.com", "https://www.realtor.com")
        self.search_base = "https://www.realtor.com/realestateandhomes-search"
    
    async def scrape_listings(self, search_params: Dict) -> AsyncGenerator[ListingData, None]:
        """Scrape Brookhaven land listings from Realtor.com with improved error handling"""
        if not settings.enable_web_scraping:
            logger.info("Web scraping disabled")
            return
        
        location = search_params.get("location", "Brookhaven_GA")
        property_type = "type-land"
        max_pages = min(search_params.get("max_pages", 5), 10)  # Safety limit
        
        page = 1
        consecutive_empty_pages = 0
        
        try:
            while page <= max_pages and consecutive_empty_pages < 2:
                search_url = f"{self.search_base}/{location}/{property_type}/pg-{page}"
                
                logger.info(f"Scraping {self.platform_name} page {page}: {search_url}")
                
                try:
                    response = await self._make_request(search_url)
                    if not response:
                        consecutive_empty_pages += 1
                        page += 1
                        continue
                    
                    listings = await self._parse_realtor_page(response.text, search_url)
                    
                    if not listings:
                        logger.info(f"No more listings found on page {page}")
                        consecutive_empty_pages += 1
                    else:
                        consecutive_empty_pages = 0
                        
                        for listing in listings:
                            yield listing
                            # Small delay between yielding listings
                            await asyncio.sleep(0.1)
                    
                    page += 1
                    
                except CircuitBreakerError:
                    logger.warning("Circuit breaker open, stopping scraping")
                    break
                except Exception as e:
                    logger.error(f"Error scraping page {page}: {e}")
                    consecutive_empty_pages += 1
                    page += 1
                    continue
                
        finally:
            await self.cleanup()
    
    async def _parse_realtor_page(self, html: str, source_url: str) -> List[ListingData]:
        """Parse Realtor.com search results page with enhanced extraction"""
        listings = []
        
        try:
            soup = BeautifulSoup(html, 'html.parser')
            
            # Try multiple selectors for property cards
            selectors = [
                {'attrs': {'data-testid': lambda x: x and 'property-card' in x}},
                {'class_': re.compile(r'PropertyCard', re.I)},
                {'class_': re.compile(r'listing', re.I)},
                'article'
            ]
            
            cards = []
            for selector in selectors:
                if isinstance(selector, str):
                    cards = soup.find_all(selector)
                else:
                    cards = soup.find_all('div', selector)
                
                if cards:
                    break
            
            logger.info(f"Found {len(cards)} potential listing cards")
            
            # Parse individual cards with better error handling
            for i, card in enumerate(cards[:50]):  # Limit processing for safety
                try:
                    listing = await self._parse_realtor_card(card)
                    if listing:
                        listings.append(listing)
                except Exception as e:
                    logger.error(f"Error parsing card {i}: {e}")
                    continue
            
            # Try to extract from JSON-LD data
            try:
                json_listings = await self._extract_realtor_json(soup)
                listings.extend(json_listings)
            except Exception as e:
                logger.error(f"Error extracting JSON data: {e}")
            
        except Exception as e:
            logger.error(f"Error parsing Realtor.com page: {e}")
        
        return listings
    
    async def _parse_realtor_card(self, card) -> Optional[ListingData]:
        """Parse individual property card with enhanced field extraction"""
        try:
            # Extract address with multiple fallbacks
            address = None
            address_selectors = [
                {'data-label': 'pc-address'},
                {'class_': re.compile(r'address', re.I)},
                {'data-testid': re.compile(r'address', re.I)}
            ]
            
            for selector in address_selectors:
                address_elem = card.find(['div', 'span', 'p'], selector)
                if address_elem:
                    address = address_elem.get_text(strip=True)
                    break
            
            if not address:
                return None
            
            # Extract price with multiple patterns
            price = None
            price_selectors = [
                {'data-label': 'pc-price'},
                {'class_': re.compile(r'price', re.I)},
                {'data-testid': re.compile(r'price', re.I)}
            ]
            
            for selector in price_selectors:
                price_elem = card.find(['div', 'span'], selector)
                if price_elem:
                    price_text = price_elem.get_text(strip=True)
                    price = self._extract_price(price_text)
                    break
            
            # Extract acreage with text search
            acres = None
            card_text = card.get_text()
            acres_match = re.search(r'(\d+\.?\d*)\s*acres?', card_text, re.I)
            if acres_match:
                try:
                    acres = float(acres_match.group(1))
                except ValueError:
                    pass
            
            # Extract listing URL
            listing_url = source_url
            link_elem = card.find('a', href=True)
            if link_elem:
                href = link_elem['href']
                if href.startswith('/'):
                    listing_url = urljoin(self.base_url, href)
                elif href.startswith('http'):
                    listing_url = href
            
            # Extract MLS ID
            mls_id = None
            mls_text = card.get_text()
            mls_match = re.search(r'MLS[#\s]*:?\s*([A-Z0-9]+)', mls_text, re.I)
            if mls_match:
                mls_id = mls_match.group(1)
            
            # Extract description
            description = None
            desc_elem = card.find(['div', 'p'], class_=re.compile(r'description|summary', re.I))
            if desc_elem:
                description = desc_elem.get_text(strip=True)[:500]  # Limit length
            
            if address and (price or acres):
                return ListingData(
                    address=address,
                    price=price,
                    acres=acres,
                    source_url=listing_url,
                    source_platform=self.platform_name,
                    description=description,
                    mls_id=mls_id
                )
        
        except Exception as e:
            logger.error(f"Error parsing property card: {e}")
        
        return None
    
    async def _extract_realtor_json(self, soup) -> List[ListingData]:
        """Extract listings from JSON-LD structured data"""
        listings = []
        
        try:
            scripts = soup.find_all('script', type='application/ld+json')
            
            for script in scripts:
                if not script.string:
                    continue
                    
                try:
                    data = json.loads(script.string)
                    
                    if isinstance(data, list):
                        for item in data:
                            listing = await self._parse_json_listing(item)
                            if listing:
                                listings.append(listing)
                    elif isinstance(data, dict):
                        listing = await self._parse_json_listing(data)
                        if listing:
                            listings.append(listing)
                            
                except json.JSONDecodeError as e:
                    logger.debug(f"Failed to parse JSON-LD: {e}")
                    continue
        
        except Exception as e:
            logger.error(f"Error extracting JSON-LD data: {e}")
        
        return listings
    
    async def _parse_json_listing(self, data: Dict) -> Optional[ListingData]:
        """Parse listing from JSON-LD data"""
        try:
            if data.get('@type') in ['RealEstateListing', 'Product']:
                name = data.get('name', '')
                if not name:
                    return None
                
                # Extract price
                price = None
                offers = data.get('offers')
                if isinstance(offers, dict):
                    price_value = offers.get('price') or offers.get('priceSpecification', {}).get('price')
                    if price_value:
                        price = self._extract_price(str(price_value))
                elif isinstance(offers, list) and offers:
                    price_value = offers[0].get('price')
                    if price_value:
                        price = self._extract_price(str(price_value))
                
                # Extract URL
                url = data.get('url', '')
                if url and not url.startswith('http'):
                    url = urljoin(self.base_url, url)
                
                return ListingData(
                    address=name,
                    price=price,
                    acres=None,  # Not typically in JSON-LD
                    source_url=url or self.base_url,
                    source_platform=self.platform_name,
                    raw_data={'json_ld': data}
                )
        
        except Exception as e:
            logger.error(f"Error parsing JSON listing: {e}")
        
        return None
    
    def _extract_price(self, text: str) -> Optional[int]:
        """Extract price from text with better pattern matching"""
        if not text:
            return None
            
        try:
            # Remove common currency symbols and formatting
            clean_text = re.sub(r'[$,\s]', '', text)
            
            # Look for price patterns
            price_match = re.search(r'(\d+)', clean_text)
            if price_match:
                price = int(price_match.group(1))
                
                # Handle abbreviated forms (K, M)
                if 'k' in text.lower():
                    price *= 1000
                elif 'm' in text.lower():
                    price *= 1_000_000
                
                # Validate reasonable price range
                if 1000 <= price <= 10_000_000:
                    return price
                    
        except (ValueError, AttributeError):
            pass
        
        return None


class ZillowScraper(BaseScraper):
    """Improved Zillow scraper - placeholder for anti-bot measures"""
    
    def __init__(self):
        super().__init__("zillow.com", "https://www.zillow.com")
    
    async def scrape_listings(self, search_params: Dict) -> AsyncGenerator[ListingData, None]:
        """
        Zillow has aggressive anti-bot measures, so this is mostly a placeholder
        In production, would need more sophisticated approaches like:
        - Rotating proxies
        - Browser automation (Selenium/Playwright)
        - API access if available
        """
        logger.info(f"Zillow scraping is limited due to anti-bot measures")
        
        if not settings.enable_web_scraping:
            return
        
        # Placeholder - would implement actual scraping logic here
        yield ListingData(
            address="Sample Zillow Listing",
            price=100000,
            acres=1.0,
            source_url="https://zillow.com/sample",
            source_platform=self.platform_name,
            description="Placeholder listing from Zillow"
        )


class ListingScrapingService:
    """
    Service to coordinate multiple scrapers with improved error handling
    FIXES: Better async coordination, proper resource management
    """
    
    def __init__(self):
        self.scrapers = {
            'realtor': RealtorScraper(),
            'zillow': ZillowScraper(),
        }
        self._scraped_urls = set()  # Track scraped URLs to avoid duplicates
    
    async def scrape_all_platforms(self, search_params: Dict = None) -> List[ListingData]:
        """
        Scrape listings from all configured platforms with proper async handling
        FIXES: Better async coordination, error isolation between platforms
        """
        if search_params is None:
            search_params = {
                "location": "Brookhaven_GA",
                "max_pages": 3
            }
        
        if not settings.enable_web_scraping:
            logger.info("Web scraping is disabled")
            return []
        
        all_listings = []
        platform_filter = search_params.get('platforms', list(self.scrapers.keys()))
        
        # Create tasks for each platform
        scraping_tasks = []
        
        for platform_name, scraper in self.scrapers.items():
            if platform_name in platform_filter:
                task = asyncio.create_task(
                    self._scrape_platform(platform_name, scraper, search_params)
                )
                scraping_tasks.append(task)
        
        # Wait for all platforms to complete (with individual error handling)
        results = await asyncio.gather(*scraping_tasks, return_exceptions=True)
        
        # Process results
        for i, result in enumerate(results):
            platform_name = list(self.scrapers.keys())[i]
            
            if isinstance(result, Exception):
                logger.error(f"Platform {platform_name} failed: {result}")
            elif isinstance(result, list):
                all_listings.extend(result)
                logger.info(f"Platform {platform_name} completed: {len(result)} listings")
        
        # Remove duplicates and filter
        unique_listings = self._deduplicate_listings(all_listings)
        
        logger.info(
            f"Scraping completed: {len(all_listings)} total, "
            f"{len(unique_listings)} unique listings"
        )
        
        return unique_listings
    
    async def _scrape_platform(
        self, 
        platform_name: str, 
        scraper: BaseScraper, 
        search_params: Dict
    ) -> List[ListingData]:
        """Scrape a single platform with error handling"""
        listings = []
        
        try:
            logger.info(f"Starting scraper for {platform_name}")
            
            async for listing in scraper.scrape_listings(search_params):
                if listing.source_url not in self._scraped_urls:
                    listings.append(listing)
                    self._scraped_urls.add(listing.source_url)
                    
                    # Rate limiting between listings
                    await asyncio.sleep(0.5)
                    
        except Exception as e:
            logger.error(f"Error scraping {platform_name}: {e}", exc_info=True)
        finally:
            try:
                await scraper.cleanup()
            except Exception as e:
                logger.error(f"Error cleaning up {platform_name} scraper: {e}")
        
        return listings
    
    def _deduplicate_listings(self, listings: List[ListingData]) -> List[ListingData]:
        """
        Remove duplicate listings based on address similarity
        FIXES: Better deduplication algorithm
        """
        unique_listings = []
        seen_addresses = set()
        
        for listing in listings:
            if not listing.address:
                continue
                
            # Normalize address for comparison
            normalized_addr = re.sub(r'\W+', ' ', listing.address.lower()).strip()
            normalized_addr = ' '.join(normalized_addr.split())  # Remove extra spaces
            
            # Create a more robust similarity key
            addr_words = set(normalized_addr.split())
            
            # Check for similar addresses
            is_duplicate = False
            for seen_addr in seen_addresses:
                seen_words = set(seen_addr.split())
                
                # Calculate Jaccard similarity
                intersection = len(addr_words.intersection(seen_words))
                union = len(addr_words.union(seen_words))
                
                if union > 0:
                    similarity = intersection / union
                    if similarity > 0.8:  # 80% similarity threshold
                        is_duplicate = True
                        break
            
            if not is_duplicate:
                seen_addresses.add(normalized_addr)
                unique_listings.append(listing)
        
        return unique_listings
    
    async def cleanup(self):
        """Cleanup all scrapers"""
        cleanup_tasks = []
        for scraper in self.scrapers.values():
            task = asyncio.create_task(scraper.cleanup())
            cleanup_tasks.append(task)
        
        if cleanup_tasks:
            await asyncio.gather(*cleanup_tasks, return_exceptions=True)


# Global scraping service instance
scraping_service = ListingScrapingService()
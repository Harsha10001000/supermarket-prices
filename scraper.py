# Supermarket scraper v2: status check + JSON-LD product extraction
import json
import re
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 13; Mobile) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Mobile Safari/537.36"
    ),
    "Accept-Language": "en-SA,en;q=0.9,ar;q=0.8",
}


def find_products(data):
    """Yield Product dictionaries from JSON-LD data."""
    if isinstance(data, dict):
        types = data.get("@type")
        if types == "Product" or (isinstance(types, list) and "Product" in types):
            yield data
        for value in data.values():
            yield from find_products(value)
    elif isinstance(data, list):
        for item in data:
            yield from find_products(item)


def clean_product(product, page_url):
    offers = product.get("offers") or {}
    if isinstance(offers, list):
        offers = offers[0] if offers else {}

    brand = product.get("brand") or ""
    if isinstance(brand, dict):
        brand = brand.get("name", "")

    return {
        "name": product.get("name", ""),
        "brand": brand,
        "price": offers.get("price"),
        "currency": offers.get("priceCurrency", ""),
        "availability": offers.get("availability", ""),
        "url": product.get("url") or page_url,
    }


def parse_json_ld_product(soup, page_url):
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text(strip=True))
        except (json.JSONDecodeError, TypeError):
            continue
        for product in find_products(data):
            return clean_product(product, page_url)
    return None


def product_links(soup, page_url):
    links = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if "/p/" not in href and "/product/" not in href:
            continue
        absolute = urljoin(page_url, href)
        if absolute not in seen:
            seen.add(absolute)
            links.append(absolute)
    return links


def scrape(url, check_first_product=True):
    response = requests.get(url, headers=HEADERS, timeout=30)
    print("status:", response.status_code)
    print("final_url:", response.url)
    print("html_bytes:", len(response.content))

    if not response.ok:
        print("blocked_or_error:", response.reason)
        print(response.text[:300].replace("\n", " "))
        return None

    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else "no title"
    print("title:", title)

    product = parse_json_ld_product(soup, response.url)
    if product:
        print("product_json:")
        print(json.dumps(product, ensure_ascii=False, indent=2))
        return product

    links = product_links(soup, response.url)
    print("product_links_found:", len(links))
    for link in links[:5]:
        print("-", link)

    if check_first_product and links:
        print("\nchecking_first_product:")
        return scrape(links[0], check_first_product=False)

    print("no_product_data_found")
    return None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage: python scraper.py "PRODUCT_OR_CATEGORY_URL"')
        raise SystemExit(2)
    scrape(sys.argv[1])

# LuLu KSA collector v3: retries, resume, category prices + JSON-LD -> Firestore
import argparse
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

import jwt
import requests
from bs4 import BeautifulSoup

CATEGORY_URL = (
    "https://gcc.luluhypermarket.com/en-sa/Summer-Surprises/c/CPKSA2066/"
    "?page_size=50&sorter=-discount_ratio&category_ids=5018&page=4"
)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 13; Mobile) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Mobile Safari/537.36"
    ),
    "Accept-Language": "en-SA,en;q=0.9,ar;q=0.8",
}


def find_products(data):
    if isinstance(data, dict):
        types = data.get("@type")
        if types == "Product" or (isinstance(types, list) and "Product" in types):
            yield data
        for value in data.values():
            yield from find_products(value)
    elif isinstance(data, list):
        for item in data:
            yield from find_products(item)


def extract_size(name):
    match = re.search(
        r"(\d+(?:\.\d+)?\s*x\s*\d+(?:\.\d+)?\s*(?:kg|g|ml|litre|liter|l)\b|"
        r"\d+(?:\.\d+)?\s*(?:kg|g|ml|litre|liter|l)\b)",
        name,
        flags=re.IGNORECASE,
    )
    return match.group(1) if match else ""


def product_id_from_url(url):
    match = re.search(r"/(?:p|product)/(\d+)", url)
    return match.group(1) if match else re.sub(r"[^A-Za-z0-9]+", "-", url).strip("-")[-60:]


def parse_product_page(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text(strip=True))
        except (json.JSONDecodeError, TypeError):
            continue
        for product in find_products(data):
            offers = product.get("offers") or {}
            if isinstance(offers, list):
                offers = offers[0] if offers else {}
            brand = product.get("brand") or ""
            if isinstance(brand, dict):
                brand = brand.get("name", "")
            name = product.get("name", "").strip()
            try:
                price = float(offers.get("price"))
            except (TypeError, ValueError):
                continue
            availability = str(offers.get("availability", ""))
            return {
                "name_en": name,
                "brand": str(brand),
                "size": extract_size(name),
                "price": price,
                "currency": offers.get("priceCurrency", "SAR"),
                "available": availability.endswith("InStock"),
                "link": product.get("url") or page_url,
                "store": "LuLu",
                "city": "Online KSA",
                "product_id": product_id_from_url(page_url),
            }
    return None


def product_links(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    links, seen = [], set()
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if "/p/" not in href and "/product/" not in href:
            continue
        absolute = urljoin(page_url, href)
        if absolute not in seen:
            seen.add(absolute)
            links.append(absolute)
    return links


def prices_from_text(text):
    return [float(value) for value in re.findall(r"(?<!\d)(\d+\.\d{2})(?!\d)", text)]


def product_cards(html, page_url):
    """Map each product link to prices/discount shown on its category card."""
    soup = BeautifulSoup(html, "html.parser")
    cards = {}
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        if "/p/" not in href and "/product/" not in href:
            continue
        absolute = urljoin(page_url, href)
        if absolute in cards:
            continue

        node = anchor
        for _ in range(8):
            node = node.parent
            if node is None:
                break
            linked_products = {
                urljoin(page_url, item["href"])
                for item in node.find_all("a", href=True)
                if "/p/" in item["href"] or "/product/" in item["href"]
            }
            if len(linked_products) > 1:
                break
            text = node.get_text(" ", strip=True)
            prices = prices_from_text(text)
            discount_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*OFF", text, re.IGNORECASE)
            if len(prices) >= 2 or discount_match:
                cards[absolute] = {
                    "card_prices": prices,
                    "discount_percent": float(discount_match.group(1)) if discount_match else 0.0,
                }
                break
    return cards


def firestore_token():
    with open("serviceAccount.json", encoding="utf-8") as file:
        service_account = json.load(file)
    now = int(time.time())
    claim = {
        "iss": service_account["client_email"],
        "scope": "https://www.googleapis.com/auth/datastore",
        "aud": "https://oauth2.googleapis.com/token",
        "iat": now,
        "exp": now + 3600,
    }
    assertion = jwt.encode(claim, service_account["private_key"], algorithm="RS256")
    response = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        },
        timeout=30,
    )
    response.raise_for_status()
    return service_account["project_id"], response.json()["access_token"]


def firestore_fields(product, collected_at):
    fields = {}
    for key, value in product.items():
        if isinstance(value, bool):
            fields[key] = {"booleanValue": value}
        elif isinstance(value, (int, float)):
            fields[key] = {"doubleValue": float(value)}
        else:
            fields[key] = {"stringValue": str(value)}
    fields["collected_at"] = {"timestampValue": collected_at}
    return fields


def save_to_firestore(project_id, token, product, collected_at):
    date = collected_at[:10].replace("-", "")
    document_id = f"lulu_{product['product_id']}_{date}"
    url = (
        f"https://firestore.googleapis.com/v1/projects/{project_id}"
        f"/databases/(default)/documents/prices/{document_id}"
    )
    last_error = None
    for attempt, wait in enumerate((0, 2, 5, 10), start=1):
        if wait:
            print(f"  firestore retry {attempt}/4 after {wait}s")
            time.sleep(wait)
        try:
            response = requests.patch(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json={"fields": firestore_fields(product, collected_at)},
                timeout=30,
            )
            response.raise_for_status()
            return document_id
        except requests.RequestException as error:
            last_error = error
            print(f"  firestore save attempt {attempt} failed: {type(error).__name__}")
    raise last_error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--save", action="store_true", help="save to Firestore")
    parser.add_argument("--url", default=CATEGORY_URL)
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--start", type=int, default=1, help="resume from this product number")
    args = parser.parse_args()

    session = requests.Session()
    session.headers.update(HEADERS)

    category = session.get(args.url, timeout=30)
    print("category_status:", category.status_code)
    category.raise_for_status()
    all_links = product_links(category.text, category.url)
    links = all_links[max(args.start - 1, 0) : args.limit]
    cards = product_cards(category.text, category.url)
    print("product_links_to_check:", len(links))
    print("category_cards_with_prices:", sum(1 for link in links if link in cards))

    project_id = token = None
    if args.save:
        project_id, token = firestore_token()
        print("firestore_token: ok")

    collected_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    saved = 0
    failed = 0
    for offset, link in enumerate(links):
        index = args.start + offset
        if offset > 0:
            time.sleep(args.delay)
        try:
            response = session.get(link, timeout=30)
            print(f"{index}/{args.limit} status={response.status_code}", flush=True)
            if response.status_code in (403, 429):
                print("stopped: LuLu blocked or rate-limited the request")
                break
            response.raise_for_status()
            product = parse_product_page(response.text, response.url)
            if not product:
                print("  no JSON-LD product found")
                failed += 1
                continue
            card = cards.get(link, {})
            card_prices = card.get("card_prices", [])
            old_price = max(card_prices) if card_prices else product["price"]
            if old_price < product["price"]:
                old_price = product["price"]
            discount = card.get("discount_percent", 0.0)
            if not discount and old_price > product["price"]:
                discount = round((1 - product["price"] / old_price) * 100, 2)
            product["old_price"] = old_price
            product["discount_percent"] = discount
            product["category_url"] = args.url
            print(
                f"  {product['name_en']} | {product['price']:.2f} {product['currency']} "
                f"| old {old_price:.2f} | {discount:.0f}% off",
                flush=True,
            )
            if args.save:
                document_id = save_to_firestore(project_id, token, product, collected_at)
                saved += 1
                print(f"  saved: prices/{document_id}", flush=True)
        except requests.RequestException as error:
            failed += 1
            print(f"  failed product {index}: {type(error).__name__}: {error}", flush=True)
            continue

    if args.save:
        print(f"done: saved {saved} product(s), failed {failed}")
    else:
        print(f"done: dry run, nothing saved, failed {failed}")


if __name__ == "__main__":
    main()

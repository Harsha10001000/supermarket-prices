# Supermarket Prices

A Python supermarket price collector and dashboard built and tested on an Android phone with Termux.

The current version collects products from a LuLu Hypermarket Saudi Arabia category, extracts structured product data, saves dated price records to Cloud Firestore, and displays them in a local Flask dashboard.

## What works

- Collects product links from a LuLu KSA category page.
- Reads product name, brand, size, current price, currency, availability, and product URL from JSON-LD.
- Reads old price and discount percentage from the category card.
- Saves each product to the Firestore `prices` collection with a dated document ID such as `lulu_6887_20261230`.
- Retries Firestore saves after temporary network or SSL errors.
- Continues after one failed product instead of stopping the whole run.
- Supports resuming with `--start`, for example `--start 49 --limit 50`.
- Flask dashboard with product cards, search, and sorting by discount, price, or name.

Verified on 30 December 2026: 50 LuLu products were collected and saved to Firestore, then displayed in the dashboard.

## Architecture

```text
LuLu category page
        |
        v
lulu_collector.py  -- product pages / JSON-LD / category-card prices
        |
        v
Cloud Firestore REST API  -- prices collection
        |
        v
dashboard.py  -- local Flask dashboard
```

Firestore is accessed through its REST API with a service-account JWT. This avoids `firebase-admin` and `grpcio`, which did not install cleanly in the Termux environment used for development.

## Setup

Create a Firebase project, enable Cloud Firestore, and download a service-account JSON key from Firebase Console. Save it in the project folder as:

```text
serviceAccount.json
```

Never commit or share `serviceAccount.json`. It is included in `.gitignore`.

Install the Python packages:

```bash
pip install -r requirements.txt
```

On Termux, install the native cryptography package first if PyJWT cannot sign RS256 tokens:

```bash
pkg install python-cryptography
```

## Collect products

Dry run, without saving:

```bash
python lulu_collector.py --limit 5
```

Collect and save five products:

```bash
python lulu_collector.py --limit 5 --save --delay 2
```

Collect and save 50 products:

```bash
python lulu_collector.py --limit 50 --save --delay 2
```

Resume from product 49:

```bash
python lulu_collector.py --start 49 --limit 50 --save --delay 2
```

Use a different LuLu category URL:

```bash
python lulu_collector.py --url "CATEGORY_URL" --limit 20 --save --delay 2
```

Please keep a delay between product requests and respect the website's terms and rate limits.

## Run the dashboard

```bash
python dashboard.py
```

Open:

```text
http://127.0.0.1:5001
```

The dashboard binds to localhost only. It uses the local `serviceAccount.json` file to read Firestore, so do not expose it directly to the public internet.

## Firestore fields

Each saved product can contain:

- `name_en`
- `brand`
- `size`
- `price`
- `old_price`
- `discount_percent`
- `currency`
- `available`
- `link`
- `store`
- `city`
- `product_id`
- `category_url`
- `collected_at`

The current LuLu records use `city: "Online KSA"` because the tested category page did not prove a specific city price.

## Generic scraper check

`scraper.py` checks whether a supermarket page returns usable HTML, prints its status and title, counts product links, and extracts a JSON-LD product when available:

```bash
python scraper.py "PRODUCT_OR_CATEGORY_URL"
```

During development, Panda returned HTTP 429 and a Carrefour category request returned HTML without a usable title or product data for BeautifulSoup. Those stores need separate adapters and are not claimed as working integrations.

## Current limitations

- One working store adapter: LuLu KSA.
- One tested LuLu category.
- No scheduler yet.
- No cross-store product matching yet.
- No price-change alerts yet.
- Arabic product names are not collected yet.
- The dashboard is a local development dashboard, not a public production deployment.

## Roadmap

- Add more LuLu categories.
- Add adapters for other Saudi supermarkets where access is permitted and technically reliable.
- Collect Arabic and English names.
- Standardize sizes and match the same product across stores.
- Add daily scheduling, price history, significant-change alerts, and collection-failure alerts.
- Add tests and a hosted dashboard with proper authentication.

## Built with

- Python
- Requests
- BeautifulSoup
- PyJWT
- Cloud Firestore REST API
- Flask
- Android, Acode, and Termux

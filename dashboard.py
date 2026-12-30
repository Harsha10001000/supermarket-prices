# Supermarket Prices dashboard v1: Firestore prices -> Flask page
import html
import json
import time

import jwt
import requests
from flask import Flask, request

app = Flask(__name__)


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


def field_value(field):
    if not isinstance(field, dict):
        return ""
    for key in (
        "stringValue",
        "doubleValue",
        "integerValue",
        "booleanValue",
        "timestampValue",
    ):
        if key in field:
            value = field[key]
            if key in ("doubleValue", "integerValue"):
                return float(value)
            return value
    return ""


def load_products():
    project_id, token = firestore_token()
    url = (
        f"https://firestore.googleapis.com/v1/projects/{project_id}"
        "/databases/(default)/documents/prices"
    )
    products = []
    page_token = None
    while True:
        params = {"pageSize": 100}
        if page_token:
            params["pageToken"] = page_token
        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        for document in data.get("documents", []):
            product = {
                key: field_value(value)
                for key, value in document.get("fields", {}).items()
            }
            product["document_id"] = document.get("name", "").rsplit("/", 1)[-1]
            products.append(product)
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return products


def number(product, key):
    try:
        return float(product.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0.0


@app.route("/")
def home():
    query = request.args.get("q", "").strip().lower()
    sort = request.args.get("sort", "discount")
    try:
        products = load_products()
        error = ""
    except Exception as exc:  # Show a simple message instead of a traceback page.
        products = []
        error = f"Could not load Firestore prices: {type(exc).__name__}"

    if query:
        products = [
            product
            for product in products
            if query in str(product.get("name_en", "")).lower()
            or query in str(product.get("brand", "")).lower()
            or query in str(product.get("store", "")).lower()
        ]

    if sort == "price_low":
        products.sort(key=lambda product: number(product, "price"))
    elif sort == "price_high":
        products.sort(key=lambda product: number(product, "price"), reverse=True)
    elif sort == "name":
        products.sort(key=lambda product: str(product.get("name_en", "")).lower())
    else:
        products.sort(
            key=lambda product: number(product, "discount_percent"), reverse=True
        )

    stores = sorted({str(product.get("store", "")) for product in products if product.get("store")})
    cards = []
    for product in products:
        name = html.escape(str(product.get("name_en", "Unnamed product")))
        brand = html.escape(str(product.get("brand", "")))
        size = html.escape(str(product.get("size", "")))
        store = html.escape(str(product.get("store", "")))
        city = html.escape(str(product.get("city", "")))
        link = html.escape(str(product.get("link", "#")), quote=True)
        price = number(product, "price")
        old_price = number(product, "old_price")
        discount = number(product, "discount_percent")
        available = "In stock" if product.get("available") is True else "Check availability"
        old_text = f'<span class="old">{old_price:.2f} SAR</span>' if old_price > price else ""
        discount_text = f'<span class="badge">{discount:.0f}% OFF</span>' if discount else ""
        cards.append(
            f"""
            <article class="card">
              <div class="top"><span>{store} · {city}</span>{discount_text}</div>
              <h2>{name}</h2>
              <p class="meta">{brand} {('· ' + size) if size else ''}</p>
              <p class="price">{price:.2f} SAR {old_text}</p>
              <p class="meta">{available}</p>
              <a href="{link}" target="_blank" rel="noopener">Open product</a>
            </article>
            """
        )

    selected = {
        key: "selected" if sort == key else ""
        for key in ("discount", "price_low", "price_high", "name")
    }
    return f"""
    <!doctype html>
    <html lang="en">
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <title>Supermarket Prices</title>
      <style>
        body {{ font-family: Arial, sans-serif; margin: 0; background: #f4f6f8; color: #17202a; }}
        header {{ background: #14532d; color: white; padding: 22px 16px; }}
        main {{ max-width: 1100px; margin: auto; padding: 16px; }}
        form {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }}
        input, select, button {{ padding: 11px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 16px; }}
        input {{ flex: 1; min-width: 190px; }}
        button {{ background: #16a34a; color: white; border: 0; }}
        .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }}
        .card {{ background: white; border-radius: 14px; padding: 16px; box-shadow: 0 2px 10px #0001; }}
        .top {{ display: flex; justify-content: space-between; gap: 8px; color: #64748b; font-size: 14px; }}
        .badge {{ background: #dcfce7; color: #166534; padding: 3px 8px; border-radius: 999px; font-weight: bold; }}
        h1 {{ margin: 0 0 6px; }} h2 {{ font-size: 19px; line-height: 1.35; }}
        .meta {{ color: #64748b; }} .price {{ font-size: 24px; font-weight: bold; color: #15803d; }}
        .old {{ font-size: 16px; color: #94a3b8; text-decoration: line-through; font-weight: normal; }}
        a {{ color: #166534; font-weight: bold; }} .error {{ color: #b91c1c; font-weight: bold; }}
      </style>
    </head>
    <body>
      <header>
        <h1>Supermarket Prices</h1>
        <div>{len(products)} products · Stores: {html.escape(', '.join(stores) or 'none yet')}</div>
      </header>
      <main>
        <form method="get">
          <input name="q" value="{html.escape(query, quote=True)}" placeholder="Search product or brand">
          <select name="sort">
            <option value="discount" {selected['discount']}>Biggest discount</option>
            <option value="price_low" {selected['price_low']}>Price: low to high</option>
            <option value="price_high" {selected['price_high']}>Price: high to low</option>
            <option value="name" {selected['name']}>Name</option>
          </select>
          <button type="submit">Search</button>
        </form>
        <p class="error">{html.escape(error)}</p>
        <section class="grid">{''.join(cards) or '<p>No products found.</p>'}</section>
      </main>
    </body>
    </html>
    """


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)

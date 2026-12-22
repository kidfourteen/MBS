import csv
import json
import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT / "templates" / "lp.html"
OUT_DIR = ROOT / "p"


def slugify(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "d")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "san-pham"


def load_json(name: str, default):
    path = ROOT / name
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def first_image(prod: dict, fallback: str) -> str:
    for c in prod.get("colors", []):
        imgs = c.get("images") or []
        if imgs:
            return imgs[0]
    return fallback


def main():
    products = load_json("products.json", [])
    settings = load_json("settings.json", {})
    vouchers = load_json("vouchers.json", [])
    vip_phones = load_json("vip.json", [])
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    site_url = settings.get("shop", {}).get("website", "https://mumbigsize.com").rstrip("/")
    fb_pixel_id = settings.get("shop", {}).get("fbPixelId", "")

    # Đảm bảo không bao giờ lộ telegram ra frontend
    settings.pop("telegram", None)

    OUT_DIR.mkdir(exist_ok=True)
    sitemap_urls = [f"{site_url}/"]
    feed_rows = []

    used_slugs = set()
    for p in products:
        if p.get("status") == "off":
            continue

        base_slug = slugify(p.get("name", f"sp-{p.get('id')}"))
        slug = base_slug
        if slug in used_slugs:
            slug = f"{base_slug}-{str(p.get('id'))[-4:]}"
        used_slugs.add(slug)

        canonical = f"{site_url}/p/{slug}/"
        og_img = first_image(p, f"{site_url}/og-image.jpg")
        price_vnd = int(round(float(p.get("price", 0)) * 1000))
        old_vnd = int(round(float(p.get("old", 0)) * 1000))
        title = f"{p.get('name', 'Sản phẩm')} | Mũm Big Size"
        desc_clean = re.sub(r"\s+", " ", (p.get("desc") or "").strip())
        meta_desc = (desc_clean[:155] + "...") if len(desc_clean) > 155 else (
            desc_clean or f"{p.get('name')} size L-7XL cho nàng 50-130kg. Free ship đơn 500K, đổi size 7 ngày."
        )

        json_ld = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": p.get("name"),
            "image": [og_img],
            "description": meta_desc,
            "sku": str(p.get("id")),
            "brand": {"@type": "Brand", "name": "Mũm Big Size"},
            "offers": {
                "@type": "Offer",
                "url": canonical,
                "priceCurrency": "VND",
                "price": price_vnd,
                "availability": "https://schema.org/InStock",
            },
        }

        html = (
            template.replace("{{META_TITLE}}", title.replace('"', "&quot;"))
            .replace("{{META_DESC}}", meta_desc.replace('"', "&quot;"))
            .replace("{{CANONICAL_URL}}", canonical)
            .replace("{{OG_IMAGE}}", og_img)
            .replace("{{FB_PIXEL_ID}}", str(fb_pixel_id))
            .replace("{{JSON_LD}}", json.dumps(json_ld, ensure_ascii=False))
            .replace("{{PRODUCT_JSON}}", json.dumps(p, ensure_ascii=False))
            .replace("{{SETTINGS_JSON}}", json.dumps(settings, ensure_ascii=False))
            .replace("{{VOUCHERS_JSON}}", json.dumps(vouchers, ensure_ascii=False))
            .replace("{{VIP_JSON}}", json.dumps(vip_phones, ensure_ascii=False))
        )

        prod_dir = OUT_DIR / slug
        prod_dir.mkdir(parents=True, exist_ok=True)
        (prod_dir / "index.html").write_text(html, encoding="utf-8")

        sitemap_urls.append(canonical)
        feed_rows.append({
            "id": str(p.get("id")),
            "title": p.get("name", ""),
            "description": meta_desc,
            "availability": "in stock",
            "condition": "new",
            "price": f"{old_vnd if old_vnd > price_vnd else price_vnd} VND",
            "sale_price": f"{price_vnd} VND" if old_vnd > price_vnd else "",
            "link": canonical,
            "image_link": og_img,
            "brand": "Mũm Big Size",
        })

    # Xuất feed.csv chuẩn Meta Catalog
    with open(ROOT / "feed.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "id", "title", "description", "availability", "condition",
                "price", "sale_price", "link", "image_link", "brand",
            ],
        )
        writer.writeheader()
        writer.writerows(feed_rows)

    # Xuất sitemap.xml
    sm_items = "\n".join(f"  <url><loc>{u}</loc></url>" for u in sitemap_urls)
    (ROOT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm_items}\n</urlset>\n',
        encoding="utf-8",
    )
    print(f"Built {len(feed_rows)} landing pages, feed.csv, and sitemap.xml.")


if __name__ == "__main__":
    main()

import csv
import hashlib
import html
import json
import re
import shutil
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


def cld_url(url: str, width: int = 720, fmt: str = "auto") -> str:
    if not url or "cloudinary.com" not in url or "/upload/" not in url:
        return url
    return url.replace("/upload/", f"/upload/w_{width},c_limit,q_auto,f_{fmt}/", 1)


def norm_phone(phone: str) -> str:
    p = re.sub(r"[\s.\-()]", "", str(phone or ""))
    if p.startswith("+84"):
        p = "0" + p[3:]
    elif p.startswith("84") and len(p) == 11:
        p = "0" + p[2:]
    return p


def hash_vip_phones(phones: list) -> list[str]:
    hashes = []
    seen = set()
    for raw in phones:
        p = norm_phone(raw)
        if not p:
            continue
        h = p.lower() if re.fullmatch(r"[0-9a-fA-F]{64}", p) else hashlib.sha256(p.encode("utf-8")).hexdigest()
        if h not in seen:
            seen.add(h)
            hashes.append(h)
    return hashes


def safe_json(obj) -> str:
    return (
        json.dumps(obj, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def load_json(name: str, default):
    path = ROOT / name
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def all_images(prod: dict) -> list[str]:
    imgs = []
    seen = set()
    for c in prod.get("colors", []):
        for src in (c.get("images") or []):
            if src and src not in seen:
                seen.add(src)
                imgs.append(src)
    return imgs


def main():
    products = load_json("products.json", [])
    settings = load_json("settings.json", {})
    vouchers = load_json("vouchers.json", [])
    vip_hashes = hash_vip_phones(load_json("vip.json", []))
    testimonials = [t for t in load_json("testimonials.json", []) if t.get("visible", True)]
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    site_url = settings.get("shop", {}).get("website", "https://mumbigsize.com").rstrip("/")
    fb_pixel_id = str(settings.get("shop", {}).get("fbPixelId", "")).strip()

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
        imgs = all_images(p)
        fallback_img = "https://res.cloudinary.com/dwnqwmxob/image/upload/v1794284085/mum-bigsize/q2lrdnml9lhoilb8mrwq.webp"
        raw_og_img = imgs[0] if imgs else fallback_img
        og_img = cld_url(raw_og_img, 1200, fmt="jpg")
        preload_img = cld_url(raw_og_img, 720, fmt="auto")
        extra_imgs = [cld_url(u, 1000, fmt="jpg") for u in imgs[1:11]]

        price_vnd = int(round(float(p.get("price", 0)) * 1000))
        old_vnd = int(round(float(p.get("old", 0)) * 1000))
        title = f"{p.get('name', 'Sản phẩm')} | Mũm Big Size"
        desc_clean = re.sub(r"\s+", " ", (p.get("desc") or "").strip())
        meta_desc = (desc_clean[:155] + "...") if len(desc_clean) > 155 else (
            desc_clean or f"{p.get('name')} size S-7XL cho nàng 40-120kg. Freeship từ 2 SP, đổi size 7 ngày."
        )

        json_ld = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": p.get("name"),
            "image": [cld_url(u, 1000, fmt="jpg") for u in imgs[:5]] or [og_img],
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

        page_html = (
            template.replace("{{META_TITLE}}", html.escape(title, quote=True))
            .replace("{{META_DESC}}", html.escape(meta_desc, quote=True))
            .replace("{{CANONICAL_URL}}", html.escape(canonical, quote=True))
            .replace("{{OG_IMAGE}}", html.escape(og_img, quote=True))
            .replace("{{OG_PRICE}}", str(price_vnd))
            .replace("{{PRELOAD_IMAGE}}", html.escape(preload_img, quote=True))
            .replace("{{FB_PIXEL_ID}}", html.escape(fb_pixel_id, quote=True))
            .replace("{{JSON_LD}}", safe_json(json_ld))
            .replace("{{PRODUCT_JSON}}", safe_json(p))
            .replace("{{SETTINGS_JSON}}", safe_json(settings))
            .replace("{{VOUCHERS_JSON}}", safe_json(vouchers))
            .replace("{{VIP_JSON}}", safe_json(vip_hashes))
            .replace("{{TESTIMONIALS_JSON}}", safe_json(testimonials))
        )

        prod_dir = OUT_DIR / slug
        prod_dir.mkdir(parents=True, exist_ok=True)
        (prod_dir / "index.html").write_text(page_html, encoding="utf-8")

        sitemap_urls.append(canonical)
        feed_rows.append({
            "id": str(p.get("id")),
            "item_group_id": str(p.get("id")),
            "title": p.get("name", ""),
            "description": meta_desc,
            "availability": "in stock",
            "condition": "new",
            "price": f"{old_vnd if old_vnd > price_vnd else price_vnd} VND",
            "sale_price": f"{price_vnd} VND" if old_vnd > price_vnd else "",
            "link": canonical,
            "image_link": og_img,
            "additional_image_link": ",".join(extra_imgs),
            "brand": "Mũm Big Size",
            "google_product_category": "Apparel & Accessories > Clothing",
        })

    for child in OUT_DIR.iterdir():
        if child.is_dir() and child.name not in used_slugs:
            shutil.rmtree(child)
            print(f"[REMOVED STALE] p/{child.name}/")

    with open(ROOT / "feed.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "id", "item_group_id", "title", "description", "availability",
                "condition", "price", "sale_price", "link", "image_link",
                "additional_image_link", "brand", "google_product_category",
            ],
        )
        writer.writeheader()
        writer.writerows(feed_rows)

    sm_items = "\n".join(f"  <url><loc>{html.escape(u)}</loc></url>" for u in sitemap_urls)
    (ROOT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm_items}\n</urlset>\n',
        encoding="utf-8",
    )
    print(f"Built {len(feed_rows)} landing pages, feed.csv, and sitemap.xml.")


if __name__ == "__main__":
    main()

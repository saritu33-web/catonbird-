import html
import json
import re
import hashlib
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_FILE = BASE_DIR / "data" / "news.json"
SEEN_FILE = BASE_DIR / "data" / "seen_ids.json"

FEEDS = [
    {
        "host": "www.wielerflits.nl",
        "path": "/feed/",
        "source": "WielerFlits",
        "country": "Países Bajos",
        "country_code": "NL",
        "lang": "nl",
        "category": "CLÁSICAS",
        "limit": 3
    },
    {
        "host": "cyclingnews.com",
        "path": "/feeds/all",
        "source": "Cyclingnews",
        "country": "Internacional",
        "country_code": "INT",
        "lang": "en",
        "category": "PELOTÓN",
        "limit": 3
    },
    {
        "host": "https://ciclo21.com",
        "path": "/feed/",
        "source": "Ciclo21",
        "country": "España",
        "country_code": "ES",
        "lang": "es",
        "category": "ACTUALIDAD",
        "limit": 2
    }
]

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def clean_html(raw: str) -> str:
    unescaped = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", "", unescaped)
    return re.sub(r"\s+", " ", text).strip()


def sanitize_xml_text(raw_bytes: bytes) -> str:
    text = raw_bytes.decode("utf-8", errors="replace")
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text)
    return re.sub(r"&(?!(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", text)


def extract_items_fallback(xml_text: str) -> list:
    items = []
    blocks = re.findall(r"<(?:item|entry)\b[^>]*>(.*?)</(?:item|entry)>", xml_text, flags=re.S | re.I)
    for block in blocks:
        title_m = re.search(r"<title\b[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", block, flags=re.S | re.I)
        desc_m = re.search(r"<(?:description|summary|content)\b[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</(?:description|summary|content)>", block, flags=re.S | re.I)
        link_m = re.search(r"<link\b[^>]*href=[\"']([^\"']+)[\"']", block, flags=re.I)
        if not link_m:
            link_m = re.search(r"<link\b[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</link>", block, flags=re.S | re.I)
        items.append((
            clean_html(title_m.group(1) if title_m else ""),
            clean_html(desc_m.group(1) if desc_m else ""),
            (link_m.group(1) if link_m else "").strip()
        ))
    return items


def parse_feed_items(xml_bytes: bytes) -> list:
    cleaned = sanitize_xml_text(xml_bytes)
    try:
        root = ET.fromstring(cleaned.encode("utf-8"))
        parsed = []
        for item in root.findall(".//item"):
            parsed.append((
                clean_html(item.findtext("title", "")),
                clean_html(item.findtext("description", "")),
                (item.findtext("link") or "").strip()
            ))
        if not parsed:
            for entry in root.findall(".//{http://w3.org}entry"):
                title = entry.findtext("{http://w3.org}title", "")
                desc = entry.findtext("{http://w3.org}summary", "") or entry.findtext("{http://w3.org}content", "")
                link_el = entry.find("{http://w3.org}link")
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                parsed.append((clean_html(title), clean_html(desc), link.strip()))
        if parsed:
            return parsed
    except ET.ParseError:
        pass
    return extract_items_fallback(cleaned)


def load_seen_ids() -> list:
    ids = []
    if SEEN_FILE.exists():
        try:
            data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                ids.extend([x for x in data if isinstance(x, str)])
        except Exception:
            pass
    if OUTPUT_FILE.exists():
        try:
            data = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
            for item in data.get("articles", []):
                uid = item.get("id")
                if uid and uid not in ids:
                    ids.append(uid)
        except Exception:
            pass
    return ids


def save_seen_ids(ids: list) -> None:
    SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(ids[-200:], ensure_ascii=False, indent=2), encoding="utf-8")


def translate_to_es(text: str, source_lang: str) -> str:
    if not text or source_lang == "es":
        return text
    try:
        q = urllib.parse.quote(text[:450])
        url = f"https://api.mymemory.translated.net/get?q={q}&langpair={source_lang}|es&de=catonbird@gmail.com"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = (data.get("responseData") or {}).get("translatedText", "").strip()
        if not translated or "MYMEMORY WARNING" in translated.upper():
            return text
        return html.unescape(translated)
    except Exception as e:
        print(f"Aviso traducción ({source_lang}->es): {e}")
        return text


def detect_category(title_es: str, default_cat: str) -> str:
    t = title_es.lower()
    if any(k in t for k in ["ficha", "contrato", "mercado", "equipo", "traspaso", "renov"]):
        return "MERCADO"
    if any(k in t for k in ["roubaix", "flandes", "san remo", "lieja", "clásica", "monumento"]):
        return "CLÁSICAS"
    if any(k in t for k in ["calendario", "tour", "giro", "vuelta", "parís-niza", "etapa"]):
        return "CALENDARIO"
    return default_cat


def build_article(raw_title: str, raw_desc: str, link: str, uid: str, feed_info: dict) -> dict:
    title_es = translate_to_es(raw_title, feed_info["lang"])
    desc_es = translate_to_es(raw_desc[:320], feed_info["lang"]) if raw_desc else title_es
    return {
        "id": uid,
        "country_code": feed_info["country_code"],
        "country": feed_info["country"],
        "category": detect_category(title_es, feed_info["category"]),
        "title": title_es,
        "summary": desc_es[:165] + ("..." if len(desc_es) > 165 else ""),
        "full_text": desc_es,
        "source": feed_info["source"],
        "url": link
    }


def fetch_feed(feed_info: dict, seen_set: set, limit: int = 3) -> list:
    articles = []
    fallback_items = []
    clean_host = feed_info["host"].replace("https://", "").replace("http://", "").strip("/")
    full_url = f"https://{clean_host}{feed_info['path']}"
    req = urllib.request.Request(
        full_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        raw_items = parse_feed_items(xml_data)

        for raw_title, raw_desc, link in raw_items:
            if not raw_title:
                continue
            uid = hashlib.md5(raw_title.encode("utf-8")).hexdigest()[:10]
            fallback_items.append((uid, raw_title, raw_desc, link))

            if uid in seen_set:
                continue

            articles.append(build_article(raw_title, raw_desc, link, uid, feed_info))
            if len(articles) >= limit:
                break

        if not articles and fallback_items:
            for uid, raw_title, raw_desc, link in fallback_items[:limit]:
                articles.append(build_article(raw_title, raw_desc, link, uid, feed_info))

        print(f"OK {feed_info['source']}: {len(articles)} noticias")
    except Exception as e:
        print(f"Aviso en {feed_info['source']}: {e}")

    return articles


def main():
    seen_list = load_seen_ids()
    seen_set = set(seen_list)
    collected = []
    for feed in FEEDS:
        collected.extend(fetch_feed(feed, seen_set=seen_set, limit=feed.get("limit", 3)))

    if not collected:
        print("No se obtuvieron noticias nuevas; se conserva el archivo anterior.")
        return

    now = datetime.now()
    fecha_es = f"{DIAS[now.weekday()]}, {now.day} de {MESES[now.month - 1]} de {now.year}"

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": fecha_es,
        "articles": collected[:12]
    }
    OUTPUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    for art in payload["articles"]:
        if art["id"] not in seen_set:
            seen_list.append(art["id"])
            seen_set.add(art["id"])
    save_seen_ids(seen_list)

    print(f"Guardadas {len(payload['articles'])} noticias nuevas en {OUTPUT_FILE}")


if __name__ == "__main__":
    main()

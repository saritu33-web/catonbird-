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

FEEDS = [
    {
        "host": "www.wielerflits.nl",
        "path": "/feed/",
        "source": "WielerFlits",
        "country": "Países Bajos",
        "country_code": "NL",
        "lang": "nl",
        "category": "CLÁSICAS"
    },
    {
        "host": "www.cyclismactu.net",
        "path": "/rss/actualite.xml",
        "source": "Cyclism'Actu",
        "country": "Francia",
        "country_code": "FR",
        "lang": "fr",
        "category": "PELOTÓN"
    },
    {
        "host": "cyclingnews.com",
        "path": "/feeds/all",
        "source": "Cyclingnews",
        "country": "Internacional",
        "country_code": "INT",
        "lang": "en",
        "category": "PELOTÓN"
    },
    {
        "host": "www.ciclismoafondo.es",
        "path": "/rss/noticias",
        "source": "Ciclismo a Fondo",
        "country": "España",
        "country_code": "ES",
        "lang": "es",
        "category": "ACTUALIDAD"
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


def parse_xml_safe(xml_bytes: bytes) -> ET.Element:
    try:
        return ET.fromstring(xml_bytes)
    except ET.ParseError:
        text = xml_bytes.decode("utf-8", errors="replace")
        # Elimina caracteres de control XML inválidos (excepto \t, \n, \r)
        sanitized = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text)
        return ET.fromstring(sanitized.encode("utf-8"))


def load_seen_ids() -> set:
    if not OUTPUT_FILE.exists():
        return set()
    try:
        data = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
        return {item.get("id") for item in data.get("articles", []) if item.get("id")}
    except Exception:
        return set()


def translate_to_es(text: str, source_lang: str) -> str:
    if not text or source_lang == "es":
        return text
    try:
        q = urllib.parse.quote(text[:450])
        url = f"https://api.mymemory.translated.net/get?q={q}&langpair={source_lang}|es"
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


def fetch_feed(feed_info: dict, seen_ids: set, limit: int = 3) -> list:
    articles = []
    fallback_items = []
    clean_host = feed_info["host"].replace("https://", "").replace("http://", "").strip("/")
    full_url = f"https://{clean_host}{feed_info['path']}"
    req = urllib.request.Request(
        full_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/rss+xml, application/xml, text/xml, */*"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = parse_xml_safe(xml_data)
        items = root.findall(".//item")

        for item in items:
            raw_title = clean_html(item.findtext("title", ""))
            raw_desc = clean_html(item.findtext("description", ""))
            link = (item.findtext("link") or "").strip()
            if not raw_title:
                continue

            uid = hashlib.md5(raw_title.encode("utf-8")).hexdigest()[:10]
            fallback_items.append((uid, raw_title, raw_desc, link))

            if uid in seen_ids:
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
    seen_ids = load_seen_ids()
    collected = []
    for feed in FEEDS:
        collected.extend(fetch_feed(feed, seen_ids=seen_ids, limit=3))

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
    print(f"Guardadas {len(payload['articles'])} noticias nuevas en {OUTPUT_FILE}")


if __name__ == "__main__":
    main()

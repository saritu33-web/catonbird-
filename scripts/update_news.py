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
        "url": "https://sporza.be",
        "source": "Sporza",
        "country": "Bélgica",
        "country_code": "BE",
        "lang": "nl",
        "category": "ACTUALIDAD"
    },
    {
        "url": "https://cyclismactu.net",
        "source": "Cyclism'Actu",
        "country": "Francia",
        "country_code": "FR",
        "lang": "fr",
        "category": "PELOTÓN"
    },
    {
        "url": "https://wielerflits.nl",
        "source": "WielerFlits",
        "country": "Países Bajos",
        "country_code": "NL",
        "lang": "nl",
        "category": "CLÁSICAS"
    }
]

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

def clean_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", "", raw or "")
    return re.sub(r"\s+", " ", text).strip()

def translate_to_es(text: str, source_lang: str) -> str:
    if not text or source_lang == "es":
        return text
    try:
        q = urllib.parse.quote(text[:500])
        url = (
            "https://googleapis.com"
            f"?client=gtx&sl={source_lang}&tl=es&dt=t&q={q}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return "".join(part[0] for part in data[0] if part[0])
    except Exception:
        return text

def detect_category(title_es: str, default_cat: str) -> str:
    t = title_es.lower()
    if any(k in t for k in ["ficha", "contrato", "mercado", "equipo", "traspaso"]):
        return "MERCADO"
    if any(k in t for k in ["roubaix", "flandes", "san remo", "lieja", "clásica", "monumento"]):
        return "CLÁSICAS"
    if any(k in t for k in ["calendario", "tour", "giro", "vuelta", "parís-niza", "etapa"]):
        return "CALENDARIO"
    return default_cat

def fetch_feed(feed_info: dict, limit: int = 3) -> list:
    articles = []
    req = urllib.request.Request(
        feed_info["url"],
        headers={"User-Agent": "Mozilla/5.0 (CatonbirdBot/1.0)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        items = root.findall(".//item")[:limit]

        for item in items:
            raw_title = clean_html(item.findtext("title", ""))
            raw_desc = clean_html(item.findtext("description", ""))
            link = (item.findtext("link") or "").strip()
            if not raw_title:
                continue

            title_es = translate_to_es(raw_title, feed_info["lang"])
            desc_es = translate_to_es(raw_desc[:320], feed_info["lang"]) if raw_desc else title_es
            uid = hashlib.md5(raw_title.encode("utf-8")).hexdigest()[:10]

            articles.append({
                "id": uid,
                "country_code": feed_info["country_code"],
                "country": feed_info["country"],
                "category": detect_category(title_es, feed_info["category"]),
                "title": title_es,
                "summary": desc_es[:165] + ("..." if len(desc_es) > 165 else ""),
                "full_text": desc_es,
                "source": feed_info["source"],
                "url": link
            })
    except Exception as e:
        print(f"Aviso leyendo {feed_info['source']}: {e}")

    return articles

def main():
    collected = []
    for feed in FEEDS:
        collected.extend(fetch_feed(feed, limit=3))

    if not collected:
        print("No se obtuvieron noticias nuevas; se conserva el archivo anterior.")
        return

    now = datetime.now()
    fecha_es = f"{DIAS[now.weekday()]}, {now.day} de {MESES[now.month - 1]} de {now.year}"

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": fecha_es,
        "articles": collected[:8]
    }
    OUTPUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Guardadas {len(payload['articles'])} noticias en {OUTPUT_FILE}")

if __name__ == "__main__":
    main()

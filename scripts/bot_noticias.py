#!/usr/bin/env python3
"""Publica notícias novas dos arquivos posts-AAAA.json no Discord."""

import html
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

BASE_URL = "https://cavalogamenews.com.br/"
STATE_FILE = Path("discord_posted.json")
MAX_PER_RUN = 10


def load_json(path, default):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def plain_text(value):
    if value is None:
        return ""
    value = re.sub(r"<[^>]+>", " ", str(value))
    return html.unescape(re.sub(r"\s+", " ", value)).strip()


def slugify(value):
    value = unicodedata.normalize("NFD", str(value or ""))
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "noticia"


def article_id(post):
    return str(post.get("id", "")).strip()


def load_posts():
    files = sorted(
        Path(".").glob("posts-*.json"),
        key=lambda p: int(re.search(r"(\d{4})", p.stem).group(1))
        if re.search(r"(\d{4})", p.stem) else 0,
    )
    if not files and Path("posts.json").exists():
        files = [Path("posts.json")]
    if not files:
        raise RuntimeError("Nenhum arquivo posts-AAAA.json foi encontrado.")

    posts = []
    for file in files:
        data = load_json(file, None)
        if isinstance(data, dict):
            data = data.get("posts", data.get("noticias", []))
        if not isinstance(data, list):
            raise RuntimeError(f"{file} precisa conter uma lista de notícias.")
        posts.extend(item for item in data if isinstance(item, dict))
    print(f"[INFO] Arquivos lidos: {', '.join(p.name for p in files)}")
    print(f"[INFO] Total de notícias: {len(posts)}")
    return posts


def build_article_urls(posts):
    """Replica exatamente a regra de slug usada por gerar_paginas_noticias.py."""
    used = set()
    urls = {}
    for index, post in enumerate(posts):
        title = plain_text(post.get("titulo") or post.get("title") or post.get("nome")) or "Notícia - CavaloGameNews"
        slug_base = slugify(post.get("slug") or title or post.get("id"))
        slug = slug_base
        if slug in used:
            identifier = slugify(post.get("id") or str(index + 1))
            slug = f"{slug_base}-{identifier}"
        used.add(slug)
        if article_id(post):
            urls[article_id(post)] = f"{BASE_URL}noticias/{quote(slug, safe='-._~')}.html"
    return urls


def send_to_discord(post, webhook, article_urls):
    title = str(post.get("titulo") or "Nova notícia").strip()[:256]
    summary = str(post.get("resumo") or "Confira a notícia completa no site.").strip()
    category = str(post.get("categoria") or "Notícia").strip()[:256]
    date = str(post.get("data") or "").strip()
    url = article_urls.get(article_id(post), BASE_URL)
    image = str(post.get("imagem") or "").strip()
    embed = {
        "title": title,
        "url": url,
        "description": summary[:4096],
        "color": 0x00FF88,
        "fields": [{"name": "Categoria", "value": category or "Notícia", "inline": True}],
        "footer": {"text": "CavaloGameNews"},
    }
    if date:
        embed["fields"].append({"name": "Data", "value": date[:1024], "inline": True})
    if image.startswith(("https://", "http://")):
        embed["image"] = {"url": image}

    payload = json.dumps({"embeds": [embed]}, ensure_ascii=False).encode("utf-8")
    req = Request(webhook, data=payload, headers={
        "Content-Type": "application/json",
        "User-Agent": "CavaloGameNewsBot/1.0",
    }, method="POST")
    try:
        with urlopen(req, timeout=20) as response:
            if response.status not in (200, 204):
                raise RuntimeError(f"Discord respondeu HTTP {response.status}")
        print(f"[OK] Enviada: {title} -> {url}")
        return True
    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:500]
        print(f"[ERRO] Discord HTTP {e.code}: {detail}")
    except (URLError, TimeoutError, RuntimeError) as e:
        print(f"[ERRO] Não foi possível enviar '{title}': {e}")
    return False


def main():
    webhooks = list(dict.fromkeys(url for url in (
        os.getenv("DISCORD_WEBHOOK_URL", "").strip(),
        os.getenv("DISCORD_WEBHOOK_URL_2", "").strip(),
    ) if url))
    if not webhooks:
        print("[ERRO] Configure DISCORD_WEBHOOK_URL ou DISCORD_WEBHOOK_URL_2.")
        return 1

    try:
        posts = load_posts()
    except (RuntimeError, json.JSONDecodeError) as error:
        print(f"[ERRO] {error}")
        return 1

    valid_posts = [p for p in posts if article_id(p)]
    article_urls = build_article_urls(posts)
    ids_now = {article_id(p) for p in valid_posts}
    state = load_json(STATE_FILE, None)

    if state is None:
        STATE_FILE.write_text(json.dumps(sorted(ids_now), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[INICIALIZAÇÃO] Registrei {len(ids_now)} notícias existentes sem publicá-las.")
        return 0
    if not isinstance(state, list):
        print("[ERRO] discord_posted.json inválido; envio cancelado para evitar duplicações.")
        return 1

    known = {str(value) for value in state}
    new_posts = [p for p in valid_posts if article_id(p) not in known]
    new_posts = list(reversed(new_posts))[:MAX_PER_RUN]
    if not new_posts:
        print("[INFO] Nenhuma notícia nova para publicar.")
        return 0

    sent_ids = []
    for post in new_posts:
        all_ok = True
        for index, webhook in enumerate(webhooks, start=1):
            print(f"[INFO] Enviando para o destino {index}...")
            if not send_to_discord(post, webhook, article_urls):
                all_ok = False
        if not all_ok:
            print("[ERRO] Falha em pelo menos um servidor; notícia poderá ser tentada novamente.")
            break
        sent_ids.append(article_id(post))

    known.update(sent_ids)
    STATE_FILE.write_text(json.dumps(sorted(known), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[RESUMO] Publicadas {len(sent_ids)} notícia(s) nova(s).")
    return 0 if len(sent_ids) == len(new_posts) else 1


if __name__ == "__main__":
    sys.exit(main())

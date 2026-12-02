#!/usr/bin/env python3
# Gera páginas HTML estáticas com metadados Open Graph para o Discord.
# Entrada: posts.json + index.html
# Saída: noticias/<slug>.html

import html
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urljoin

BASE_URL = "https://cavalogamenews.com.br/"
POSTS_FILE = Path("posts.json")
INDEX_FILE = Path("index.html")
OUTPUT_DIR = Path("noticias")

def slugify(value):
    value = unicodedata.normalize("NFD", str(value or ""))
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "noticia"

def plain_text(value):
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return " ".join(plain_text(item) for item in value)
    if isinstance(value, dict):
        # Formatos comuns de blocos de conteúdo.
        for key in ("texto", "text", "descricao", "description", "conteudo", "content", "titulo", "title"):
            if value.get(key):
                return plain_text(value[key])
        return ""
    value = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", str(value), flags=re.I | re.S)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()

def get_first(post, keys):
    for key in keys:
        value = post.get(key)
        if value:
            return value
    return ""

def absolute_url(value):
    value = str(value or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        return "https:" + value
    return urljoin(BASE_URL, value)

def make_description(post):
    value = get_first(post, (
        "descricao", "description", "resumo", "summary", "subtitulo",
        "subtítulo", "excerpt", "chamada", "texto", "conteudo", "conteúdo"
    ))
    text = plain_text(value)
    if not text and isinstance(post.get("conteudo"), list):
        text = plain_text(post["conteudo"])
    if not text and isinstance(post.get("content"), list):
        text = plain_text(post["content"])
    if not text:
        text = "Confira esta notícia no CavaloGameNews."
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 220:
        text = text[:217].rsplit(" ", 1)[0] + "..."
    return text

def replace_or_add(pattern, replacement, document, flags=re.I | re.S):
    updated, count = re.subn(pattern, replacement, document, count=1, flags=flags)
    return updated if count else document.replace("</head>", replacement + "\n</head>", 1)

def main():
    if not POSTS_FILE.exists():
        raise SystemExit("ERRO: posts.json não foi encontrado.")
    if not INDEX_FILE.exists():
        raise SystemExit("ERRO: index.html não foi encontrado.")

    data = json.loads(POSTS_FILE.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        posts = data.get("posts", data.get("noticias", []))
    else:
        posts = data
    if not isinstance(posts, list):
        raise SystemExit("ERRO: posts.json precisa conter uma lista de notícias.")

    template = INDEX_FILE.read_text(encoding="utf-8")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    usados = set()
    gerados = 0

    for post in posts:
        if not isinstance(post, dict):
            continue

        title = plain_text(get_first(post, ("titulo", "title", "nome"))) or "Notícia - CavaloGameNews"
        slug_base = slugify(post.get("slug") or title or post.get("id"))
        slug = slug_base
        if slug in usados:
            identificador = slugify(post.get("id") or str(gerados + 1))
            slug = f"{slug_base}-{identificador}"
        usados.add(slug)

        page_url = urljoin(BASE_URL, f"noticias/{slug}.html")
        description = make_description(post)
        image = absolute_url(get_first(post, ("imagem", "image", "thumbnail", "capa", "foto", "image_url")))
        if not image:
            image = urljoin(BASE_URL, "img/logo_cavalo.png")

        page = template
        page = re.sub(r"<title>.*?</title>",
                      f"<title>{html.escape(title)} - CavaloGameNews</title>",
                      page, count=1, flags=re.I | re.S)
        page = replace_or_add(
            r'<meta\s+name=["\']description["\'][^>]*>',
            f'<meta name="description" content="{html.escape(description, quote=True)}">',
            page
        )
        page = replace_or_add(
            r'<link\s+rel=["\']canonical["\'][^>]*>',
            f'<link rel="canonical" href="{html.escape(page_url, quote=True)}">',
            page
        )

        # Remove metadados sociais antigos para evitar duplicatas.
        page = re.sub(
            r'<meta\s+(?:property|name)=["\'](?:og:[^"\']+|twitter:[^"\']+)["\'][^>]*>\s*',
            '', page, flags=re.I
        )

        social = f"""
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="CavaloGameNews">
  <meta property="og:locale" content="pt_BR">
  <meta property="og:title" content="{html.escape(title, quote=True)}">
  <meta property="og:description" content="{html.escape(description, quote=True)}">
  <meta property="og:url" content="{html.escape(page_url, quote=True)}">
  <meta property="og:image" content="{html.escape(image, quote=True)}">
  <meta property="og:image:alt" content="{html.escape(title, quote=True)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(title, quote=True)}">
  <meta name="twitter:description" content="{html.escape(description, quote=True)}">
  <meta name="twitter:image" content="{html.escape(image, quote=True)}">
"""
        page = page.replace("</head>", social + "\n</head>", 1)

        # O index já identifica /noticias/<slug>.html e abre a notícia via posts.json.
        destination = OUTPUT_DIR / f"{slug}.html"
        destination.write_text(page, encoding="utf-8")
        gerados += 1

    print(f"Concluído: {gerados} páginas geradas em {OUTPUT_DIR}/")

if __name__ == "__main__":
    main()

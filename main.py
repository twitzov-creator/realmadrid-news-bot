import os
import requests
import xml.etree.ElementTree as ET
import json
import re
import time
from bs4 import BeautifulSoup

TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL_ID"]

SITEMAP = "https://fondoruso.ru/sitemap.xml"
DB_FILE = "published.json"

def load_db():
    try:
        with open(DB_FILE, "r") as f:
            return set(json.load(f))
    except:
        return set()

def save_db(data):
    with open(DB_FILE, "w") as f:
        json.dump(list(data), f)

def get_news():
    response = requests.get(SITEMAP, timeout=30)
    response.raise_for_status()

    root = ET.fromstring(response.content)
    urls = []

    for loc in root.iter():
        if loc.tag.endswith("loc") and loc.text:
            if "/news/" in loc.text:
                urls.append(loc.text.strip())

    return urls

def get_article(url):
    response = requests.get(url, timeout=30)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    title = soup.find("h1")
    title = title.get_text(" ", strip=True) if title else ""

    description = soup.find("meta", property="og:description")
    text = description.get("content", "") if description else ""

    image = soup.find("meta", property="og:image")
    photo = image.get("content", "") if image else ""

    if not title:
        return None

    return title, text, photo

def send_news(title, text, photo):
    message = f"⚽ <b>{title}</b>\n\n{text}"

    api = f"https://api.telegram.org/bot{TOKEN}/"

    if photo:
        result = requests.post(
            api + "sendPhoto",
            data={
                "chat_id": CHANNEL,
                "photo": photo,
                "caption": message[:1024],
                "parse_mode": "HTML"
            },
            timeout=30
        )
    else:
        result = requests.post(
            api + "sendMessage",
            data={
                "chat_id": CHANNEL,
                "text": message[:4000],
                "parse_mode": "HTML"
            },
            timeout=30
        )

    result.raise_for_status()

published = load_db()
news = get_news()

for url in reversed(news):
    if url in published:
        continue

    try:
        article = get_article(url)

        if not article:
            continue

        title, text, photo = article

        send_news(title, text, photo)

        published.add(url)
        save_db(published)

        time.sleep(2)

    except Exception as error:
        print("Ошибка:", url, error)

print("Проверка завершена")

import os
import json
import time
import html
import requests
import xml.etree.ElementTree as ET

from datetime import datetime, timedelta, timezone
from bs4 import BeautifulSoup

TOKEN = os.environ["BOT_TOKEN"]
CHANNEL = os.environ["CHANNEL_ID"]

SITEMAP = "https://fondoruso.ru/sitemap.xml"
DB_FILE = "published.json"

MOSCOW = timezone(timedelta(hours=3))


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

    news = []
    now = datetime.now(MOSCOW)
    limit = now - timedelta(hours=24)

    for item in root:
        url = None
        date = None

        for child in item:
            if child.tag.endswith("loc"):
                url = child.text

            if child.tag.endswith("lastmod"):
                date = child.text

        if not url or "/news/" not in url:
            continue

        if not date:
            continue

        try:
            published = datetime.fromisoformat(
                date.replace("Z", "+00:00")
            )

            if published.tzinfo is None:
                published = published.replace(tzinfo=MOSCOW)

            published = published.astimezone(MOSCOW)

            if published >= limit:
                news.append((published, url.strip()))

        except:
            continue

    news.sort(key=lambda x: x[0])

    return [url for date, url in news]


def get_article(url):
    response = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=30
    )

    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    title = soup.find("h1")

    if not title:
        return None

    title = title.get_text(" ", strip=True)

    description = soup.find(
        "meta",
        property="og:description"
    )

    text = ""

    if description:
        text = description.get("content", "")

    image = soup.find(
        "meta",
        property="og:image"
    )

    photo = ""

    if image:
        photo = image.get("content", "")

    return title, text, photo


def send_news(title, text, photo):
    api = f"https://api.telegram.org/bot{TOKEN}/"

    title = html.escape(title)
    text = html.escape(text)

    message = f"⚽ <b>{title}</b>"

    if text:
        message += f"\n\n{text}"

    if photo:
        result = requests.post(
            api + "sendPhoto",
            data={
                "chat_id": CHANNEL,
                "photo": photo,
                "caption": message[:1024],
                "parse_mode": "HTML"
            },
            timeout=40
        )

        if result.ok:
            return

    result = requests.post(
        api + "sendMessage",
        data={
            "chat_id": CHANNEL,
            "text": message[:4000],
            "parse_mode": "HTML"
        },
        timeout=40
    )

    result.raise_for_status()


def main():
    published = load_db()
    news = get_news()

    print("Новых публикаций за 24 часа:", len(news))

    for url in news:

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

            print("Опубликовано:", title)

            time.sleep(3)

        except Exception as error:
            print("Ошибка:", error)


if __name__ == "__main__":
    main()

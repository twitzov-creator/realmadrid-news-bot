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
PITCH_KEY = os.environ.get("PITCHAPI_KEY", "")

SITEMAP = "https://fondoruso.ru/sitemap.xml"
PITCH_API = "https://api.pitchapi.dev/v1"
DB_FILE = "published.json"

MOSCOW = timezone(timedelta(hours=3))
FOOTER = "\n\n⚽ REAL MADRID NEWS"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})


def load_db():
    try:
        with open(DB_FILE, "r") as f:
            data = json.load(f)
            return data
    except:
        return {
            "news": [],
            "events": [],
            "lineups": []
        }


def save_db(data):
    with open(DB_FILE, "w") as f:
        json.dump(data, f, ensure_ascii=False)


def telegram_message(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHANNEL,
            "text": text[:4000],
            "parse_mode": "HTML"
        },
        timeout=30
    )

    response.raise_for_status()


def telegram_photo(photo, caption):
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"

    response = requests.post(
        url,
        data={
            "chat_id": CHANNEL,
            "photo": photo,
            "caption": caption[:1024],
            "parse_mode": "HTML"
        },
        timeout=40
    )

    response.raise_for_status()


# -------------------------
# НОВОСТИ FONDORUSO
# -------------------------

def get_news():
    response = session.get(SITEMAP, timeout=30)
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
    response = session.get(url, timeout=30)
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


def publish_news(title, text, photo):
    title = html.escape(title)
    text = html.escape(text)

    message = f"⚽ <b>{title}</b>"

    if text:
        message += f"\n\n{text}"

    message += FOOTER

    if photo:
        try:
            telegram_photo(photo, message)
            return
        except Exception as error:
            print("Ошибка фото:", error)

    telegram_message(message)


def process_news(db):
    try:
        news = get_news()

        print("Новостей найдено:", len(news))

        for url in news:
            if url in db["news"]:
                continue

            try:
                article = get_article(url)

                if not article:
                    continue

                title, text, photo = article

                # Только новости о Реал Мадрид
                content = (title + " " + text).lower()

                keywords = [
                    "реал мадрид",
                    "real madrid",
                    "сливочн",
                    "королевский клуб",
                    "мадридск"
                ]

                if not any(word in content for word in keywords):
                    continue

                publish_news(title, text, photo)

                db["news"].append(url)
                save_db(db)

                print("Новость опубликована:", title)

                time.sleep(3)

            except Exception as error:
                print("Ошибка новости:", error)

    except Exception as error:
        print("Ошибка FondoRuso:", error)


# -------------------------
# PITCHAPI
# -------------------------

def pitch_get(path, params=None):
    if not PITCH_KEY:
        print("Нет PITCHAPI_KEY")
        return None

    response = session.get(
        PITCH_API + path,
        headers={"X-API-KEY": PITCH_KEY},
        params=params,
        timeout=30
    )

    response.raise_for_status()

    result = response.json()

    if "error" in result:
        print("PitchAPI:", result["error"])
        return None

    return result.get("data", result)


def get_matches():
    matches = {}

    today = datetime.now(timezone.utc).date()

    for offset in [-1, 0, 1]:
        day = today + timedelta(days=offset)

        try:
            result = pitch_get(
                "/date/" + day.isoformat(),
                {"status": "all"}
            )

            if not result:
                continue

            items = result.get("matches", [])

            for match in items:
                home = match.get("home_team", {})
                away = match.get("away_team", {})

                home_name = home.get("name", "")
                away_name = away.get("name", "")

                if (
                    "real madrid" in home_name.lower()
                    or "real madrid" in away_name.lower()
                ):
                    match_id = match.get("id")

                    if match_id:
                        matches[match_id] = match

        except Exception as error:
            print("Ошибка поиска матчей:", error)

    return matches


def get_event_name(event):
    return (
        event.get("type")
        or event.get("event_type")
        or event.get("kind")
        or ""
    ).lower()


def get_player_name(player):
    if isinstance(player, dict):
        return (
            player.get("name")
            or player.get("player_name")
            or "Неизвестный игрок"
        )

    return str(player or "Неизвестный игрок")


def get_minute(event):
    minute = event.get("minute", "")

    if minute:
        return f"{minute}'"

    return ""


def event_text(event, match):
    kind = get_event_name(event)

    player = get_player_name(
        event.get("player")
    )

    minute = get_minute(event)

    home = match.get("home_team", {}).get("name", "")
    away = match.get("away_team", {}).get("name", "")

    home_score = match.get("score_home", "")
    away_score = match.get("score_away", "")

    score = ""

    if home_score is not None and away_score is not None:
        score = f"\nСчёт: {home_score}:{away_score}"

    if kind == "goal":
        message = f"⚽ <b>ГОЛ! РЕАЛ МАДРИД!</b>\n\n{player}"

    elif kind == "yellowcard":
        message = f"🟨 <b>ЖЁЛТАЯ КАРТОЧКА</b>\n\n{player}"

    elif kind == "redcard":
        message = f"🟥 <b>КРАСНАЯ КАРТОЧКА</b>\n\n{player}"

    elif kind == "substitution":
        incoming = get_player_name(
            event.get("sub_in_player")
        )

        message = (
            "🔄 <b>ЗАМЕНА</b>\n\n"
            f"Уходит: {player}\n"
            f"Выходит: {incoming}"
        )

    elif kind == "penalty":
        message = f"⚽ <b>ПЕНАЛЬТИ</b>\n\n{player}"

    else:
        return None

    if minute:
        message += f"\n\n⏱ Минута: {minute}"

    message += score
    message += FOOTER

    return message


def process_events(db, match_id, match):
    result = pitch_get(
        f"/matches/{match_id}/events"
    )

    if not result:
        return

    events = result.get("events", [])

    for event in events:
        kind = get_event_name(event)

        if kind not in [
            "goal",
            "yellowcard",
            "redcard",
            "substitution",
            "penalty"
        ]:
            continue

        event_id = json.dumps(
            event,
            sort_keys=True,
            ensure_ascii=False
        )

        unique_id = match_id + event_id

        if unique_id in db["events"]:
            continue

        message = event_text(event, match)

        if not message:
            continue

        telegram_message(message)

        db["events"].append(unique_id)
        save_db(db)

        print("Событие опубликовано:", kind)

        time.sleep(2)


# -------------------------
# СОСТАВЫ
# -------------------------

def process_lineups(db, match_id, match):
    result = pitch_get(
        f"/matches/{match_id}/lineups"
    )

    if not result:
        return

    sides = result.get("sides", [])

    if isinstance(sides, dict):
        sides = list(sides.values())

    for side in sides:
        if not side.get("confirmed", False):
            continue

        team = side.get("team", {})
        team_name = team.get("name", "")

        if "real madrid" not in team_name.lower():
            continue

        lineup_id = match_id + team_name

        if lineup_id in db["lineups"]:
            continue

        players = side.get("starters", [])

        names = []

        for player in players:
            names.append(
                get_player_name(player)
            )

        if not names:
            continue

        message = (
            "📋 <b>СТАРТОВЫЙ СОСТАВ РЕАЛ МАДРИД</b>\n\n"
            + "\n".join(
                f"• {html.escape(name)}"
                for name in names
            )
            + FOOTER
        )

        telegram_message(message)

        db["lineups"].append(lineup_id)
        save_db(db)

        print("Состав опубликован")


# -------------------------
# ЗАПУСК
# -------------------------

def process_live(db):
    if not PITCH_KEY:
        print("Live отключён: нет API-ключа")
        return

    matches = get_matches()

    print("Матчей Реала найдено:", len(matches))

    for match_id, match in matches.items():

        try:
            process_events(db, match_id, match)

            process_lineups(db, match_id, match)

        except Exception as error:
            print("Ошибка live:", error)


def main():
    db = load_db()

    for key in ["news", "events", "lineups"]:
        if key not in db:
            db[key] = []

    process_news(db)

    process_live(db)

    save_db(db)


if __name__ == "__main__":
    main()

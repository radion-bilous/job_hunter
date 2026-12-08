"""Job monitor, stage 1: collect -> filter -> dedupe -> Telegram. No auto-apply yet."""
import hashlib
import html
import json
import os
import re
import sys
import threading
from pathlib import Path

import feedparser
import requests

SEEN_FILE = Path("seen.json")
JOBS_FILE = Path("jobs.json")
JOBS_LOCK = threading.Lock()
MAX_PER_RUN = 15
MAX_SEEN = 5000

# ---------- SOURCES (перевірте URL у браузері, див. README) ----------
FEEDS = {
    "DOU": "https://jobs.dou.ua/vacancies/feeds/?category=QA",
    "Djinni": "https://djinni.co/jobs/rss/?primary_keyword=QA+Manual",
    "Djinni (QA)": "https://djinni.co/jobs/rss/?primary_keyword=QA",
}

# ---------- FILTERS ----------
# вакансія має містити хоч одне з цього (у назві)
TITLE_MUST = ["qa", "quality assurance", "tester", "test engineer", "тестувальник", "тестувальниця"]

# якщо є в назві, відкидаємо
TITLE_STOP = [
    "junior", "trainee", "intern", "стажер", "lead", "head of", "manager",
    "sdet", "devops", "performance engineer", "security",
]

# "automation" у назві відкидаємо, якщо немає "manual"
AUTOMATION_WORDS = ["automation", "automated", "автоматиз"]

# англійська вище B2 (Upper-Intermediate B2 вважаємо прийнятним)
ENGLISH_STOP = [
    r"\bc1\b", r"\bc2\b", r"\badvanced\b", r"\bfluent\b", r"\bproficien",
    r"\bnative\b", r"\bupper[- ]?advanced\b",
]

# пріоритет: бронювання
BRON_WORDS = [
    "бронюван", "бронь", "броню", "відстрочк", "критичн",
    "military reservation", "reservation for", "deferment", "дія.сity", "дія.city",
]


def clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def classify(title: str, body: str):
    """Returns None (skip) or dict(bron=bool)."""
    t = title.lower()
    full = f"{t} {body.lower()}"

    if not any(w in t for w in TITLE_MUST):
        return None
    if any(w in t for w in TITLE_STOP):
        return None
    if any(w in t for w in AUTOMATION_WORDS) and "manual" not in t and "мануал" not in t:
        return None
    if any(re.search(p, full) for p in ENGLISH_STOP):
        return None

    return {"bron": any(w in full for w in BRON_WORDS)}


def fetch(name: str, url: str):
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (job-monitor)"})
        r.raise_for_status()
        feed = feedparser.parse(r.content)
        print(f"[{name}] {len(feed.entries)} entries")
        return feed.entries
    except Exception as e:  # noqa: BLE001
        print(f"[{name}] ERROR: {e}", file=sys.stderr)
        return None


def job_id(link: str) -> str:
    return hashlib.sha1(link.encode()).hexdigest()[:10]


def load_jobs() -> dict:
    if JOBS_FILE.exists():
        return json.loads(JOBS_FILE.read_text("utf-8"))
    return {}


def update_job(jid: str, **fields):
    with JOBS_LOCK:
        jobs = load_jobs()
        jobs.setdefault(jid, {}).update(fields)
        JOBS_FILE.write_text(json.dumps(jobs, ensure_ascii=False, indent=1), "utf-8")


def job_buttons(jid: str, link: str) -> dict:
    return {"inline_keyboard": [
        [{"text": "✅ Відгукнутись", "callback_data": f"a:{jid}"},
         {"text": "⏭ Пропустити", "callback_data": f"s:{jid}"}],
        [{"text": "⭐ Зберегти", "callback_data": f"v:{jid}"},
         {"text": "🔗 Відкрити", "url": link}],
    ]}


def send_telegram(token: str, chat_id: str, text: str, reply_markup=None):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=30)
    r.raise_for_status()


def load_seen():
    if SEEN_FILE.exists():
        return json.loads(SEEN_FILE.read_text("utf-8")), False
    return [], True  # first run


def main():
    token = os.environ["TELEGRAM_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    seen, first_run = load_seen()
    seen_set = set(seen)

    new_items, ok_feeds = [], 0
    for name, url in FEEDS.items():
        entries = fetch(name, url)
        if entries is None:
            continue
        ok_feeds += 1
        for e in entries:
            link = e.get("link") or e.get("id")
            if not link or link in seen_set:
                continue
            seen_set.add(link)
            seen.append(link)
            title = clean(e.get("title", ""))
            body = clean(e.get("summary", ""))
            verdict = classify(title, body)
            if verdict:
                new_items.append((name, title, link, verdict["bron"], body))

    if ok_feeds == 0:
        print("All feeds failed", file=sys.stderr)
        sys.exit(1)

    if first_run:
        # не засипаємо чат старими вакансіями
        send_telegram(token, chat_id,
                      f"✅ Агент запущено. Запам'ятав {len(seen)} поточних вакансій, "
                      f"надалі надсилатиму тільки нові.")
        new_items = []

    new_items.sort(key=lambda x: not x[3])  # бронь першими
    sent = 0
    for name, title, link, bron, body in new_items:
        if sent >= MAX_PER_RUN:
            break
        jid = job_id(link)
        flag = "🔥 <b>БРОНЬ</b>\n" if bron else ""
        msg = f"{flag}<b>{html.escape(title)}</b>\n{name}"
        update_job(jid, title=title, link=link, source=name, bron=bron, status="new")
        send_telegram(token, chat_id, msg, reply_markup=job_buttons(jid, link))
        sent += 1
    if len(new_items) > sent and sent >= MAX_PER_RUN:
        send_telegram(token, chat_id, f"…ще {len(new_items) - sent} вакансій не показано (ліміт за запуск).")

    SEEN_FILE.write_text(json.dumps(seen[-MAX_SEEN:], ensure_ascii=False), "utf-8")
    print(f"Done. matched={len(new_items)}")


if __name__ == "__main__":
    main()

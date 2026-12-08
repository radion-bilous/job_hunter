"""Слухає натискання кнопок і команди в Telegram."""
import html
import os
import time
from pathlib import Path

import requests

import monitor

API = "https://api.telegram.org/bot{token}/{method}"
STATUS_LABEL = {
    "applied": "✅ Відгук: відмічено",
    "skipped": "⏭ Пропущено",
    "saved": "⭐ Збережено",
}


def call(token, method, **params):
    r = requests.post(API.format(token=token, method=method), json=params, timeout=40)
    r.raise_for_status()
    return r.json()


def cover_letter(title: str) -> str:
    p = Path("cover_letter.txt")
    text = p.read_text("utf-8") if p.exists() else "Hello,\n\nI'm applying for {title}."
    return text.replace("{title}", title)


def handle_callback(token, chat_id, cq):
    if str(cq["from"]["id"]) != str(chat_id):  # відповідаємо тільки власнику
        return
    action, _, jid = cq["data"].partition(":")
    jobs = monitor.load_jobs()
    job = jobs.get(jid)
    if not job:
        call(token, "answerCallbackQuery", callback_query_id=cq["id"], text="Вакансію не знайдено")
        return

    status = {"a": "applied", "s": "skipped", "v": "saved"}.get(action)
    if not status:
        return
    monitor.update_job(jid, status=status)
    call(token, "answerCallbackQuery", callback_query_id=cq["id"], text=STATUS_LABEL[status])

    msg = cq["message"]
    # прибираємо кнопки, лишаємо статус і посилання
    call(token, "editMessageReplyMarkup", chat_id=chat_id, message_id=msg["message_id"],
         reply_markup={"inline_keyboard": [[
             {"text": STATUS_LABEL[status], "callback_data": f"n:{jid}"},
             {"text": "🔗 Відкрити", "url": job["link"]}]]})

    if status == "applied":
        text = (f"Відкрийте вакансію й відгукніться:\n{html.escape(job['link'])}\n\n"
                f"<b>Супровідний лист (скопіюйте):</b>\n<pre>{html.escape(cover_letter(job['title']))}</pre>")
        call(token, "sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
             disable_web_page_preview=True)


def handle_message(token, chat_id, m):
    if str(m["chat"]["id"]) != str(chat_id):
        return
    text = (m.get("text") or "").strip()
    jobs = monitor.load_jobs().values()
    if text.startswith("/list"):
        rows = [j for j in jobs if j.get("status") in ("applied", "saved")]
        if not rows:
            reply = "Поки порожньо."
        else:
            reply = "\n".join(f"{STATUS_LABEL[j['status']].split()[0]} {html.escape(j['title'])}\n{html.escape(j['link'])}"
                              for j in rows[-15:])
    elif text.startswith("/stats"):
        c = {}
        for j in jobs:
            c[j.get("status", "new")] = c.get(j.get("status", "new"), 0) + 1
        reply = "Статистика: " + ", ".join(f"{k}: {v}" for k, v in c.items()) if c else "Поки порожньо."
    else:
        reply = "Команди: /list: відгуки та збережені, /stats: статистика."
    call(token, "sendMessage", chat_id=chat_id, text=reply, parse_mode="HTML",
         disable_web_page_preview=True)


def poll_forever():
    token = os.environ["TELEGRAM_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    offset = None
    while True:
        try:
            params = {"timeout": 25, "allowed_updates": ["message", "callback_query"]}
            if offset:
                params["offset"] = offset
            for u in call(token, "getUpdates", **params)["result"]:
                offset = u["update_id"] + 1
                if "callback_query" in u:
                    handle_callback(token, chat_id, u["callback_query"])
                elif "message" in u:
                    handle_message(token, chat_id, u["message"])
        except Exception as e:  # noqa: BLE001
            print(f"[bot] помилка: {e}")
            time.sleep(5)

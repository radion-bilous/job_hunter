# job_hunter

Python bot that monitors QA job listings on DOU and Djinni every 30 minutes, filters them by seniority, role and English level, and sends matches to Telegram with inline Apply / Skip / Save buttons.

## Features
- Collects vacancies from DOU and Djinni RSS feeds
- Filters: Middle/Senior, manual QA (automation is optional), no English above B2
- Priority for vacancies mentioning military reservation (🔥)
- Deduplication (`seen.json`), no repeated notifications
- Telegram buttons: Apply / Skip / Save, plus `/list` and `/stats`
- Ready-made cover letter template (`cover_letter.txt`)

## Setup
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then put your bot token into .env
python run.py
```

`.env`:
```
TELEGRAM_TOKEN=<token from @BotFather>
TELEGRAM_CHAT_ID=<your chat id>
```

Never commit `.env`. Filters are configured at the top of `monitor.py`.

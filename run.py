"""Локальний запуск: вакансії кожні 30 хв + слухаємо кнопки в Telegram."""
import threading
import time
import traceback

from dotenv import load_dotenv

load_dotenv()

import bot  # noqa: E402
import monitor  # noqa: E402

INTERVAL_MIN = 30

threading.Thread(target=bot.poll_forever, daemon=True).start()

while True:
    try:
        monitor.main()
    except SystemExit:
        print("Усі джерела недоступні, спробую наступного разу")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    print(f"Наступна перевірка через {INTERVAL_MIN} хв. Закрити: Ctrl+C")
    time.sleep(INTERVAL_MIN * 60)

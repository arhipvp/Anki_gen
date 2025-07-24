Проект представляет собой Telegram-бота, который по одному слову (на русском или немецком языке) генерирует карточку ANKI с помощью LLM через OpenRouter.ai и автоматически добавляет её в локальную колоду пользователя через AnkiConnect.

---

## ⚙️ Общая архитектура

```text
[Пользователь (Telegram)]
    ↓ слово
[Telegram Bot (bot.py)]
    ↓
[Card Generator (generator.py)]
    ↓
[OpenRouter API (LLM)]
    ↓ JSON
[Telegram Bot]
    ↓
[Форматированный текст карточки + отправка пользователю]
    ↓
[AnkiSync Agent (anki_client.py)]
    ↓
[AnkiConnect API (локально)]
    ↓
[Добавление карточки в ANKI колоду]
📌 Основные этапы работы:
Пользователь отправляет слово боту

Бот определяет язык и передаёт слово генератору

Генератор формирует prompt и получает JSON от OpenRouter

Бот:

Форматирует результат для пользователя (без JSON)

Передаёт данные карточки в локальный клиент (anki_client.py)

Локальный клиент через AnkiConnect добавляет карточку в указанную колоду ANKI

🧪 Используемые технологии
Python 3.10+

python-telegram-bot

openai SDK (настройка через openrouter.ai)

requests для общения с AnkiConnect

.env файл для хранения токенов и настроек

🔐 Переменные окружения (.env)
env
Копировать
Редактировать
TELEGRAM_BOT_TOKEN=your_telegram_token
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=gpt-3.5-turbo
IMAGE_API_URL=https://image.pollinations.ai/prompt/
LEXICA_SEARCH_URL=https://lexica.art/api/v1/search?q=
GENAPI_URL=https://api.gen-api.ru/img2img/text2img
GENAPI_TOKEN=your_genapi_token
GENAPI_API_KEY=your_key_here
GENAPI_IMAGE_WIDTH=512
GENAPI_IMAGE_HEIGHT=512
GENAPI_POLL_INTERVAL_SEC=2
GENAPI_TIMEOUT_SEC=20
ANKI_CONNECT_URL=http://localhost:8765
ANKI_DECK_NAME=MyAnkiDeck
ANKI_MODEL_NAME=Basic (and reversed card)-7c609

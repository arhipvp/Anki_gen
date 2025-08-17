Проект представляет собой Telegram-бота, который по одному слову (на русском или немецком языке) генерирует карточку ANKI с помощью LLM через OpenRouter.ai и автоматически добавляет её в локальную колоду пользователя через AnkiConnect.

---

## ⚙️ Общая архитектура

```text
[Пользователь (Telegram)]
    ↓ слово
[Telegram Bot (bot/)]
    ↓
[Card Generator (generator/)]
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
GENAPI_URL=https://gen-api.ru/model/sdxl-lightning/api
GENAPI_API_KEY=your_api_key_here
GENAPI_MODEL=medium
GENAPI_IS_SYNC=false
GENAPI_IMAGE_SIZE=square_hd
GENAPI_GUIDANCE_SCALE=5.0
GENAPI_NUM_IMAGES=1
GENAPI_NEGATIVE_PROMPT="blur, unfocused, cartoon"
GENAPI_TRANSLATE_INPUT=false
GENAPI_PROMPT_EXPANSION=false
GENAPI_NUM_INFERENCE_STEPS=28
GENAPI_ENABLE_SAFETY_CHECKER=false
IMAGE_GEN_PROVIDER=genapi  # genapi | midas | pollinations
MIDAS_URL=https://gen-api.ru/model/midas/api
#MIDAS_API_KEY=your_midas_api_key
ANKI_CONNECT_URL=http://localhost:8765
ANKI_DECK_NAME=MyAnkiDeck
ANKI_MODEL_NAME=Basic (and reversed card)-7c609

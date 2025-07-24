Telegram-бот, который по одному слову (на русском или немецком) создаёт карточку ANKI с помощью OpenRouter.ai и автоматически добавляет её в локальную колоду через AnkiConnect.

---

## 🚀 Что делает бот

1. Пользователь отправляет слово в Telegram
2. Бот генерирует карточку через LLM (GPT)
3. Бот отправляет красиво отформатированный текст пользователю
4. Бот отправляет карточку в локальный Anki (через AnkiConnect)
5. При желании добавляет картинку через Pollinations. Если сервис недоступен, пробует Lexica и GenAPI
6. Если картинку создать не получилось, бот предложит сохранить карточку без неё и сообщит причину
7. Можно отправить фото с подписью. Эта картинка будет добавлена в карточку
8. Кнопка "Описать картинку" позволяет задать свой промт и получить новое изображение

---

## 💡 Пример карточки

📘 Слово: Milch
🏷️ Перевод: молоко
📖 Определение: Жидкость, которую дают коровы и пьют люди.
✍️ Пример: Ich trinke jeden Morgen Milch.
🗣️ Язык: 🇩🇪 немецкий

yaml
Копировать
Редактировать

---

## 🛠️ Установка

1. Установи Python 3.10+
2. Установи зависимости:

```bash
pip install -r requirements.txt
Создай файл `.env` на основе `.env.example`:

env
Копировать
Редактировать
TELEGRAM_BOT_TOKEN=твой_токен
OPENROUTER_API_KEY=твой_ключ
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=gpt-3.5-turbo
IMAGE_API_URL=https://image.pollinations.ai/prompt/
GENAPI_TOKEN=твой_genapi_token
LEXICA_SEARCH_URL=https://lexica.art/api/v1/search?q=
GENAPI_URL=https://api.gen-api.ru/img2img/text2img
GENAPI_API_KEY=your_key_here
GENAPI_IMAGE_WIDTH=512
GENAPI_IMAGE_HEIGHT=512
GENAPI_POLL_INTERVAL_SEC=2
GENAPI_TIMEOUT_SEC=20
ANKI_CONNECT_URL=http://localhost:8765
ANKI_DECK_NAME=НазваниеТвоейКолоды
# Укажи точное имя существующей колоды, иначе Anki вернёт ошибку "deck was not found"
ANKI_MODEL_NAME=Basic (and reversed card)-7c609
PROMPTS_FILE=prompts.json
SUPPORTED_LANGUAGES=ru,de
ENABLE_IMAGE_GENERATION=true
Запусти Telegram-бота:

bash
Копировать
Редактировать
python main.py
🔌 Требования на ПК
Установлен Anki

Установлен AnkiConnect

Anki открыт и работает

Порт 8765 доступен для входящих запросов

📁 Структура проекта
bash
Копировать
Редактировать
anki_bot/
├── main.py              # Точка входа
├── bot.py               # Telegram-логика
├── generator.py         # Генерация карточки через OpenRouter
├── anki_client.py       # Отправка карточки в ANKI
├── .env.example         # Пример настроек
├── requirements.txt     # Зависимости
├── README.md
├── System.md
├── Agents.md
└── Task.md              # Задание для Codex
📌 Возможности в будущем
Озвучка (TTS)

Генерация изображений

Разные форматы карточек (cloze, QA)

Тематические карточки
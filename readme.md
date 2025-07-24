Telegram-бот, который по одному слову (на русском или немецком) создаёт карточку ANKI с помощью OpenRouter.ai и автоматически добавляет её в локальную колоду через AnkiConnect.

---

## 🚀 Что делает бот

1. Пользователь отправляет слово в Telegram
2. Бот генерирует карточку через LLM (GPT)
3. Бот отправляет красиво отформатированный текст пользователю
4. Бот отправляет карточку в локальный Anki (через AnkiConnect)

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
IMAGE_MODEL=google/gemini-2.0-flash-exp:free
ANKI_CONNECT_URL=http://localhost:8765
ANKI_DECK_NAME=НазваниеТвоейКолоды
# Укажи точное имя существующей колоды, иначе Anki вернёт ошибку "deck was not found"
ANKI_MODEL_NAME=Basic (and reversed card)-7c609
PROMPT_TEMPLATE_DE=Сгенерируй немецкое предложение с использованием слова "{word}". Выдели это слово жирным. Затем сделай точный перевод предложения на русский. Верни JSON с полями: FrontText, BackText
PROMPT_TEMPLATE_RU=Сгенерируй перевод, определение и пример использования слова "{word}". Верни JSON с ключами: word, translation, definition, example, language
SYSTEM_PROMPT_DE=Ты помогаешь создавать простые карточки ANKI. Отвечай строго в JSON со следующими ключами: {fields}.
SYSTEM_PROMPT_RU=Ты помогаешь изучать русские слова. Отвечай строго в JSON со следующими ключами: {fields}.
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
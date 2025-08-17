Telegram-бот, который по одному слову (на русском или немецком) создаёт карточку ANKI с помощью OpenRouter.ai и автоматически добавляет её в локальную колоду через AnkiConnect.

---

## 🚀 Что делает бот

1. Пользователь отправляет слово в Telegram
2. Бот генерирует карточку через LLM (GPT)
3. Бот отправляет красиво отформатированный текст пользователю
4. Бот отправляет карточку в локальный Anki (через AnkiConnect)
5. При желании добавляет картинку через выбранный API (GenAPI, Midas, Pollinations)
6. Если картинку создать не получилось, бот предложит сохранить карточку без неё и сообщит причину
7. Можно отправить фото с подписью. Эта картинка будет добавлена в карточку
8. Кнопка "Описать картинку" позволяет задать свой промт и получить новое изображение

Подробнее шаги генерации описаны в [docs/scenario.md](docs/scenario.md).

---

## 💡 Пример карточки

```json
{
  "FrontText": "Ich trinke jeden Morgen **Milch**.",
  "BackText": "Я пью молоко каждое утро.",
  "GrammarTable": "<ul><li>Infinitiv: trinken</li><li>Pr\u00e4teritum: trank</li><li>Partizip II: getrunken</li></ul>",
  "Image": "a glass of milk on the table"
}
```

> Грамматические таблицы корректно строятся только для немецких слов. Русские слова предварительно переводятся, а затем используется перевод.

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
GENAPI_URL=https://gen-api.ru/model/sdxl-lightning/api
GENAPI_API_KEY=твой_api_key_here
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
GENAPI_TIMEOUT=60        # таймаут запросов к GenAPI (сек)
IMAGE_GEN_PROVIDER=genapi  # genapi | midas | pollinations
MIDAS_URL=https://gen-api.ru/model/midas/api
#MIDAS_API_KEY=твой_midas_api_key
ANKI_CONNECT_URL=http://localhost:8765
ANKI_DECK_NAME=НазваниеТвоейКолоды
# Укажи точное имя существующей колоды, иначе Anki вернёт ошибку "deck was not found"
ANKI_MODEL_NAME=Basic (and reversed card)-7c609
ANKI_BINARY=anki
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

Anki запустится автоматически при необходимости

Порт 8765 доступен для входящих запросов

📁 Структура проекта

```
anki_gen/
├── main.py              # точка входа
├── bot/                 # Telegram-логика
│   ├── __init__.py
│   └── ...
├── generator/           # генерация карточек через OpenRouter
│   ├── __init__.py
│   ├── llm.py
│   └── prompts.py
├── anki_client.py       # отправка карточек в Anki
├── image_generator.py   # создание изображений
├── prompts.json         # набор промптов
├── requirements.txt     # зависимости
└── tests/               # автотесты
```

## Управление промптами через Telegram
Используйте команды:
- /prompts — список языков и ключей
- /prompt_get <lang> <key> — показать текст
- /prompt_edit — изменить текст
- /prompt_new — создать новый
- /prompt_del <lang> <key> — удалить
- /reload_prompts — перечитать файл
- /settings — просмотр, редактирование и удаление промтов
- /prompt_menu — интерактивное меню просмотра, редактирования и удаления промтов

В `.env` задайте `ADMIN_IDS` через запятую с ID администраторов.

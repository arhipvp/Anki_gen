import os
from .. import MODEL_FIELDS
from anki_client import store_media_file


def attach_image(card: dict, word: str, lang: str, image_path: str | None) -> dict:
    """Добавить изображение к карточке.

    Возвращает обновлённую карточку с техническими полями ``_img_path`` и
    ``_img_error`` для дальнейшего использования.
    """
    img_error = None
    img_used: str | None = None

    if card and image_path:
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        if img_field:
            original = card.get(img_field)
            if original:
                card["_img_prompt"] = original
            card[img_field] = image_path
        else:
            if os.path.isfile(image_path):
                store_media_file(image_path)
                img_tag = f'<img src="{os.path.basename(image_path)}" />'
            else:
                img_tag = f'<img src="{image_path}" />'
            back_field = next(
                (f for f in MODEL_FIELDS if f.lower().startswith("back")),
                MODEL_FIELDS[-1],
            )
            card[back_field] = card.get(back_field, "") + "\n" + img_tag
        img_used = image_path

    card["_img_path"] = img_used
    card["_img_error"] = img_error
    return card

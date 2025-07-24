import os
import re
import openai

openai.api_key = os.getenv("OPENAI_API_KEY")


def generate_sentence(word: str) -> str:
    if openai.api_key is None:
        raise RuntimeError("OPENAI_API_KEY is not set")
    prompt = f"Compose a simple English sentence containing the word '{word}' exactly once."
    resp = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=20,
    )
    text = resp["choices"][0]["message"]["content"].strip()
    pattern = re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE)
    match = pattern.search(text)
    if match:
        text = text[:match.start()] + "**" + match.group(0) + "**" + text[match.end():]
    return text

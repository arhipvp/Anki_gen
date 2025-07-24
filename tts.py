from gtts import gTTS

def text_to_speech(text: str, file_path: str) -> None:
    tts = gTTS(text)
    tts.save(file_path)

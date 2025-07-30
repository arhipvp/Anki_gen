from dataclasses import dataclass

@dataclass
class Card:
    word: str
    translation: str = ""
    front_text: str = ""
    back_text: str = ""
    grammar_table: str = ""
    image_prompt: str = ""

    def set_translation(self, txt: str) -> None:
        self.translation = txt.strip()

    def set_front_text(self, txt: str) -> None:
        if txt.count("**") != 2 or len(txt.split()) < 5:
            raise ValueError("Invalid FrontText")
        self.front_text = txt.strip()

    def set_back_text(self, txt: str) -> None:
        if "**" not in txt:
            raise ValueError("Invalid BackText")
        self.back_text = txt.strip()

    def set_grammar_table(self, txt: str) -> None:
        clean = txt.strip()
        if clean:
            allowed_prefixes = ("<table", "<ul", "<ol", "|", "-", "*")
            if not clean.lstrip().startswith(allowed_prefixes):
                raise ValueError("Invalid GrammarTable")
        self.grammar_table = clean

    def set_image_prompt(self, txt: str) -> None:
        if len(txt.split()) > 12:
            raise ValueError("Invalid ImagePrompt")
        self.image_prompt = txt.strip()

from dataclasses import dataclass, field


@dataclass
class Card:
    word: str
    translation: str = field(default="")
    front_text: str = field(default="")
    back_text: str = field(default="")
    grammar_table: str = field(default="")
    image_prompt: str = field(default="")

    def __post_init__(self) -> None:
        """Validate and normalize initial field values."""
        self.translation = self.translation
        self.front_text = self.front_text
        self.back_text = self.back_text
        self.grammar_table = self.grammar_table
        self.image_prompt = self.image_prompt

    # --- validators -------------------------------------------------
    @staticmethod
    def _clean(txt: str) -> str:
        return txt.strip()

    @staticmethod
    def _validate_front_text(txt: str) -> str:
        txt = txt.strip()
        if not txt:
            return txt
        if txt.count("**") != 2 or len(txt.split()) < 5:
            raise ValueError("Invalid FrontText")
        return txt

    @staticmethod
    def _validate_back_text(txt: str) -> str:
        txt = txt.strip()
        # Back text may legitimately omit the highlighted word when
        # the translation uses a synonym. Previously we required the
        # presence of ``**`` which caused card generation to fail if
        # the translator did not include the expected word. Now we
        # simply return the cleaned text and allow such sentences.
        return txt

    @staticmethod
    def _validate_grammar_table(txt: str) -> str:
        clean = txt.strip()
        if clean:
            allowed_prefixes = ("<div", "<table", "<ul", "<ol", "|", "-", "*")
            if not clean.lstrip().startswith(allowed_prefixes):
                raise ValueError("Invalid GrammarTable")
        return clean

    @staticmethod
    def _validate_image_prompt(txt: str) -> str:
        txt = txt.strip()
        if not txt:
            return txt
        # Allow longer descriptions so the user can provide more than
        # one sentence when describing an image.
        if len(txt.split()) > 30:
            raise ValueError("Invalid ImagePrompt")
        return txt

    # --- attribute setting with validation -------------------------
    def __setattr__(self, name, value):
        if name == "translation":
            value = self._clean(value)
        elif name == "front_text":
            value = self._validate_front_text(value)
        elif name == "back_text":
            value = self._validate_back_text(value)
        elif name == "grammar_table":
            value = self._validate_grammar_table(value)
        elif name == "image_prompt":
            value = self._validate_image_prompt(value)
        super().__setattr__(name, value)

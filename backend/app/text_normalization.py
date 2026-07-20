import unicodedata


_SINGLE_QUOTES = "‘’‚‛"
_DOUBLE_QUOTES = "“”„‟"


def normalize_text_for_matching(text: str) -> str:
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = normalized.replace("\u00ad", "")
    for quote in _SINGLE_QUOTES:
        normalized = normalized.replace(quote, "'")
    for quote in _DOUBLE_QUOTES:
        normalized = normalized.replace(quote, '"')
    normalized = unicodedata.normalize("NFKC", normalized)
    return " ".join(normalized.split())


def _self_test() -> None:
    assert normalize_text_for_matching("  Ａ\u00ad‘B’\n") == "a'b'"
    assert normalize_text_for_matching(" \t\n ") == ""
    print("self-test passed")


if __name__ == "__main__":
    _self_test()

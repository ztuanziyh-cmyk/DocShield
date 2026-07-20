import pytest

from app.text_normalization import normalize_text_for_matching


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ""),
        (" \t\n ", ""),
        ("already normalized", "already normalized"),
        ("中文文本", "中文文本"),
        ("DocShield 中文 PDF", "docshield 中文 pdf"),
    ],
)
def test_basic_normalization(text: str, expected: str) -> None:
    result = normalize_text_for_matching(text)

    assert result == expected
    assert isinstance(result, str)


@pytest.mark.parametrize("value", [None, True, 123, b"text"])
def test_non_string_input_fails(value: object) -> None:
    with pytest.raises(TypeError, match="text must be a string"):
        normalize_text_for_matching(value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ＡＢＣ", "abc"),
        ("１２３", "123"),
        ("！＠＃", "!@#"),
        ("ﬃ", "ffi"),
    ],
)
def test_nfkc_compatibility_normalization(text: str, expected: str) -> None:
    assert normalize_text_for_matching(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("DocShield PDF", "docshield pdf"), ("Straße", "strasse")],
)
def test_casefold_normalization(text: str, expected: str) -> None:
    assert normalize_text_for_matching(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a  b", "a b"),
        ("a\tb", "a b"),
        ("a\nb", "a b"),
        ("a\rb", "a b"),
        ("  a \t\n\r b  ", "a b"),
        ("a\u2003b", "a b"),
    ],
)
def test_whitespace_normalization(text: str, expected: str) -> None:
    assert normalize_text_for_matching(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("‘a’ ‚b‛", "'a' 'b'"),
        ('“a” „b‟', '"a" "b"'),
        ("'a' \"b\"", "'a' \"b\""),
    ],
)
def test_quote_normalization(text: str, expected: str) -> None:
    assert normalize_text_for_matching(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("soft\u00adhyphen", "softhyphen"),
        ("soft-hyphen", "soft-hyphen"),
        ("en–dash", "en–dash"),
        ("em—dash", "em—dash"),
    ],
)
def test_only_soft_hyphen_is_removed(text: str, expected: str) -> None:
    assert normalize_text_for_matching(text) == expected


def test_chinese_spacing_and_punctuation_are_preserved() -> None:
    assert normalize_text_for_matching("中 文") == "中 文"
    assert normalize_text_for_matching("中文、标点。「引用」") == "中文、标点。「引用」"
    assert normalize_text_for_matching("《中文文档》") == "《中文文档》"
    assert normalize_text_for_matching("中文ABC中文 English中文") == "中文abc中文 english中文"


def test_rule_order() -> None:
    text = "  Ａ\u00ad‘B’\tStraße  "

    assert normalize_text_for_matching(text) == "a'b' strasse"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("ß\u0301", "s\u015b"), ("A\u00ad\u030a", "\u00e5")],
)
def test_post_transform_nfkc_is_idempotent(text: str, expected: str) -> None:
    first = normalize_text_for_matching(text)

    assert first == expected
    assert normalize_text_for_matching(first) == first


def test_normalization_is_idempotent_and_stable() -> None:
    text = "  ＤｏｃＳｈｉｅｌｄ\u00ad “Straße”\n中文  "
    first = normalize_text_for_matching(text)
    second = normalize_text_for_matching(text)

    assert first == second
    assert normalize_text_for_matching(first) == first

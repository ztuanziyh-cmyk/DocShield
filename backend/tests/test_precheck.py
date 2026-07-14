from hashlib import sha256

from app.precheck import precheck_pdf


def test_valid_pdf_passes() -> None:
    data = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
    result = precheck_pdf(data, max_size=100)

    assert result.ok
    assert result.is_pdf
    assert result.file_size == len(data)
    assert result.sha256 == sha256(data).hexdigest()
    assert result.error_code is None


def test_empty_file_fails() -> None:
    result = precheck_pdf(b"", max_size=100)

    assert not result.ok
    assert not result.is_pdf
    assert result.file_size == 0
    assert result.error_code == "empty_file"


def test_wrong_header_fails() -> None:
    result = precheck_pdf(b"not a pdf", max_size=100)

    assert not result.ok
    assert not result.is_pdf
    assert result.error_code == "invalid_pdf_header"


def test_size_limit_fails() -> None:
    data = b"%PDF-1.7\nlarge"
    result = precheck_pdf(data, max_size=5)

    assert not result.ok
    assert result.is_pdf
    assert result.file_size == len(data)
    assert result.error_code == "file_too_large"

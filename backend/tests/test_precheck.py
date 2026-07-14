from hashlib import sha256
from pathlib import Path

import fitz
from fastapi.testclient import TestClient

from app.main import app
from app.precheck import precheck_pdf


def make_pdf(page_count: int = 1) -> bytes:
    doc = fitz.open()
    for _ in range(page_count):
        doc.new_page(width=72, height=72)
    data = doc.tobytes()
    doc.close()
    return data


def make_encrypted_pdf(tmp_path: Path) -> bytes:
    path = tmp_path / "encrypted.pdf"
    doc = fitz.open()
    doc.new_page(width=72, height=72)
    doc.save(
        path,
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    doc.close()
    return path.read_bytes()


def make_zero_page_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 0 /Kids [] >>\nendobj\n"
        b"xref\n0 3\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"trailer\n<< /Size 3 /Root 1 0 R >>\n"
        b"startxref\n115\n%%EOF\n"
    )


def post_pdf(data: bytes, filename: str = "example.pdf") -> object:
    client = TestClient(app)
    return client.post(
        "/documents",
        files={"file": (filename, data, "application/pdf")},
    )


def test_valid_pdf_passes() -> None:
    data = make_pdf()
    result = precheck_pdf(data, max_size=len(data) + 10)

    assert result.ok
    assert result.is_pdf
    assert result.file_size == len(data)
    assert result.sha256 == sha256(data).hexdigest()
    assert result.page_count == 1
    assert not result.encrypted
    assert not result.needs_password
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
    data = make_pdf()
    result = precheck_pdf(data, max_size=len(data) - 1)

    assert not result.ok
    assert result.is_pdf
    assert result.file_size == len(data)
    assert result.error_code == "file_too_large"


def test_damaged_pdf_fails_after_header_check() -> None:
    result = precheck_pdf(b"%PDF-1.7\nbroken", max_size=100)

    assert not result.ok
    assert result.is_pdf
    assert result.error_code == "damaged_pdf"


def test_page_limit_fails() -> None:
    data = make_pdf(page_count=2)
    result = precheck_pdf(data, max_size=len(data) + 10, max_pages=1)

    assert not result.ok
    assert result.is_pdf
    assert result.page_count == 2
    assert result.error_code == "too_many_pages"


def test_zero_page_pdf_fails() -> None:
    data = make_zero_page_pdf()
    result = precheck_pdf(data, max_size=len(data) + 10)

    assert not result.ok
    assert result.is_pdf
    assert result.page_count == 0
    assert result.error_code == "empty_pdf"


def test_encrypted_pdf_fails_without_password_attempt(tmp_path: Path) -> None:
    data = make_encrypted_pdf(tmp_path)
    result = precheck_pdf(data, max_size=len(data) + 10)

    assert not result.ok
    assert result.is_pdf
    assert result.encrypted
    assert result.needs_password
    assert result.error_code == "encrypted_pdf"


def test_upload_pdf_saves_original_pdf(tmp_path: Path) -> None:
    data = make_pdf()
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = len(data) + 10
    app.state.max_pdf_pages = 200

    response = post_pdf(data)

    assert response.status_code == 200
    body = response.json()
    assert body["original_filename"] == "example.pdf"
    assert body["stored_path"] == f"data/documents/{body['id']}/original.pdf"
    assert body["sha256"] == sha256(data).hexdigest()

    disk_path = tmp_path / "data" / "documents" / body["id"] / "original.pdf"
    assert disk_path.read_bytes() == data


def test_upload_wrong_header_returns_400_and_does_not_save(tmp_path: Path) -> None:
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 100
    app.state.max_pdf_pages = 200

    response = post_pdf(b"not a pdf")

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "invalid_pdf_header"
    assert not (tmp_path / "data").exists()


def test_upload_empty_file_returns_400_and_does_not_save(tmp_path: Path) -> None:
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 100
    app.state.max_pdf_pages = 200

    response = post_pdf(b"")

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "empty_file"
    assert not (tmp_path / "data").exists()


def test_upload_too_large_returns_413_and_does_not_save(tmp_path: Path) -> None:
    data = make_pdf()
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = len(data) - 1
    app.state.max_pdf_pages = 200

    response = post_pdf(data)

    assert response.status_code == 413
    assert response.json()["detail"]["error_code"] == "file_too_large"
    assert not (tmp_path / "data").exists()


def test_upload_filename_does_not_affect_disk_path(tmp_path: Path) -> None:
    data = make_pdf()
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = len(data) + 10
    app.state.max_pdf_pages = 200

    response = post_pdf(data, filename="../../evil.pdf")

    assert response.status_code == 200
    body = response.json()
    assert body["original_filename"] == "../../evil.pdf"
    assert body["stored_path"] == f"data/documents/{body['id']}/original.pdf"
    assert (tmp_path / "data" / "documents" / body["id"] / "original.pdf").exists()
    assert not (tmp_path / "evil.pdf").exists()


def test_upload_damaged_pdf_returns_400_and_does_not_save(tmp_path: Path) -> None:
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 100
    app.state.max_pdf_pages = 200

    response = post_pdf(b"%PDF-1.7\nbroken")

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "damaged_pdf"
    assert not (tmp_path / "data").exists()


def test_upload_encrypted_pdf_returns_400_and_does_not_save(tmp_path: Path) -> None:
    data = make_encrypted_pdf(tmp_path)
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = len(data) + 10
    app.state.max_pdf_pages = 200

    response = post_pdf(data)

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "encrypted_pdf"
    assert not (tmp_path / "data").exists()


def test_upload_too_many_pages_returns_400_and_does_not_save(tmp_path: Path) -> None:
    data = make_pdf(page_count=2)
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = len(data) + 10
    app.state.max_pdf_pages = 1

    response = post_pdf(data)

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "too_many_pages"
    assert not (tmp_path / "data").exists()


def test_upload_zero_page_pdf_returns_400_and_does_not_save(tmp_path: Path) -> None:
    data = make_zero_page_pdf()
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = len(data) + 10
    app.state.max_pdf_pages = 200

    response = post_pdf(data)

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "empty_pdf"
    assert not (tmp_path / "data").exists()

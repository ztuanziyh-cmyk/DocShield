from hashlib import sha256
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.precheck import precheck_pdf


def post_pdf(data: bytes, filename: str = "example.pdf") -> object:
    client = TestClient(app)
    return client.post(
        "/documents",
        files={"file": (filename, data, "application/pdf")},
    )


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


def test_upload_pdf_saves_original_pdf(tmp_path: Path) -> None:
    data = b"%PDF-1.7\nbody"
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 100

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

    response = post_pdf(b"not a pdf")

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "invalid_pdf_header"
    assert not (tmp_path / "data").exists()


def test_upload_empty_file_returns_400_and_does_not_save(tmp_path: Path) -> None:
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 100

    response = post_pdf(b"")

    assert response.status_code == 400
    assert response.json()["detail"]["error_code"] == "empty_file"
    assert not (tmp_path / "data").exists()


def test_upload_too_large_returns_413_and_does_not_save(tmp_path: Path) -> None:
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 5

    response = post_pdf(b"%PDF-1.7\nlarge")

    assert response.status_code == 413
    assert response.json()["detail"]["error_code"] == "file_too_large"
    assert not (tmp_path / "data").exists()


def test_upload_filename_does_not_affect_disk_path(tmp_path: Path) -> None:
    data = b"%PDF-1.7\nbody"
    app.state.data_dir = tmp_path / "data"
    app.state.max_pdf_size = 100

    response = post_pdf(data, filename="../../evil.pdf")

    assert response.status_code == 200
    body = response.json()
    assert body["original_filename"] == "../../evil.pdf"
    assert body["stored_path"] == f"data/documents/{body['id']}/original.pdf"
    assert (tmp_path / "data" / "documents" / body["id"] / "original.pdf").exists()
    assert not (tmp_path / "evil.pdf").exists()

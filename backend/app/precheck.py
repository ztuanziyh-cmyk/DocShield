from hashlib import sha256

import pymupdf as fitz

from app.models import PrecheckResult


def precheck_pdf(data: bytes, max_size: int, max_pages: int = 200) -> PrecheckResult:
    file_size = len(data)
    digest = sha256(data).hexdigest()
    is_pdf = data.startswith(b"%PDF-")

    if file_size == 0:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=False,
            error_code="empty_file",
            error_message="File is empty.",
        )

    if file_size > max_size:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=is_pdf,
            error_code="file_too_large",
            error_message="File exceeds the size limit.",
        )

    if not is_pdf:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=False,
            error_code="invalid_pdf_header",
            error_message="File does not start with %PDF-.",
        )

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    # PyMuPDF can raise different exception types for damaged PDFs.
    except Exception:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=True,
            error_code="damaged_pdf",
            error_message="PDF cannot be opened.",
        )

    try:
        page_count = doc.page_count
        encrypted = doc.is_encrypted or doc.xref_get_key(-1, "Encrypt")[0] != "null"
        needs_password = bool(doc.needs_pass)
    finally:
        doc.close()

    if encrypted or needs_password:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=True,
            page_count=page_count,
            encrypted=encrypted,
            needs_password=needs_password,
            error_code="encrypted_pdf",
            error_message="PDF is encrypted or requires a password.",
        )

    if page_count <= 0:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=True,
            page_count=0,
            error_code="empty_pdf",
            error_message="PDF has no pages.",
        )

    if page_count > max_pages:
        return PrecheckResult(
            ok=False,
            file_size=file_size,
            sha256=digest,
            is_pdf=True,
            page_count=page_count,
            error_code="too_many_pages",
            error_message="PDF exceeds the page limit.",
        )

    return PrecheckResult(
        ok=True,
        file_size=file_size,
        sha256=digest,
        is_pdf=True,
        page_count=page_count,
    )


def _make_small_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page(width=72, height=72)
    data = doc.tobytes()
    doc.close()
    return data


def _self_test() -> None:
    good_data = _make_small_pdf()
    good = precheck_pdf(good_data, max_size=len(good_data) + 10)
    assert good.ok
    assert good.is_pdf
    assert good.page_count == 1

    empty = precheck_pdf(b"", max_size=100)
    assert not empty.ok
    assert empty.error_code == "empty_file"

    bad = precheck_pdf(b"hello", max_size=100)
    assert not bad.ok
    assert bad.error_code == "invalid_pdf_header"

    large = precheck_pdf(good_data, max_size=4)
    assert not large.ok
    assert large.error_code == "file_too_large"

    damaged = precheck_pdf(b"%PDF-1.7\nbroken", max_size=100)
    assert not damaged.ok
    assert damaged.error_code == "damaged_pdf"

    print("self-test passed")


if __name__ == "__main__":
    _self_test()

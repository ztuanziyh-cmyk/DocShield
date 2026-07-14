from hashlib import sha256

from app.models import PrecheckResult


def precheck_pdf(data: bytes, max_size: int) -> PrecheckResult:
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

    return PrecheckResult(
        ok=True,
        file_size=file_size,
        sha256=digest,
        is_pdf=True,
    )


def _self_test() -> None:
    good = precheck_pdf(b"%PDF-1.7\nbody", max_size=100)
    assert good.ok
    assert good.is_pdf

    empty = precheck_pdf(b"", max_size=100)
    assert not empty.ok
    assert empty.error_code == "empty_file"

    bad = precheck_pdf(b"hello", max_size=100)
    assert not bad.ok
    assert bad.error_code == "invalid_pdf_header"

    large = precheck_pdf(b"%PDF-1.7\nbody", max_size=4)
    assert not large.ok
    assert large.error_code == "file_too_large"

    print("self-test passed")


if __name__ == "__main__":
    _self_test()

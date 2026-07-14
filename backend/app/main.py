from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile

from app.models import DocumentRecord, PrecheckResult
from app.precheck import precheck_pdf

app = FastAPI(title="DocShield")
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = REPO_ROOT / "data"
DEFAULT_MAX_PDF_SIZE = 50 * 1024 * 1024
DEFAULT_MAX_PDF_PAGES = 200
READ_CHUNK_SIZE = 1024 * 1024
app.state.data_dir = DEFAULT_DATA_DIR
app.state.max_pdf_size = DEFAULT_MAX_PDF_SIZE
app.state.max_pdf_pages = DEFAULT_MAX_PDF_PAGES


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def save_prechecked_document(
    data: bytes,
    original_filename: str,
    precheck: PrecheckResult,
    data_dir: Path,
) -> DocumentRecord:
    document_id = uuid4().hex
    document_dir = data_dir / "documents" / document_id
    stored_path = document_dir / "original.pdf"
    public_path = Path("data") / "documents" / document_id / "original.pdf"
    document_dir.mkdir(parents=True, exist_ok=False)
    stored_path.write_bytes(data)

    return DocumentRecord(
        id=document_id,
        original_filename=original_filename,
        stored_path=public_path.as_posix(),
        sha256=precheck.sha256,
        file_size=precheck.file_size,
    )


@app.post("/documents", response_model=DocumentRecord)
async def create_document(file: UploadFile = File(...)) -> DocumentRecord:
    max_size = int(app.state.max_pdf_size)
    max_pages = int(app.state.max_pdf_pages)
    data = await read_upload_bytes(file, max_size)
    precheck = precheck_pdf(data, max_size=max_size, max_pages=max_pages)

    if not precheck.ok:
        raise HTTPException(
            status_code=400,
            detail={
                "error_code": precheck.error_code,
                "error_message": precheck.error_message,
            },
        )

    original_filename = file.filename or "uploaded.pdf"
    data_dir = Path(app.state.data_dir)
    return save_prechecked_document(data, original_filename, precheck, data_dir)


async def read_upload_bytes(file: UploadFile, max_size: int) -> bytes:
    chunks: list[bytes] = []
    total_size = 0

    while True:
        chunk = await file.read(READ_CHUNK_SIZE)
        if not chunk:
            break

        total_size += len(chunk)
        if total_size > max_size:
            raise HTTPException(
                status_code=413,
                detail={
                    "error_code": "file_too_large",
                    "error_message": "File exceeds the size limit.",
                },
            )

        chunks.append(chunk)

    return b"".join(chunks)


def _self_test() -> None:
    data = b"%PDF-1.7\nbody"
    precheck = PrecheckResult(
        ok=True,
        file_size=len(data),
        sha256="0" * 64,
        is_pdf=True,
        page_count=1,
    )

    with TemporaryDirectory() as temp_dir:
        record = save_prechecked_document(
            data=data,
            original_filename="../unsafe.pdf",
            precheck=precheck,
            data_dir=Path(temp_dir),
        )
        stored_path = Path(record.stored_path)
        assert stored_path.name == "original.pdf"
        assert stored_path.parent.name == record.id
        disk_path = Path(temp_dir) / "documents" / record.id / "original.pdf"
        assert disk_path.read_bytes() == data

    print("self-test passed")


if __name__ == "__main__":
    _self_test()

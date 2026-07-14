from fastapi import FastAPI

app = FastAPI(title="DocShield")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

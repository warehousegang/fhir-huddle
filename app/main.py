from fastapi import FastAPI

app = FastAPI(title="FHIR Huddle")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

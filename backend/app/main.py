from fastapi import FastAPI

app = FastAPI(title="Study Assistant")


@app.get("/health")
def health():
    return {"status": "ok", "message": "hello from the study assistant"}
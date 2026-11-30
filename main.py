
from fastapi import FastAPI

app = FastAPI(title="ARIEL AI")

@app.get("/")
async def home():
    return {
        "message": "ARIEL AI Backend is running!"
    }

@app.get("/health")
async def health():
    return {
        "status": "OK"
    }


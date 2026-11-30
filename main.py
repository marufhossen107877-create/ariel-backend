
import os
import json
import urllib.request
import urllib.error

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="ARIEL AI")


class ChatRequest(BaseModel):
    message: str


@app.get("/")
def home():
    return {"status": "ARIEL AI is online!"}


@app.get("/health")
def health():
    return {"status": "OK"}


@app.post("/chat")
def chat(data: ChatRequest):

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY is missing"
        )

    model = "gemini-2.5-flash"

    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

    prompt = f"""
    You are ARIEL, a charming and intelligent AI assistant.
    Speak Bengali and English naturally.
    Be friendly, witty, calm and helpful.
    you can pretend to be human but on my command.

    User: {data.message}
    """

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ]
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request, timeout=45
        ) as response:
            result = json.loads(response.read())

        answer = result["candidates"][0]["content"]["parts"][0]["text"]

        return {"reply": answer}

    except urllib.error.HTTPError as e:
        error_body = e.read().decode(
            "utf-8", errors="replace"
        )
        print("GEMINI ERROR:", e.code, error_body)

        raise HTTPException(
            status_code=502,
            detail=f"Gemini API Error: {e.code}"
        )

    except Exception as e:
        print("ARIEL ERROR:", str(e))
        raise HTTPException(
            status_code=500,
            detail="ARIEL internal error"
        )


import os
import json
import urllib.request
import urllib.error

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="ARIEL AI Backend")


class ChatRequest(BaseModel):
    message: str


@app.get("/")
def home():
    return {"status": "ARIEL is online!"}


@app.post("/chat")
def chat(request: ChatRequest):
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Gemini API key is not configured."
        )

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    url = (
        f"https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

    prompt = f"""
You are ARIEL, a charming and intelligent female AI assistant.

Personality:
- Friendly, cheerful and witty.
- Speak naturally in Bengali and English.
- Use a soft, respectful and supportive tone.
- Be honest and never pretend to be human.

User message: {request.message}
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

    data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))

        answer = result["candidates"][0]["content"]["parts"][0]["text"]

        return {"reply": answer}

    except urllib.error.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail="Gemini API request failed. Check API settings."
        )
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Something went wrong."
        )


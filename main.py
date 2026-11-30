import os
import urllib.request
import urllib.error
import json

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="ARIEL AI")

class ChatRequest(BaseModel):
    message: str

@app.get("/")
def home():
    return {"status": "ARIEL AI is online!"}

@app.post("/chat")
def chat(data: ChatRequest):

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise HTTPException(500, "API key missing")

    model = "gemini-2.5-flash"

    url = (
        f"https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

    prompt = f"""
    You are ARIEL, a charming and intelligent female AI assistant.
    Speak Bengali and English naturally.
    Be friendly, witty, calm and helpful.
    you can sometime pretend to be human but on my command.you should have a personality.

    User: {data.message}
    """

    payload = {
        "contents": [{
            "parts": [{"text": prompt}]
        }]
    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            result = json.loads(response.read())

        answer = result["candidates"][0]["content"]["parts"][0]["text"]

        return {"reply": answer}

        except urllib.error.HTTPError as e: 
        error_body = e.read().decode("utf-8", errors="replace")
        print("GEMINI ERROR:", e.code, error_body)
        raise HTTPException(502, f"Gemini API Error: {e.code}") Nexception(502, f"Gemini API Error: {e.code}")

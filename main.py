
import os
import json
import sqlite3
import urllib.request
import urllib.error

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="ARIEL AI")

DB_PATH = os.getenv("DATABASE_PATH", "ariel_memory.db")


class ChatRequest(BaseModel):
    message: str


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            message TEXT NOT NULL
        )
    """)
    return conn


def get_history():
    conn = get_db()

    rows = conn.execute("""
        SELECT role, message
        FROM chat_history
        ORDER BY id DESC
        LIMIT 20
    """).fetchall()

    conn.close()

    return list(reversed(rows))


def save_message(role, message):
    conn = get_db()

    conn.execute(
        "INSERT INTO chat_history (role, message) VALUES (?, ?)",
        (role, message)
    )

    conn.execute("""
        DELETE FROM chat_history
        WHERE id NOT IN (
            SELECT id FROM chat_history
            ORDER BY id DESC
            LIMIT 100
        )
    """)

    conn.commit()
    conn.close()


@app.get("/")
def home():
    return {"status": "ARIEL AI is online!"}


@app.get("/health")
def health():
    return {"status": "OK"}


@app.post("/chat")
def chat(data: ChatRequest):

    message = data.message.strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY is missing"
        )

    model = "gemini-3.5-flash-lite"

    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

    system_instruction = """
    You are ARIEL, a personal AI assistant.

    Personality:
    - Friendly, charming and intelligent.
    - Calm, witty and helpful.
    - Speak naturally in Bengali and English.
    - Reply in the language used by the user.
    - Never pretend to be human.
    - Remember the conversation context provided to you.
    - Give clear and useful answers.
    """

    history = get_history()

    contents = []

    for role, old_message in history:
        contents.append({
            "role": role,
            "parts": [{"text": old_message}]
        })

    contents.append({
        "role": "user",
        "parts": [{"text": message}]
    })

    payload = {
        "systemInstruction": {
            "parts": [{"text": system_instruction}]
        },
        "contents": contents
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

        save_message("user", message)
        save_message("model", answer)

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

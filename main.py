
import os
import re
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

    conn.execute("""
        CREATE TABLE IF NOT EXISTS personal_memory (
            memory_key TEXT PRIMARY KEY,
            memory_value TEXT NOT NULL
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


def save_memory(key, value):
    value = value.strip()

    if not value:
        return

    conn = get_db()

    conn.execute("""
        INSERT OR REPLACE INTO personal_memory
        (memory_key, memory_value)
        VALUES (?, ?)
    """, (key, value))

    conn.commit()
    conn.close()


def get_memories():
    conn = get_db()

    rows = conn.execute("""
        SELECT memory_key, memory_value
        FROM personal_memory
        ORDER BY memory_key
    """).fetchall()

    conn.close()
    return rows


def learn_memory(message):
    # Bengali and English name detection
    patterns = [
        r"আমার নাম\s+(.+)",
        r"my name is\s+(.+)",
        r"i am called\s+(.+)"
    ]

    for pattern in patterns:
        match = re.search(pattern, message, re.IGNORECASE)

        if match:
            name = match.group(1).strip()
            name = re.split(r"[।.!?\n]", name)[0].strip()

            if name:
                save_memory("name", name)
            break

    # Explicit memory instruction
    remember_patterns = [
        r"মনে রেখো\s+(.+)",
        r"মনে রাখবে\s+(.+)",
        r"remember that\s+(.+)",
        r"remember\s+(.+)"
    ]

    for pattern in remember_patterns:
        match = re.search(
            pattern, message, re.IGNORECASE
        )

        if match:
            fact = match.group(1).strip()

            if fact:
                save_memory("personal_note", fact)
            break


@app.get("/")
def home():
    return {"status": "ARIEL AI is online!"}


@app.get("/health")
def health():
    return {"status": "OK"}


@app.get("/memory")
def view_memory():
    memories = get_memories()

    return {
        "total": len(memories),
        "memories": [
            {"key": key, "value": value}
            for key, value in memories
        ]
    }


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

    # Learn explicit personal facts
    learn_memory(message)

    # Load saved personal memories
    memories = get_memories()

    memory_text = "\n".join(
        f"{key}: {value}"
        for key, value in memories
    )

    system_instruction = f"""
    You are ARIEL, a personal AI assistant.

    Personality:
    - Friendly, charming and intelligent.
    - Calm, witty and helpful.
    - Speak naturally in Bengali and English.
    - Reply in the language used by the user.
    - Never pretend to be human.
    - Give clear and useful answers.

    PERSONAL MEMORY:
    {memory_text if memory_text else "No personal memories saved yet."}

    Use saved personal memories when relevant.
    Never invent personal facts.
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

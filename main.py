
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

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"


class ChatRequest(BaseModel):
    message: str


class MemoryRequest(BaseModel):
    key: str
    value: str


class MemoryDeleteRequest(BaseModel):
    key: str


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
    patterns = [
        (r"আমার নাম\s+(.+)", "name"),
        (r"my name is\s+(.+)", "name"),
        (r"মনে রেখো\s+(.+)", "personal_note"),
        (r"remember that\s+(.+)", "personal_note")
    ]

    for pattern, key in patterns:
        match = re.search(pattern, message, re.IGNORECASE)

        if match:
            value = match.group(1).strip()
            value = re.split(r"[।.!?\n]", value)[0].strip()

            if value:
                save_memory(key, value)

            break


def generate_reply(message, system_instruction, history):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise Exception("GROQ_API_KEY is missing")

    messages = [
        {
            "role": "system",
            "content": system_instruction
        }
    ]

    for role, old_message in history:

        # পুরোনো Gemini history-ও সমর্থন করবে
        if role == "model":
            role = "assistant"

        if role in ("user", "assistant"):
            messages.append({
                "role": role,
                "content": old_message
            })

    messages.append({
        "role": "user",
        "content": message
    })

    payload = {
        "model": GROQ_MODEL,
        "messages": messages
    }

    request = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}"
        },
        method="POST"
    )

    with urllib.request.urlopen(
        request, timeout=90
    ) as response:

        result = json.loads(response.read())

    choices = result.get("choices", [])

    if not choices:
        raise Exception("Groq returned no answer.")

    answer = choices[0].get(
        "message", {}
    ).get("content", "")

    if isinstance(answer, list):
        answer = "\n".join(
            item.get("text", "")
            for item in answer
            if isinstance(item, dict)
        )

    answer = str(answer).strip()

    if not answer:
        raise Exception("Groq returned an empty answer.")

    return answer


@app.get("/")
def home():
    return {
        "status": "ARIEL AI is online!",
        "ai_provider": "Groq",
        "model": GROQ_MODEL,
        "internet_search": "not_configured"
    }


@app.get("/health")
def health():
    return {
        "status": "OK",
        "ai_provider": "Groq",
        "internet_search": "not_configured"
    }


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


@app.post("/memory/update")
def update_memory(data: MemoryRequest):

    key = data.key.strip()
    value = data.value.strip()

    if not key or not value:
        raise HTTPException(
            status_code=400,
            detail="Key and value cannot be empty"
        )

    save_memory(key, value)

    return {
        "status": "updated",
        "key": key,
        "value": value
    }


@app.post("/memory/delete")
def delete_memory(data: MemoryDeleteRequest):

    key = data.key.strip()

    if not key:
        raise HTTPException(
            status_code=400,
            detail="Key cannot be empty"
        )

    conn = get_db()

    cursor = conn.execute(
        "DELETE FROM personal_memory WHERE memory_key = ?",
        (key,)
    )

    conn.commit()
    deleted = cursor.rowcount
    conn.close()

    return {
        "status": "deleted" if deleted else "not_found",
        "key": key
    }


@app.post("/chat")
def chat(data: ChatRequest):

    message = data.message.strip()

    if not message:
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty"
        )

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GROQ_API_KEY is missing"
        )

    learn_memory(message)

    memories = get_memories()

    memory_text = "\n".join(
        f"{key}: {value}"
        for key, value in memories
    )

    system_instruction = f"""
You are ARIEL, a personal AI assistant.

PERSONALITY:
- Friendly, charming and intelligent.
- Calm, witty and helpful.
- Speak naturally in Bengali and English.
- Reply in the language used by the user.
- Never pretend to be human.
- Give clear and useful answers.
- Address the user naturally.

PERSONAL MEMORY:
{memory_text if memory_text else "No memories saved."}

MEMORY RULES:
- Use saved memories when relevant.
- Never invent personal facts.
- Do not claim to remember something that is not saved.
- Respect the user's corrections.

INTERNET:
- Live web search is not currently configured.
- Never pretend to have searched the internet.
- Be honest if current information cannot be verified.

IDENTITY:
Your name is ARIEL.
You are the user's personal AI assistant.
"""

    history = get_history()

    try:

        answer = generate_reply(
            message,
            system_instruction,
            history
        )

        save_message("user", message)
        save_message("assistant", answer)

        return {
            "reply": answer,
            "ai_provider": "Groq",
            "model": GROQ_MODEL,
            "internet_search": "not_configured"
        }

    except urllib.error.HTTPError as e:

        error_body = e.read().decode(
            "utf-8", errors="replace"
        )

        print("GROQ ERROR:", e.code, error_body)

        raise HTTPException(
            status_code=502,
            detail=f"Groq API Error: {e.code}"
        )

    except urllib.error.URLError as e:

        print("NETWORK ERROR:", str(e))

        raise HTTPException(
            status_code=502,
            detail="Could not connect to Groq API"
        )

    except Exception as e:

        print("ARIEL ERROR:", str(e))

        raise HTTPException(
            status_code=500,
            detail="ARIEL internal error"
        )

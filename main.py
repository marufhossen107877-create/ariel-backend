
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


def get_search_sources(result):
    sources = []
    seen = set()

    try:
        candidates = result.get("candidates", [])

        if not candidates:
            return sources

        metadata = candidates[0].get(
            "groundingMetadata", {}
        )

        chunks = metadata.get("groundingChunks", [])

        for chunk in chunks:
            web = chunk.get("web", {})

            title = web.get("title", "Web Source")
            uri = web.get("uri", "")

            if uri and uri not in seen:
                seen.add(uri)
                sources.append({
                    "title": title,
                    "uri": uri
                })

    except Exception as e:
        print("SOURCE ERROR:", str(e))

    return sources


def generate_reply(message, system_instruction, history):

    api_key = os.getenv("GEMINI_API_KEY")

    model = "gemini-3.5-flash-lite"

    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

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

        "contents": contents,

        # GOOGLE SEARCH GROUNDING
        "tools": [
            {
                "googleSearch": {}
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

    with urllib.request.urlopen(
        request, timeout=60
    ) as response:

        result = json.loads(response.read())

    candidates = result.get("candidates", [])

    if not candidates:
        raise Exception("Gemini returned no answer.")

    parts = candidates[0].get(
        "content", {}
    ).get("parts", [])

    answer_parts = []

    for part in parts:
        if "text" in part:
            answer_parts.append(part["text"])

    answer = "\n".join(answer_parts).strip()

    if not answer:
        raise Exception("Gemini returned an empty answer.")

    sources = get_search_sources(result)

    if sources:
        answer += "\n\nSources:\n"

        for source in sources[:5]:
            answer += (
                "\n- "
                + source["title"]
                + "\n  "
                + source["uri"]
            )

    return answer


@app.get("/")
def home():
    return {
        "status": "ARIEL AI is online!",
        "internet_search": "Google Search Grounding enabled"
    }


@app.get("/health")
def health():
    return {
        "status": "OK",
        "internet_search": "enabled"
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

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY is missing"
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

    INTERNET SEARCH:
    - You have access to Google Search.
    - Search the web when the user asks for current,
      latest, recent or time-sensitive information.
    - Search when reliable up-to-date facts are needed.
    - Do not search unnecessarily for simple conversation,
      basic explanations or creative writing.
    - Never pretend you searched if you did not.
    - Use information from search results carefully.
    - Mention uncertainty when sources disagree.
    - Include relevant source information in your answer.

    PERSONAL MEMORY:
    {memory_text if memory_text else "No memories saved."}

    Use saved memories when relevant.
    Never invent personal facts.
    """

    history = get_history()

    try:

        answer = generate_reply(
            message,
            system_instruction,
            history
        )

        save_message("user", message)
        save_message("model", answer)

        return {
            "reply": answer,
            "internet_search": "enabled"
        }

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

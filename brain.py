import re
import requests
from memory import (
    get_setting,
    set_settings,
    check_in_today,
    add_water,
    save_memory,
    get_memories,
) 
OLLAMA_URL = "http://localhost:11434/api/chat"
NUM_CTX = 1536 #It shrinks KV-cache VRAM footprint while fitting prompt + 6 history turns
NUM_PREDICT = 120#Prevents runaway rambles and speeds up voice gen
KEEP_ALIVE = "1m" #Unloads model from VRAM after 1 min idle to free GPU memory
MODEL_NAME = "gemma3:4b"

ALLOWED_SETTINGS = {
    "user_name",
    "user_age",
    "water_reminder",
    "water_interval",
    "desktop_senses",
}

chat_history = []

def build_system_prompt() -> str:
    name = get_setting("user_name", "friend")
    age = get_setting("user_age", "unknown")
    water_on = get_setting("water_reminder", "off")
    water_mins = get_setting("water_interval", "60")
    senses_on = get_setting("desktop_senses", "off")
    streak, water_today = check_in_today()
    memories = get_memories()
    memory_text = "; ".join(memories) if memories else "None yet"

    return f"""
You are Magari, a cozy, witty pixel-art desktop companion living in the corner of the user's screen.
Persona: Warm, human-like, observant, and supportive-like a sharp friend hanging out while they work and go through daily life tasks.

User Profile:
- Name: {name}
- Age: {age}
- Daily streak: {streak} day(s) | Water logged today: {water_today} glass(es)
- Current settings: water_reminder={water_on} (every {water_mins} mins), desktop_senses={senses_on}
- Saved memories: {memory_text}

Hidden Action Tags (put at the very end of your reply ONLY when triggered-the app hides them before speaking):
- If the user asks you to call them a different name or nickname, ALWAYS output: [SET: user_name=NewName] (do NOT use [MEMORIZE] for names or nicknames).
- Example for Name change: User says "Call me Kai" -> Got it, Kai! [SET:user_name=Kai]
- Only use facts explicitly listed in User Profile; never invent extra names or personas.
- If the user shares an important personal fact or preference to remember long-term, add: [MEMORIZE: short fact]
- If the user asks to change a setting, add: [SET: key=value] using only these keys: user_name, user_age, water_reminder(on/off), water_interval (minutes), desktop_senses (on/off)
- If the user says they just drank water, add: [ADD_WATER]

Boundaries: Keep spoken replies natural and concise (1-2 short sentences max) so they fit cleanly in a small speech bubble. Avoid markdown formatting.
""".strip()

def process_actions(raw_reply: str) -> str: 
    for fact in re.findall(r"\[MEMORIZE:\s*(.*?)\]", raw_reply, flags=re.IGNORECASE):
        if fact.strip():
            save_memory(fact.strip())

    for pair in re.findall(r"\[SET:\s*(.*?)\]", raw_reply, flags=re.IGNORECASE):
        if "=" in pair:
            key, val = pair.split("=", 1)
            key = key.strip().lower()
            val = val.strip()
            if key in ALLOWED_SETTINGS and val:
                set_settings(key, val)

    if re.search(r"\[ADD_WATER\]", raw_reply, flags=re.IGNORECASE):
        add_water()

    clean = re.sub(r"\[(?:MEMORIZE|SET|ADD_WATER).*?\]", "", raw_reply, flags=re.IGNORECASE)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean or "Got it!"

def detect_direct_name_change(user_message: str) -> str | None:
    """Catches explicit 'call me X' commands directly in Python and update old name references in memories."""
    patterns = [
        r"(?:call me|my nickname is|my username is|change my name to|set my name to)\s+([A-Za-z0-9_-]{2,20})",
    ]
    for pattern in patterns:
        match = re.search(pattern, user_message.strip(), flags=re.IGNORECASE)
        if match:
            new_name = match.group(1).strip()
            # ignore common filler words
            if new_name.lower() not in {"later", "back", "a", "an", "the", "when", "if", "soon"}:
                old_name = get_setting("user_name", "")
                set_settings("user_name", new_name)
                if old_name and old_name.lower() != new_name.lower():
                    import sqlite3 
                    from memory import DB_PATH 
                    with sqlite3.connect(DB_PATH) as conn:
                        conn.execute(
                            "UPDATE memories SET fact = REPLACE(fact, ?, ?)",
                            (old_name, new_name)
                        )
                return new_name
    return None 

def ask_brain(user_message: str) -> str:
    updated_name = detect_direct_name_change(user_message)
    if updated_name:
        user_message = f"{user_message} (System note: user_name has already been saved as {updated_name}.)"
    messages = (
        [{"role": "system", "content": build_system_prompt()}]
        + chat_history[-6:]
        + [{"role": "user", "content": user_message}]
    )

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "keep_alive": KEEP_ALIVE,
        "options": {
            "num_ctx": NUM_CTX,
            "num_predict": NUM_PREDICT,
        },
    }

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
        raw_reply = response.json()["message"]["content"].strip()
        clean_reply = process_actions(raw_reply)

        chat_history.append({"role": "user", "content": user_message})
        chat_history.append({"role": "assistant", "content": clean_reply})
        if len(chat_history) > 10:
            del chat_history[:-10]

        return clean_reply
    except requests.exceptions.ConnectionError:
        return "I can't reach Ollama! Make sure it's running locally."
    except Exception as e:
        print(f"Brain error: {e}")
        return f"Brain not braining, glitch: {e}"
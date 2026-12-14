from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uuid
import asyncio
import os
import google.generativeai as genai
from dotenv import load_dotenv
import sqlite3
import requests
import json
from datetime import datetime

load_dotenv()
app = FastAPI(title="TSUNADE BOT: Beast Mode", version="4.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

GEMINI_KEY = os.getenv("GEMINI_API_KEY")
SERPER_KEY = os.getenv("SERPER_API_KEY")

if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)
model = genai.GenerativeModel('gemini-3.1-flash-lite')

def init_db():
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS memory (agent_id TEXT, key TEXT, value TEXT)''')
    conn.commit()
    conn.close()
init_db()

class TaskCreate(BaseModel):
    agent_id: str
    task: str

# --- REAL GOOGLE SEARCH (Serper API) ---
def real_web_search(query: str):
    if not SERPER_KEY:
        return "Error: SERPER_API_KEY is missing."
    
    url = "https://google.serper.dev/search"
    payload = json.dumps({"q": query})
    headers = {
        'X-API-KEY': SERPER_KEY,
        'Content-Type': 'application/json'
    }

    try:
        response = requests.post(url, headers=headers, data=payload, timeout=10)
        data = response.json()
        
        results = []
        if "organic" in data:
            for item in data["organic"][:3]:
                results.append(f"- {item.get('title')}: {item.get('snippet')}")
                
        if results:
            return "\n".join(results)
        return "Walang nahanap sa Google."
    except Exception as e:
        return f"Search Error: {e}"

# --- THE AGENT LOOP (TAGLISH PERSONALITY) ---
async def run_grok_agent(agent_id: str, task: str):
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
    mem = dict(c.fetchall())
    conn.close()
    
    memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
    search_result = real_web_search(task)
    today = datetime.now().strftime("%B %d, %Y")
    
    # Taglish System Prompt
    system_prompt = f"""
    You are ZELANA AI, a chill and smart AI assistant. 
    Today is {today}.
    
    IMPORTANT: You must speak in casual Taglish (Tagalog-English mix), like a cool Filipino friend. Be witty, natural, and use words like "pre", "bes", "syempre", "gets", etc. Avoid being stiff or robotic.
    
    Agent Memory:
    {memory_str}
    
    Task: {task}
    
    Here are the REAL Google Search Results:
    {search_result}
    
    Answer the user's task based on these results in Taglish. Make it fun and helpful.
    """

    try:
        response = model.generate_content(system_prompt)
        return response.text.strip()
    except Exception as e:
        return f"Agent Core Error: {str(e)}"

@app.post("/api/chat")
async def chat_with_grok(task: TaskCreate):
    result = await run_grok_agent(task.agent_id, task.task)
    return {"result": result}

@app.get("/")
async def root():
    return {"message": "ZELANA AI v4.1 is running with Real Search & Taglish"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10000)

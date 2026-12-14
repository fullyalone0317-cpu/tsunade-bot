from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uuid
import asyncio
import os
from playwright.async_api import async_playwright
import google.generativeai as genai
from dotenv import load_dotenv
import sqlite3
import subprocess
import requests

load_dotenv()
app = FastAPI(title="TSUNADE BOT: Beast Mode", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

GEMINI_KEY = os.getenv("GEMINI_API_KEY")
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

# --- FAST SEARCH API (Walang browser, mabilis) ---
def fast_web_search(query: str):
    try:
        # DuckDuckGo Instant Answer API (Libre at mabilis)
        res = requests.get(f"https://api.duckduckgo.com/?q={query}&format=json", timeout=10)
        data = res.json()
        abstract = data.get("AbstractText", "")
        if abstract:
            return abstract
        return "No direct answer found in DuckDuckGo API."
    except Exception as e:
        return f"Search Error: {e}"

def system_execute(command: str):
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=10)
        return result.stdout if result.stdout else result.stderr
    except Exception as e:
        return str(e)

# --- THE AGENT LOOP (Walang Browser Automation) ---
async def run_grok_agent(agent_id: str, task: str):
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
    mem = dict(c.fetchall())
    conn.close()
    
    memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
    
    system_prompt = f"""
    You are Grok Bot, an AI agent.
    Memory: {memory_str}
    Task: {task}
    
    Use the search results below to answer the task.
    """
    
    # Direct API Search (Fast)
    search_result = fast_web_search(task)
    
    final_prompt = f"""
    Task: {task}
    
    Search Result:
    {search_result}
    
    Provide the FINAL_ANSWER based on this content.
    """
    
    try:
        final_response = model.generate_content(final_prompt)
        return final_response.text.strip()
    except Exception as e:
        return f"Agent Core Error: {e}"

@app.post("/api/chat")
async def chat_with_grok(task: TaskCreate):
    result = await run_grok_agent(task.agent_id, task.task)
    return {"result": result}

@app.get("/")
async def root():
    return {"message": "TSUNADE BOT Beast Mode v3.0 is running"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10000)

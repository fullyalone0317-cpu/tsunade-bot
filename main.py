from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uuid
import asyncio
import os
import base64
import json
import re
import google.generativeai as genai
from dotenv import load_dotenv
import sqlite3
import requests
from datetime import datetime
from bs4 import BeautifulSoup

load_dotenv()
app = FastAPI(title="ZELANA AI Autonomous", version="10.0.0")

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

class ImageUpload(BaseModel):
    agent_id: str
    image_base64: str
    mime_type: str = "image/jpeg"

# --- TOOLS ---
def tool_search(query: str):
    if not SERPER_KEY:
        return "Search API key missing."
    url = "https://google.serper.dev/search"
    payload = json.dumps({"q": query})
    headers = {'X-API-KEY': SERPER_KEY, 'Content-Type': 'application/json'}
    try:
        res = requests.post(url, headers=headers, data=payload, timeout=10)
        data = res.json()
        results = []
        if "organic" in data:
            for item in data["organic"][:3]:
                results.append(f"- {item.get('title')}: {item.get('snippet')}")
        return "\n".join(results) if results else "No results found."
    except Exception as e:
        return f"Search error: {e}"

def tool_read(url: str):
    try:
        res = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        soup = BeautifulSoup(res.text, 'html.parser')
        for s in soup(["script", "style"]): s.decompose()
        return soup.get_text(separator=' ', strip=True)[:2500]
    except Exception as e:
        return f"Read error: {e}"

def tool_crypto(coin: str):
    try:
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin.lower()}&vs_currencies=usd,php&include_24hr_change=true"
        res = requests.get(url, timeout=10).json()
        if coin.lower() in res:
            info = res[coin.lower()]
            return f"{coin.capitalize()}: USD ${info.get('usd')}, PHP ₱{info.get('php')}, 24h {info.get('usd_24h_change',0):.2f}%"
        return f"Coin '{coin}' not found."
    except Exception as e:
        return f"Crypto error: {e}"

def tool_screenshot(url: str):
    try:
        api = f"https://api.microlink.io/?url={url}&screenshot=true&meta=false"
        data = requests.get(api, timeout=20).json()
        if data.get("status") == "success":
            return f"SCREENSHOT_URL:{data['data']['screenshot']['url']}"
        return "Screenshot failed."
    except Exception as e:
        return f"Screenshot error: {e}"

# --- AUTONOMOUS REACT LOOP ---
async def autonomous_agent(agent_id: str, task: str):
    # Get memory
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
    mem = dict(c.fetchall())
    conn.close()
    memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
    
    # System prompt for autonomous reasoning
    system_prompt = f"""
You are ZELANA AI, an autonomous AI agent. You think step-by-step and use tools to complete tasks.
Speak in casual Taglish like a cool Filipino friend.

Memory:
{memory_str}

You have these tools:
- SEARCH(query) : Search Google
- READ(url) : Read website content
- CRYPTO(coin) : Get crypto price
- SCREENSHOT(url) : Take screenshot of website

TO USE A TOOL, respond EXACTLY in this format:
THOUGHT: [your reasoning]
ACTION: [TOOL_NAME]
ARGUMENT: [argument]

If you have the final answer, respond:
THOUGHT: I have the answer.
FINAL: [your answer in Taglish]

Task: {task}
"""
    
    # Max 3 reasoning loops
    for step in range(3):
        try:
            response = model.generate_content(system_prompt)
            text = response.text.strip()
            
            # Check for FINAL answer
            if "FINAL:" in text:
                return text.split("FINAL:")[-1].strip()
            
            # Check for ACTION
            if "ACTION:" in text and "ARGUMENT:" in text:
                action = text.split("ACTION:")[1].split("ARGUMENT:")[0].strip().upper()
                arg = text.split("ARGUMENT:")[1].strip()
                
                # Execute tool
                if "SEARCH" in action:
                    result = tool_search(arg)
                elif "READ" in action:
                    result = tool_read(arg)
                elif "CRYPTO" in action:
                    result = tool_crypto(arg)
                elif "SCREENSHOT" in action:
                    result = tool_screenshot(arg)
                else:
                    result = f"Unknown tool: {action}"
                
                # Feed result back and continue loop
                system_prompt += f"\n\nObservation from {action}: {result}\n\nContinue reasoning."
            else:
                # No clear action, treat as final
                return text
        except Exception as e:
            return f"Autonomous loop error: {e}"
    
    return "I tried my best but couldn't complete the task. Can you rephrase?"

# --- VISION ---
def analyze_image_url(image_url: str):
    try:
        res = requests.get(image_url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        res.raise_for_status()
        img_bytes = res.content
        mime = 'image/png' if 'png' in res.headers.get('Content-Type','').lower() else 'image/jpeg'
        b64 = base64.b64encode(img_bytes).decode('utf-8')
        prompt = "You are ZELANA AI. Speak in casual Taglish. Analyze this image and explain what you see like a friend."
        result = model.generate_content([prompt, {"mime_type": mime, "data": b64}])
        return result.text.strip()
    except Exception as e:
        return f"Vision error: {e}"

def analyze_uploaded_image(b64: str, mime: str):
    try:
        prompt = "You are ZELANA AI. Speak in casual Taglish. Analyze this image and explain what you see like a friend."
        result = model.generate_content([prompt, {"mime_type": mime, "data": b64}])
        return result.text.strip()
    except Exception as e:
        return f"Upload vision error: {e}"

# --- ENDPOINTS ---
@app.post("/api/chat")
async def chat(task: TaskCreate):
    result = await autonomous_agent(task.agent_id, task.task)
    return {"result": result}

@app.post("/api/vision/upload")
async def vision_upload(task: ImageUpload):
    result = analyze_uploaded_image(task.image_base64, task.mime_type)
    return {"result": result}

@app.post("/api/vision")
async def vision_url(task: TaskCreate):
    result = analyze_image_url(task.task)
    return {"result": result}

@app.get("/")
async def root():
    return {"message": "ZELANA AI Autonomous v10.0 is running"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10000)

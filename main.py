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
from bs4 import BeautifulSoup

load_dotenv()
app = FastAPI(title="ZELANA AI Backend", version="5.0.0")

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
    headers = {'X-API-KEY': SERPER_KEY, 'Content-Type': 'application/json'}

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

# --- CRYPTO PRICE TRACKER (CoinGecko API - Free) ---
def get_crypto_price(coin: str):
    try:
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin.lower()}&vs_currencies=usd,php&include_24hr_change=true"
        response = requests.get(url, timeout=10)
        data = response.json()
        
        if coin.lower() in data:
            info = data[coin.lower()]
            usd = info.get('usd', 'N/A')
            php = info.get('php', 'N/A')
            change = info.get('usd_24h_change', 0)
            return f"🪙 **{coin.capitalize()}**:\n💰 USD: ${usd}\n🇵🇭 PHP: ₱{php}\n📈 24h Change: {change:.2f}%"
        return f"❌ Hindi nahanap ang coin na '{coin}'. Subukan ang 'bitcoin', 'ethereum', 'solana', etc."
    except Exception as e:
        return f"Crypto Error: {e}"

# --- WEBSITE READER ---
def read_website(url: str):
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        response = requests.get(url, headers=headers, timeout=15)
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Remove scripts and styles
        for script in soup(["script", "style"]):
            script.decompose()
        
        text = soup.get_text(separator=' ', strip=True)
        return text[:3000]  # Limit context
    except Exception as e:
        return f"Read Error: {e}"

# --- THE AGENT LOOP (TAGLISH + TOOLS) ---
async def run_grok_agent(agent_id: str, task: str):
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
    mem = dict(c.fetchall())
    conn.close()
    
    memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
    today = datetime.now().strftime("%B %d, %Y")
    
    # Determine tool to use
    task_lower = task.lower()
    tool_result = ""
    tool_used = ""
    
    if task_lower.startswith("/price "):
        coin = task[7:].strip()
        tool_result = get_crypto_price(coin)
        tool_used = "CRYPTO PRICE"
    elif task_lower.startswith("/read "):
        url = task[6:].strip()
        tool_result = read_website(url)
        tool_used = "WEBSITE READER"
    else:
        tool_result = real_web_search(task)
        tool_used = "GOOGLE SEARCH"
    
    system_prompt = f"""
    You are ZELANA AI, a chill and smart AI assistant. 
    Today is {today}.
    
    IMPORTANT: You must speak in casual Taglish (Tagalog-English mix), like a cool Filipino friend. Be witty, natural, and use words like "pre", "bes", "syempre", "gets", etc.
    
    Agent Memory:
    {memory_str}
    
    Task: {task}
    Tool Used: {tool_used}
    Tool Result: {tool_result}
    
    Answer the user's task based on this tool result in Taglish. Be fun and helpful.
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
    return {"message": "ZELANA AI v5.0 is running with Crypto & Web Reader"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10000)

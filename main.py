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
import requests # Para sa DuckDuckGo

load_dotenv()
app = FastAPI(title="TSUNADE BOT: Beast Mode", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- CONFIG ---
GEMINI_KEY = os.getenv("GEMINI_API_KEY")
if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)
model = genai.GenerativeModel('gemini-1.5-flash')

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

# --- TOOLS ---
async def browser_action(url: str, action: str = "extract"):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=['--no-sandbox'])
        page = await browser.new_page()
        try:
            await page.goto(url, timeout=20000)
            if action == "screenshot":
                path = f"/tmp/shot_{uuid.uuid4()}.png"
                await page.screenshot(path=path, full_page=True)
                await browser.close()
                return f"Screenshot saved at {path}. (Note: Render free tier deletes files on restart)."
            else:
                text = await page.evaluate("document.body.innerText")
                await browser.close()
                return text[:2500] 
        except Exception as e:
            await browser.close()
            return f"Browser Error: {str(e)}"

def system_execute(command: str):
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=10)
        return result.stdout if result.stdout else result.stderr
    except Exception as e:
        return str(e)

def fast_web_search(query: str):
    try:
        # Libreng DuckDuckGo API
        res = requests.get(f"https://api.duckduckgo.com/?q={query}&format=json")
        data = res.json()
        abstract = data.get("AbstractText", "")
        if abstract: return abstract
        return "No direct answer found. Try using the BROWSE tool."
    except Exception as e:
        return f"Search Error: {e}"

# --- THE AGENT LOOP ---
async def run_grok_agent(agent_id: str, task: str):
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
    mem = dict(c.fetchall())
    conn.close()
    
    memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
    
    # System Prompt with Multi-Tools
    system_prompt = f"""
    You are Grok Bot v3.0, an autonomous AI with Cloud Tools.
    Memory: {memory_str}
    Task: {task}
    
    You have 3 tools:
    1. [BROWSE(url)] - Opens a website and extracts text.
    2. [SCREENSHOT(url)] - Takes a picture of a website.
    3. [EXECUTE(command)] - Runs a Linux command (e.g., "ls -la", "cat /etc/os-release").
    4. [SEARCH(query)] - Fast web search (use this first if you just need info).

    If you need a tool, reply EXACTLY with:
    THOUGHT: [Your reasoning]
    TOOL: [Tool Name]
    ARGUMENT: [URL, command, or query]

    If you have the final answer, reply EXACTLY with:
    THOUGHT: I have the answer.
    FINAL_ANSWER: [Your answer]
    """

    try:
        response = model.generate_content(system_prompt)
        text = response.text
        
        if "TOOL:" in text and "ARGUMENT:" in text:
            tool_name = text.split("TOOL:")[1].split("ARGUMENT:")[0].strip()
            argument = text.split("ARGUMENT:")[1].strip()
            
            tool_result = ""
            if tool_name == "[BROWSE]" or tool_name == "BROWSE":
                tool_result = await browser_action(argument, "extract")
            elif tool_name == "[SCREENSHOT]" or tool_name == "SCREENSHOT":
                tool_result = await browser_action(argument, "screenshot")
            elif tool_name == "[EXECUTE]" or tool_name == "EXECUTE":
                tool_result = system_execute(argument)
            elif tool_name == "[SEARCH]" or tool_name == "SEARCH":
                tool_result = fast_web_search(argument)
            else:
                return "Error: Tool not recognized."
            
            # Feed result back
            final_prompt = f"Task: {task}\nTool Used: {tool_name}\nResult:\n{tool_result}\n\nNow provide the FINAL_ANSWER based on this."
            final_response = model.generate_content(final_prompt)
            return final_response.text.split("FINAL_ANSWER:")[-1].strip() if "FINAL_ANSWER:" in final_response.text else final_response.text

        elif "FINAL_ANSWER:" in text:
            return text.split("FINAL_ANSWER:")[-1].strip()
        
        return text
    except Exception as e:
        return f"Agent Core Error: {str(e)}"

# --- ENDPOINTS ---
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

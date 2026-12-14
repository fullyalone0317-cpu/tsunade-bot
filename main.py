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

load_dotenv()
app = FastAPI(title="TSUNADE BOT: The Real Grok Clone", version="2.0.0")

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

# --- DATABASE (SQLite for Persistent Memory) ---
def init_db():
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS memory (agent_id TEXT, key TEXT, value TEXT)''')
    conn.commit()
    conn.close()

init_db()

# --- MODELS ---
class TaskCreate(BaseModel):
    agent_id: str
    task: str

# --- TOOLS ---
async def browse_and_extract(url: str, action: str = "extract"):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=['--no-sandbox'])
        page = await browser.new_page()
        try:
            await page.goto(url, timeout=20000)
            if action == "search":
                await page.fill('textarea[name="q"], input[name="q"]', "search term here")
                # ... (logic for specific sites)
            
            # Extract text
            text = await page.evaluate("document.body.innerText")
            await browser.close()
            return text[:3000] # Limit context size
        except Exception as e:
            await browser.close()
            return f"Error browsing: {str(e)}"

# --- THE AGENT LOOP (ReAct) ---
async def run_grok_agent(agent_id: str, task: str):
    # 1. Get Memory
    conn = sqlite3.connect('grok_bot.db')
    c = conn.cursor()
    c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
    mem = dict(c.fetchall())
    conn.close()
    
    memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
    
    # 2. System Prompt (The Brain)
    system_prompt = f"""
    You are Grok Bot, an autonomous AI agent with access to the internet.
    Your memory: {memory_str}
    
    You need to complete this task: {task}
    
    You have one tool: [BROWSE(url)]
    If you need to browse a website, reply EXACTLY with:
    THOUGHT: I need to browse.
    ACTION: BROWSE("https://www.google.com/search?q=your_query_here")
    
    If you have the final answer, reply EXACTLY with:
    THOUGHT: I have the answer.
    FINAL_ANSWER: [Your answer here]
    """

    # 3. First Pass
    response = model.generate_content(system_prompt)
    text = response.text

    # 4. Execute Tool if needed
    if 'ACTION: BROWSE("' in text:
        try:
            url = text.split('ACTION: BROWSE("')[1].split('")')[0]
            print(f"Agent is browsing: {url}")
            
            page_content = await browse_and_extract(url)
            
            # 5. Second Pass (Feed result back to AI)
            final_prompt = f"""
            Task: {task}
            You browsed {url} and found this content:
            ---
            {page_content}
            ---
            Now, provide the FINAL_ANSWER based on this content.
            """
            final_response = model.generate_content(final_prompt)
            return final_response.text
        except Exception as e:
            return f"Agent failed to browse: {e}"
    
    elif 'FINAL_ANSWER:' in text:
        return text.split('FINAL_ANSWER:')[1].strip()
    
    return text

# --- ENDPOINTS ---
@app.post("/api/tasks")
async def create_task(task: TaskCreate):
    task_id = str(uuid.uuid4())
    # Run in background
    asyncio.create_task(run_grok_agent(task.agent_id, task.task))
    return {"task_id": task_id, "status": "running"}

# (You will need a database to store task results. For now, let's just wait for the response)
@app.post("/api/chat")
async def chat_with_grok(task: TaskCreate):
    # This endpoint waits for the agent to finish before replying
    result = await run_grok_agent(task.agent_id, task.task)
    return {"result": result}

@app.get("/")
async def root():
    return {"message": "Grok Bot v2.0 is running"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10000)

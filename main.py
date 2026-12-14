from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import uuid
import asyncio
import os
from playwright.async_api import async_playwright
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()
app = FastAPI(title="TSUNADE BOT Backend", version="1.0.0")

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

# --- IN-MEMORY DB ---
agents_db = {}
tasks_db = {}
memory_db = {}

# --- MODELS ---
class AgentCreate(BaseModel):
    name: str
    role: str
    prompt: str

class TaskCreate(BaseModel):
    agent_id: str
    task: str

class MemorySave(BaseModel):
    agent_id: str
    key: str
    value: str

# --- BROWSER AUTOMATION ---
async def run_browser_task(url: str, action: str, selector: str = None):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(url, timeout=15000)
            if action == "search":
                await page.fill('textarea[name="q"], input[name="q"]', selector or "")
                await page.press('textarea[name="q"], input[name="q"]', 'Enter')
                await page.wait_for_timeout(3000)
                content = await page.content()
                return {"status": "success", "content": content[:2000]}
            else:
                content = await page.content()
                return {"status": "success", "content": content[:2000]}
        except Exception as e:
            return {"status": "error", "message": str(e)}
        finally:
            await browser.close()

# --- AGENT LOOP ---
async def execute_agent_task(agent_id: str, task: str):
    agent = agents_db.get(agent_id)
    if not agent:
        return {"error": "Agent not found"}

    mem = memory_db.get(agent_id, {})
    mem_context = "\n".join([f"- {k}: {v}" for k, v in mem.items()])

    prompt = f"""
    System: {agent['prompt']}
    Memory: {mem_context}
    
    Task: {task}
    
    Plan your steps. If you need to browse a website, reply EXACTLY with:
    BROWSER: <url> | search | <search_term>
    
    If you can answer directly, just give the answer.
    """
    
    try:
        response = model.generate_content(prompt)
        text = response.text
    except Exception as e:
        return {"status": "error", "result": str(e)}

    if "BROWSER:" in text:
        parts = text.split("BROWSER:")[1].strip().split("|")
        url = parts[0].strip()
        action = parts[1].strip() if len(parts) > 1 else "browse"
        search_term = parts[2].strip() if len(parts) > 2 else ""
        
        browser_result = await run_browser_task(url, action, search_term)
        
        final_prompt = f"Task: {task}\nBrowser Result: {browser_result.get('content', 'Error')}\n\nNow summarize and answer the task."
        try:
            final_response = model.generate_content(final_prompt)
            return {"status": "success", "result": final_response.text, "browser_used": True}
        except Exception as e:
            return {"status": "error", "result": str(e)}
    
    return {"status": "success", "result": text, "browser_used": False}

# --- ENDPOINTS ---
@app.post("/api/agents")
async def create_agent(agent: AgentCreate):
    agent_id = str(uuid.uuid4())
    agents_db[agent_id] = {"id": agent_id, **agent.dict()}
    return {"id": agent_id, "message": "Agent created"}

@app.get("/api/agents")
async def list_agents():
    return list(agents_db.values())

@app.post("/api/tasks")
async def create_task(task: TaskCreate):
    task_id = str(uuid.uuid4())
    tasks_db[task_id] = {"id": task_id, **task.dict(), "status": "pending"}
    asyncio.create_task(run_task_bg(task_id, task.agent_id, task.task))
    return {"task_id": task_id, "status": "pending"}

async def run_task_bg(task_id, agent_id, task):
    result = await execute_agent_task(agent_id, task)
    tasks_db[task_id]["status"] = "completed"
    tasks_db[task_id]["result"] = result

@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str):
    if task_id not in tasks_db:
        raise HTTPException(status_code=404, detail="Task not found")
    return tasks_db[task_id]

@app.post("/api/memory")
async def save_memory(mem: MemorySave):
    if mem.agent_id not in memory_db:
        memory_db[mem.agent_id] = {}
    memory_db[mem.agent_id][mem.key] = mem.value
    return {"status": "saved"}

@app.get("/api/memory/{agent_id}")
async def get_memory(agent_id: str):
    return memory_db.get(agent_id, {})

@app.get("/")
async def root():
    return {"message": "Grok Bot Backend is running", "docs": "/docs"}

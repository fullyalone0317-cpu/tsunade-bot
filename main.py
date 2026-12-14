# --- IMAGE RECOGNITION (Vision) - FIXED ---
async def analyze_image(image_url: str, agent_id: str):
    try:
        # 1. Download image with proper headers
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(image_url, headers=headers, timeout=15)
        response.raise_for_status()
        
        image_bytes = response.content
        if not image_bytes:
            return "Vision Error: Empty image data."
        
        # 2. Determine correct MIME type
        content_type = response.headers.get('Content-Type', '')
        if 'png' in content_type.lower() or image_url.lower().endswith('.png'):
            mime_type = 'image/png'
        elif 'webp' in content_type.lower() or image_url.lower().endswith('.webp'):
            mime_type = 'image/webp'
        else:
            mime_type = 'image/jpeg'
        
        # 3. Encode to base64
        image_data = base64.b64encode(image_bytes).decode('utf-8')
        
        # 4. Verify base64 is not empty
        if not image_data:
            return "Vision Error: Failed to encode image."
        
        print(f"Vision Debug: {len(image_data)} chars, mime={mime_type}")
        
        # 5. Get agent memory
        conn = sqlite3.connect('grok_bot.db')
        c = conn.cursor()
        c.execute("SELECT key, value FROM memory WHERE agent_id=?", (agent_id,))
        mem = dict(c.fetchall())
        conn.close()
        memory_str = "\n".join([f"- {k}: {v}" for k, v in mem.items()])
        
        # 6. Send to Gemini with correct format
        prompt = f"""
        You are ZELANA AI, a chill Filipino AI assistant. Speak in casual Taglish.
        Analyze this image and explain what you see in Taglish like a friend.
        Memory: {memory_str}
        """
        
        result = model.generate_content([
            prompt,
            {"mime_type": mime_type, "data": image_data}
        ])
        return result.text.strip()
    except Exception as e:
        return f"Vision Error: {e}"

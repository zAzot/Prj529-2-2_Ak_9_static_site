from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
import os
import mimetypes
import io
import time
from collections import defaultdict
from PIL import Image
import uvicorn

app = FastAPI()

RESOURCES_DIR = os.path.join(os.path.dirname(__file__), "resources")
os.makedirs(RESOURCES_DIR, exist_ok=True)

RATE_LIMIT_REQUESTS = 100
RATE_LIMIT_PERIOD = 60
rate_limit_storage = defaultdict(list)

@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    client_ip = request.client.host
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()
    now = time.time()
    timestamps = rate_limit_storage[client_ip]
    timestamps = [t for t in timestamps if now - t < RATE_LIMIT_PERIOD]
    if len(timestamps) >= RATE_LIMIT_REQUESTS:
        print(f"[WARN] Rate limit exceeded for IP: {client_ip}")
        return JSONResponse(status_code=429, content={"detail": "Too many requests"})
    timestamps.append(now)
    rate_limit_storage[client_ip] = timestamps
    response = await call_next(request)
    return response

@app.get("/")
async def root():
    info_path = os.path.join(os.path.dirname(__file__), "info.html")
    if not os.path.exists(info_path):
        print("[ERROR] info.html not found")
        raise HTTPException(status_code=404, detail="info.html not found")
    print("[INFO] Serving info.html")
    return FileResponse(info_path, media_type="text/html")

@app.get("/resources/{filename}")
async def get_resource(filename: str):
    safe_filename = os.path.basename(filename)
    if not safe_filename:
        print("[ERROR] Invalid filename in request")
        raise HTTPException(status_code=400, detail="Invalid filename")
    file_path = os.path.join(RESOURCES_DIR, safe_filename)
    real_resources_dir = os.path.realpath(RESOURCES_DIR)
    real_file_path = os.path.realpath(file_path)
    if not real_file_path.startswith(real_resources_dir):
        print(f"[ERROR] Path traversal attempt: {filename}")
        raise HTTPException(status_code=403, detail="Access denied")
    if not os.path.exists(real_file_path):
        print(f"[ERROR] File not found: {filename}")
        raise HTTPException(status_code=404, detail="File not found")
    try:
        with Image.open(real_file_path) as img:
            target_size = (480, 480)
            img.thumbnail(target_size, Image.Resampling.LANCZOS)
            if img.mode in ('RGBA', 'LA', 'P'):
                rgb_img = Image.new('RGB', img.size, (255, 255, 255))
                if img.mode == 'P':
                    img = img.convert('RGBA')
                rgb_img.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
                img = rgb_img
            elif img.mode != 'RGB':
                img = img.convert('RGB')
            output = io.BytesIO()
            img_format = 'JPEG'
            if real_file_path.lower().endswith('.png'):
                img_format = 'PNG'
            elif real_file_path.lower().endswith('.gif'):
                img_format = 'GIF'
            img.save(output, format=img_format, quality=85)
            output.seek(0)
            mime_type, _ = mimetypes.guess_type(real_file_path)
            if not mime_type or not mime_type.startswith('image/'):
                mime_type = "image/jpeg"
            print(f"[INFO] Serving resource: {filename}")
            return Response(content=output.getvalue(), media_type=mime_type)
    except Exception as e:
        print(f"[ERROR] Error processing resource {filename}: {str(e)}")
        raise HTTPException(status_code=500, detail="Error processing resource")

if __name__ == "__main__":
    print("[INFO] Starting server on http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)
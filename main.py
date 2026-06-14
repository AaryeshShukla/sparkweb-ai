# main.py
import os
import json
import base64
import uuid
import logging
import tempfile
from pathlib import Path
from dotenv import load_dotenv

from fastapi import FastAPI, Request, BackgroundTasks, HTTPException, status
from fastapi.responses import JSONResponse, HTMLResponse

from app.models import (
    UserGenerationRequest, 
    UserGenerationResponse, 
    EvaluationRequest, 
    GenerationStatusResponse
)
from app.db import (
    init_db, 
    create_generation, 
    update_generation, 
    get_generation, 
    get_all_generations
)
from app.llm_generator import generate_app_code, decode_attachments
from app.github_utils import (
    create_repo,
    create_or_update_file,
    enable_pages,
    generate_mit_license,
    create_or_update_binary_file,
    USERNAME
)
from app.notify import notify_evaluation_server

load_dotenv()

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("app.main")

USER_SECRET = os.getenv("USER_SECRET")

# Cross-platform temp path for processed request validation
PROCESSED_PATH = os.path.join(tempfile.gettempdir(), "processed_requests.json")

app = FastAPI(
    title="AI-Powered Website Generator API",
    description="FastAPI service that generates and deploys stunning web apps from prompts.",
    version="1.0.0"
)

@app.on_event("startup")
def startup_event():
    """Run database initialization on application startup."""
    init_db()
    logger.info("Application startup complete.")

# === Persistence for processed evaluation requests ===
def load_processed():
    if os.path.exists(PROCESSED_PATH):
        try:
            with open(PROCESSED_PATH, "r") as f:
                return json.load(f)
        except json.JSONDecodeError:
            logger.warning("Failed to decode processed requests file, starting fresh.")
            return {}
    return {}

def save_processed(data):
    try:
        with open(PROCESSED_PATH, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to save processed requests: {e}")

# === Core Logic Executed for both Flows ===
def execute_generation_and_deploy(
    generation_id: str,
    prompt: str,
    template: str,
    attachments: list = None,
    checks: list = None,
    round_num: int = 1,
    prev_readme: str = None,
    github_username: str = None,
    github_token: str = None,
    openai_api_key: str = None,
    openai_base_url: str = None,
    openai_model: str = None,
    gemini_api_key: str = None
) -> dict:
    """
    Central helper function containing LLM generation, repository creation,
    committing files, and configuring GitHub Pages.
    """
    try:
        # Step 1: LLM Code Generation
        logger.info(f"[{generation_id}] Starting LLM Code Generation for template: {template}")
        update_generation(generation_id, status="generating")
        
        gen_result = generate_app_code(
            brief=prompt,
            attachments=attachments,
            checks=checks,
            round_num=round_num,
            prev_readme=prev_readme,
            template=template,
            openai_api_key=openai_api_key,
            openai_base_url=openai_base_url,
            openai_model=openai_model,
            github_token=github_token,
            gemini_api_key=gemini_api_key
        )
        
        files = gen_result.get("files", {})
        saved_attachments = gen_result.get("attachments", [])
        detected_template = gen_result.get("detected_template", template)
        
        # Step 2: Create or retrieve GitHub repository
        logger.info(f"[{generation_id}] Creating repository '{generation_id}'...")
        update_generation(generation_id, status="committing")
        
        repo = create_repo(generation_id, description=f"AI-generated website for: {prompt}", github_token=github_token)
        
        # Commit attachments (only for round 1)
        if round_num == 1:
            logger.info(f"[{generation_id}] Committing attachments...")
            for att in saved_attachments:
                path = att["name"]
                try:
                    with open(att["path"], "rb") as f:
                        content_bytes = f.read()
                    if att["mime"].startswith("text") or att["name"].endswith((".md", ".csv", ".json", ".txt")):
                        text = content_bytes.decode("utf-8", errors="ignore")
                        create_or_update_file(repo, path, text, f"Add attachment {path}")
                    else:
                        create_or_update_binary_file(repo, path, content_bytes, f"Add binary {path}")
                        b64 = base64.b64encode(content_bytes).decode("utf-8")
                        create_or_update_file(repo, f"attachments/{att['name']}.b64", b64, f"Backup {att['name']}.b64")
                except Exception as e:
                    logger.error(f"[{generation_id}] Attachment {path} commit failed: {e}")
        
        # Commit generated application files
        logger.info(f"[{generation_id}] Committing generated web files...")
        for fname, content in files.items():
            create_or_update_file(repo, fname, content, f"Add/Update {fname}")
            
        # Add License
        mit_text = generate_mit_license()
        create_or_update_file(repo, "LICENSE", mit_text, "Add MIT license")
        
        # Step 3: Enable GitHub Pages
        logger.info(f"[{generation_id}] Enabling GitHub Pages...")
        update_generation(generation_id, status="deploying")
        
        pages_ok = enable_pages(generation_id, github_token=github_token, github_username=github_username)
        username = github_username or USERNAME
        pages_url = f"https://{username}.github.io/{generation_id}/" if pages_ok else None
        
        repo_url = repo.html_url
        
        # Retrieve final commit SHA
        try:
            commit_sha = repo.get_commits()[0].sha
        except Exception:
            commit_sha = None
            
        update_generation(
            generation_id,
            status="success",
            repository_url=repo_url,
            github_pages_url=pages_url,
            template_type=detected_template
        )
        
        logger.info(f"[{generation_id}] Success! Repostory: {repo_url}, Pages: {pages_url}")
        
        return {
            "status": "success",
            "repository_url": repo_url,
            "github_pages_url": pages_url,
            "commit_sha": commit_sha
        }
        
    except Exception as e:
        logger.error(f"[{generation_id}] Process failed: {e}")
        update_generation(generation_id, status="failed", error_message=str(e))
        raise

# === Background Process for Evaluation Flow ===
def process_evaluation_request(data: dict):
    round_num = data.get("round", 1)
    task_id = data["task"]
    brief = data["brief"]
    
    logger.info(f"⚙️ Starting background evaluation process for task {task_id} (round {round_num})")
    
    # Track task in SQLite
    create_generation(task_id, brief, "general")
    
    # Attachments extraction
    attachments = data.get("attachments", [])
    
    # Get previous readme context if round 2
    prev_readme = None
    if round_num >= 2:
        try:
            repo = create_repo(task_id)
            readme = repo.get_contents("README.md")
            prev_readme = readme.decoded_content.decode("utf-8", errors="ignore")
            logger.info("Loaded previous README context for revision round.")
        except Exception as e:
            logger.warning(f"Could not retrieve previous README: {e}")
            
    try:
        result = execute_generation_and_deploy(
            generation_id=task_id,
            prompt=brief,
            template="portfolio", # evaluation default
            attachments=attachments,
            checks=data.get("checks", []),
            round_num=round_num,
            prev_readme=prev_readme
        )
        
        payload = {
            "email": data["email"],
            "task": task_id,
            "round": round_num,
            "nonce": data["nonce"],
            "repo_url": result["repository_url"],
            "commit_sha": result["commit_sha"],
            "pages_url": result["github_pages_url"],
        }
        
    except Exception as e:
        logger.error(f"Evaluation request process failed for task {task_id}: {e}")
        payload = {
            "email": data["email"],
            "task": task_id,
            "round": round_num,
            "nonce": data["nonce"],
            "repo_url": None,
            "commit_sha": None,
            "pages_url": None,
            "error": str(e)
        }
        
    # Notify evaluation server with final payload
    notify_evaluation_server(data["evaluation_url"], payload)
    
    # Persistence key for duplicate detection
    processed = load_processed()
    key = f"{data['email']}::{task_id}::round{round_num}::nonce{data['nonce']}"
    processed[key] = payload
    save_processed(processed)
    
    logger.info(f"✅ Finished background process for task {task_id}")


@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve the builder dark-theme UI frontend."""
    html_path = Path(__file__).resolve().parent / "static" / "index.html"
    if html_path.exists():
        try:
            with open(html_path, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
        except Exception as e:
            logger.error(f"Failed to read index.html: {e}")
    
    # Simple dynamic fallback if static/index.html is missing
    return HTMLResponse(content="""
        <html>
            <head><title>SparkWeb AI Server</title></head>
            <body style="background:#0a0e17; color:#fff; font-family:sans-serif; text-align:center; padding:5rem;">
                <h1>SparkWeb AI Server is Online</h1>
                <p style="color:#6b7280;">Front-end index.html not found.</p>
            </body>
        </html>
    """)

@app.get("/health")
async def health_check():
    """Verify service availability and database access."""
    try:
        # Validate DB connectivity by listing generations (limit 1)
        get_all_generations()
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {e}"
        
    return {
        "status": "healthy",
        "timestamp": uuid.uuid4().hex, # quick request tracking
        "database": db_status
    }

@app.post("/api-endpoint")
async def receive_request(request: Request, background_tasks: BackgroundTasks):
    """
    Consolidated endpoint accepting both evaluation requests (async background task)
    and user-friendly code generation requests (sync workflow returning deployment details).
    """
    body = await request.json()
    
    # 1. Detect if this is a User-Friendly Generation Request
    if "prompt" in body and "template" in body:
        try:
            req_data = UserGenerationRequest(**body)
        except Exception as ve:
            logger.warning(f"Failed to parse User request payload: {ve}")
            raise HTTPException(status_code=400, detail=f"Invalid payload schema: {ve}")
            
        gen_id = str(uuid.uuid4())
        repo_name = req_data.repo_name or f"ai-gen-{req_data.template}-{gen_id[:8]}"
        
        # Standardize repo name (alphanumeric and dashes only)
        repo_name = "".join(c if c.isalnum() or c == "-" else "-" for c in repo_name).lower()
        
        # Save placeholder record to database
        create_generation(repo_name, req_data.prompt, req_data.template)
        
        try:
            result = execute_generation_and_deploy(
                generation_id=repo_name,
                prompt=req_data.prompt,
                template=req_data.template,
                github_username=req_data.github_username,
                github_token=req_data.github_token,
                openai_api_key=req_data.openai_api_key,
                openai_base_url=req_data.openai_base_url,
                openai_model=req_data.openai_model,
                gemini_api_key=req_data.gemini_api_key
            )
            
            return UserGenerationResponse(
                status="success",
                repository_url=result["repository_url"],
                github_pages_url=result["github_pages_url"],
                generation_id=repo_name,
                message="Website deployed successfully"
            )
        except Exception as e:
            return UserGenerationResponse(
                status="failed",
                repository_url=None,
                github_pages_url=None,
                generation_id=repo_name,
                message=f"Deployment failed: {e}"
            )

    # 2. Otherwise, treat as the original Evaluation Webhook request
    else:
        # Step 0: Verify secret
        if body.get("secret") != USER_SECRET:
            logger.warning("Unauthorized request: secret mismatch.")
            raise HTTPException(status_code=401, detail="Invalid secret")
            
        email = body.get("email")
        task = body.get("task")
        round_val = body.get("round", 1)
        nonce = body.get("nonce")
        
        if not (email and task and nonce):
            raise HTTPException(status_code=400, detail="Missing critical evaluation parameters (email, task, nonce)")
            
        processed = load_processed()
        key = f"{email}::{task}::round{round_val}::nonce{nonce}"
        
        # Duplicate detection
        if key in processed:
            logger.info(f"Duplicate request detected for {key}. Re-notifying evaluation server.")
            prev = processed[key]
            notify_evaluation_server(body.get("evaluation_url"), prev)
            return {"status": "ok", "note": "duplicate handled & re-notified"}
            
        # Schedule task asynchronously in the background
        background_tasks.add_task(process_evaluation_request, body)
        return {"status": "accepted", "note": f"processing round {round_val} started"}


@app.get("/generations")
async def list_generations():
    """Retrieve the list of all generations."""
    try:
        gens = get_all_generations()
        return gens
    except Exception as e:
        logger.error(f"Error fetching generations list: {e}")
        raise HTTPException(status_code=500, detail="Could not retrieve generations list.")

@app.get("/generations/{generation_id}")
async def get_generation_by_id(generation_id: str):
    """Retrieve detailed progress or results of a specific generation task."""
    gen = get_generation(generation_id)
    if not gen:
        raise HTTPException(status_code=404, detail=f"Generation request with ID '{generation_id}' not found.")
    return gen

@app.get("/status/{generation_id}")
async def get_generation_status(generation_id: str):
    """Retrieve status only of a specific generation task for status checking."""
    gen = get_generation(generation_id)
    if not gen:
        raise HTTPException(status_code=404, detail=f"Generation ID '{generation_id}' not found.")
    return {
        "generation_id": gen["generation_id"],
        "status": gen["status"],
        "repository_url": gen["repository_url"],
        "github_pages_url": gen["github_pages_url"],
        "error_message": gen["error_message"]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=5000, reload=True)

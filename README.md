# SparkWeb AI — Web Application Builder & Deployer

A premium, professional, webhook-compatible FastAPI server that takes natural language prompts and templates, dynamically generates web application code using advanced LLMs, automatically creates GitHub repositories, pushes the code, deploys the site to GitHub Pages, and returns the public URLs.

Designed with robust persistence tracking via SQLite and built to be deployed on Vercel or locally.

---

## Key Features

1. **Deterministic & Structured LLM Generation**
   - Directs the LLM to output structured JSON mapping directly to files.
   - Built-in validation checks to ensure critical files like `index.html` and `README.md` are present.
   - Self-healing retry loops: if JSON formatting or file validation fails, the generator retries up to 3 times, appending validation errors for automated LLM correction.
   - Offline fallback: generates beautifully styled static placeholders for local testing or when keys are missing.

2. **Dual-Mode API Endpoint**
   - **User-Friendly Flow**: Accepts a simple `prompt` and `template` request, running synchronously to return the live repository and GitHub Pages URLs.
   - **Evaluation/Webhook Flow**: Accept asynchronous webhook prompts with `secret`, `email`, `task`, and `nonce`, running in the background and notifying an evaluation server upon completion.

3. **Multiple Website Types (Templates)**
   - Specialized prompts to generate optimized pages for:
     - **Portfolio**: Creative grid layouts, glassmorphic dark mode styling, work showcases, and bio blocks.
     - **Startup landing page**: Hero sections with CTAs, pricing tables, feature cards, and testimonials.
     - **Resume website**: Elegant typography, interactive timelines, skill tag grids, and download links.
     - **Product showcase page**: Reviews, specifications matrices, quantity widgets, and purchase call-to-actions.
     - **Blog homepage**: Carousel banner, card lists for recent posts, category filters, and search widgets.

4. **Robust GitHub Integration**
   - Automatically handles existing repository checks and conflict mitigation.
   - Optimizes API request usage by matching content and skipping redundant commits for identical files.
   - Enables GitHub Pages automatically, handling 409 API conflicts (Pages already enabled) gracefully.

5. **Generation Tracking & Persistence**
   - Tracks all creation tasks in a local SQLite database (`generations.db`).
   - Tracks task IDs, prompt, template, status (`generating`, `committing`, `deploying`, `success`, `failed`), live deployment links, timestamps, and log errors.
   - Exposes status-monitoring endpoints for polling progress.

---

## Directory Structure

```text
├── app/
│   ├── db.py               # SQLite initialization, creation, and read utilities
│   ├── github_utils.py     # GitHub repo creation, committing, Pages enabling
│   ├── llm_generator.py    # Multi-provider LLM calling, JSON validation & retries
│   ├── models.py           # Pydantic schemas for payload validation and responses
│   ├── notify.py           # Evaluation webhook notification utility with exponential backoff
│   └── signature.py        # Signature validation utility (if needed)
├── main.py                 # Core FastAPI application entry point
├── requirements.txt        # PIP dependency listings
└── vercel.json             # Vercel deployment configuration
```

---

## Environment Variables Configuration

Create a `.env` file in the root directory and configure the following variables:

```ini
# GitHub API Credentials
GIT_TOKEN=your_github_personal_access_token_here
GIT_USERNAME=your_github_username_here

# LLM Providers (Configure at least one)
OPENAI_API_KEY=your_openai_api_key_here
# Optional model choice (defaults to gpt-4o-mini if not specified)
OPENAI_MODEL=gpt-4o-mini

# Legacy AI Pipe provider (optional fallback)
PIPE_TOKEN=your_ai_pipe_bearer_token_here

# Evaluation Webhook Credentials (Required for evaluation server calls)
USER_SECRET=your_configured_auth_secret_here
```

---

## Local Setup & Installation

1. **Clone the repository and navigate inside:**
   ```bash
   git clone https://github.com/<your-username>/<repo-name>.git
   cd <repo-name>
   ```

2. **Create and activate a Python virtual environment:**
   ```bash
   python -m venv venv
   # On Windows:
   .\venv\Scripts\activate
   # On MacOS/Linux:
   source venv/bin/activate
   ```

3. **Install the required packages:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Create a `.env` file** in the root directory following the [Environment Variables](#environment-variables-configuration) layout.

5. **Start the local development server:**
   ```bash
   python main.py
   ```
   Or run it using Uvicorn directly:
   ```bash
   uvicorn main:app --reload --port 5000
   ```
   The server will start at `http://localhost:5000`.

---

## API Endpoints Reference

### 1. Generate Website (User-Friendly Mode)
- **Endpoint**: `POST /api-endpoint`
- **Headers**: `Content-Type: application/json`
- **Request Body**:
  ```json
  {
    "prompt": "Create a modern dark-themed photography portfolio with a smooth image slider.",
    "template": "portfolio",
    "repo_name": "my-photo-portfolio" 
  }
  ```
  *(Note: `repo_name` is optional; if omitted, a randomized repo name will be generated).*
- **Success Response (200 OK)**:
  ```json
  {
    "status": "success",
    "repository_url": "https://github.com/GIT_USERNAME/my-photo-portfolio",
    "github_pages_url": "https://GIT_USERNAME.github.io/my-photo-portfolio/",
    "generation_id": "my-photo-portfolio",
    "message": "Website deployed successfully"
  }
  ```

### 2. Generate Website (Evaluation Webhook Mode)
- **Endpoint**: `POST /api-endpoint`
- **Headers**: `Content-Type: application/json`
- **Request Body**:
  ```json
  {
    "secret": "your_user_secret",
    "email": "developer@example.com",
    "task": "eval-task-102",
    "round": 1,
    "nonce": "secure_nonce_12345",
    "brief": "SaaS Startup landing page for an AI productivity app.",
    "evaluation_url": "https://eval-server.com/api/results",
    "attachments": [],
    "checks": ["Must include features grid", "Must have responsive CTA"]
  }
  ```
- **Success Response (200 OK)**:
  ```json
  {
    "status": "accepted",
    "note": "processing round 1 started"
  }
  ```
  *(Note: This executes asynchronously in the background and sends a POST request with the final success details to the `evaluation_url` when finished).*

### 3. List All Generations
- **Endpoint**: `GET /generations`
- **Success Response (200 OK)**:
  ```json
  [
    {
      "generation_id": "my-photo-portfolio",
      "prompt": "Create a modern dark-themed photography portfolio with a smooth image slider.",
      "template_type": "portfolio",
      "status": "success",
      "repository_url": "https://github.com/GIT_USERNAME/my-photo-portfolio",
      "github_pages_url": "https://GIT_USERNAME.github.io/my-photo-portfolio/",
      "created_at": "2026-06-14T15:20:00.123456",
      "updated_at": "2026-06-14T15:20:25.654321",
      "error_message": null
    }
  ]
  ```

### 4. Fetch Specific Generation Details
- **Endpoint**: `GET /generations/{generation_id}`
- **Success Response (200 OK)**: Returns the full generation record matching the structure above.

### 5. Check Generation Status (Polling Endpoint)
- **Endpoint**: `GET /status/{generation_id}`
- **Success Response (200 OK)**:
  ```json
  {
    "generation_id": "my-photo-portfolio",
    "status": "success",
    "repository_url": "https://github.com/GIT_USERNAME/my-photo-portfolio",
    "github_pages_url": "https://GIT_USERNAME.github.io/my-photo-portfolio/",
    "error_message": null
  }
  ```

### 6. Health Check
- **Endpoint**: `GET /health`
- **Success Response (200 OK)**:
  ```json
  {
    "status": "healthy",
    "timestamp": "3b2e5a7b9cde1f0a...",
    "database": "connected"
  }
  ```

---

## Deployment to Vercel

This repository is pre-configured to build and run seamlessly as a Vercel Serverless Function.

### SQLite Considerations on Vercel
Vercel serverless containers are ephemeral and have a read-only filesystem. The application automatically detects Vercel environments using the `VERCEL` environment variable and writes the SQLite database to the `/tmp` folder (`/tmp/generations.db`). This ensures that database writes complete successfully without causing permission errors, making it perfect for demo or showcase purposes.

### Steps to Deploy

1. **Install Vercel CLI:**
   ```bash
   npm install -g vercel
   ```

2. **Login and deploy the project:**
   ```bash
   vercel
   ```
   Follow the CLI prompts to configure a new project.

3. **Configure Environment Variables on Vercel Dashboard:**
   In your project settings, add the required environment variables:
   - `GIT_TOKEN`
   - `GIT_USERNAME`
   - `OPENAI_API_KEY` (or `PIPE_TOKEN`)
   - `USER_SECRET`

4. **Promote to Production:**
   ```bash
   vercel --prod
   ```
   Your webhook API server will now be live on Vercel!
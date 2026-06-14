# app/llm_generator.py
import os
import json
import base64
import logging
import requests
import tempfile
from pathlib import Path
from openai import OpenAI

logger = logging.getLogger("app.llm_generator")

# Configure cross-platform temporary directories
TMP_DIR = Path(tempfile.gettempdir()) / "llm_attachments"
TMP_DIR.mkdir(parents=True, exist_ok=True)

def decode_attachments(attachments):
    """
    Decode attachments from base64 data URIs and write to temporary files.
    """
    saved = []
    for att in attachments or []:
        name = att.get("name") or "attachment"
        url = att.get("url", "")
        if not url.startswith("data:"):
            continue
        try:
            header, b64data = url.split(",", 1)
            mime = header.split(";")[0].replace("data:", "")
            data = base64.b64decode(b64data)
            path = TMP_DIR / name
            with open(path, "wb") as f:
                f.write(data)
            saved.append({
                "name": name,
                "path": str(path),
                "mime": mime,
                "size": len(data)
            })
            logger.info(f"Decoded and saved attachment: {name} ({len(data)} bytes)")
        except Exception as e:
            logger.error(f"Failed to decode attachment {name}: {e}")
    return saved

def summarize_attachment_meta(saved):
    """
    Generate a text summary preview of saved attachments for prompt context.
    """
    summaries = []
    for s in saved:
        nm = s["name"]
        p = s["path"]
        mime = s.get("mime", "")
        try:
            if mime.startswith("text") or nm.endswith((".md", ".txt", ".json", ".csv")):
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    if nm.endswith(".csv"):
                        lines = [next(f).strip() for _ in range(3)]
                        preview = "\n".join(lines)
                    else:
                        data = f.read(1000)
                        preview = data.replace("\n", "\\n")[:1000]
                summaries.append(f"- {nm} ({mime}): preview: {preview}")
            else:
                summaries.append(f"- {nm} ({mime}): {s['size']} bytes")
        except Exception as e:
            summaries.append(f"- {nm} ({mime}): (could not read preview: {e})")
    return "\n".join(summaries)

def _clean_and_parse_json(text: str) -> dict:
    """
    Clean LLM response text by stripping potential markdown code blocks,
    then parse it as JSON.
    """
    text = text.strip()
    # Strip ```json ... ``` blocks if present
    if text.startswith("```"):
        lines = text.split("\n")
        if lines[0].startswith("```json") or lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)

def _validate_files_structure(data: dict) -> list:
    """
    Validate that the structured output is a dictionary containing the necessary keys.
    Returns list of error messages (empty list if valid).
    """
    errors = []
    if not isinstance(data, dict):
        return ["Response is not a JSON object"]
    
    if "files" not in data:
        return ["Response does not contain a 'files' key"]
        
    files = data["files"]
    if not isinstance(files, dict):
        return ["'files' key is not a dictionary mapping filenames to content"]
        
    if "index.html" not in files:
        errors.append("Missing required file: index.html")
    if "README.md" not in files:
        errors.append("Missing required file: README.md")
        
    return errors

def detect_template(brief: str, current_template: str = None) -> str:
    """
    Detect the most appropriate template based on the brief content,
    especially if the current template is a generic default ('portfolio' or 'general').
    """
    if current_template not in (None, "portfolio", "general", "custom"):
        # If the user explicitly chose a specific template (like 'blog' or 'resume'), keep it.
        return current_template

    brief_lower = brief.lower()
    
    # Check for resume / CV first
    resume_keywords = ["resume", "cv", "curriculum vitae", "work experience", "professional history", "my experience"]
    if any(kw in brief_lower for kw in resume_keywords):
        return "resume"
        
    # Check for blog
    blog_keywords = ["blog", "article", "post", "news", "journal", "read-time"]
    if any(kw in brief_lower for kw in blog_keywords):
        return "blog"
        
    # Check for product showcase
    showcase_keywords = ["showcase", "catalog", "store", "product details", "buying", "e-commerce", "shop", "checkout", "cart"]
    if any(kw in brief_lower for kw in showcase_keywords):
        return "showcase"
        
    # Check for startup / landing page
    startup_keywords = ["startup", "landing page", "saas", "pricing", "pricing plans", "subscription", "business landing"]
    if any(kw in brief_lower for kw in startup_keywords):
        return "startup"
        
    # Check for specific interactive apps / tools / games
    interactive_keywords = [
        "quiz", "game", "play", "calculator", "weather", "todo", "to-do", 
        "task manager", "clock", "timer", "stopwatch", "converter", "tracker", 
        "dashboard", "generator", "utility", "tool", "editor", "paint", 
        "drawing", "keyboard", "drum", "soundboard", "tictactoe", "tic-tac-toe", 
        "minesweeper", "sudoku", "chess", "puzzle", "wordle", "hangman",
        "flashcard", "notes", "calendar", "converter", "recipe finder", "sound synthesis",
        "interactive app", "web app", "application", "dynamic list", "search filter"
    ]
    if any(kw in brief_lower for kw in interactive_keywords) or current_template == "custom":
        return "custom"
        
    # If it contains portfolio keywords, keep it portfolio
    portfolio_keywords = ["portfolio", "photographer", "designer", "developer portfolio", "gallery", "photography"]
    if any(kw in brief_lower for kw in portfolio_keywords):
        return "portfolio"
        
    # Default to custom for general requirements that don't fit standard static landing pages/portfolios,
    # as custom focuses on clean interactive logic.
    return "custom"

def get_template_instructions(template_type: str) -> str:
    """
    Return specialized UI and features guidelines based on the template type.
    """
    templates = {
        "portfolio": (
            "Create a premium personal portfolio. Design: Sleek glassmorphic dark mode, elegant sans-serif/serif "
            "typography mix (e.g. Syne/Outfit + Inter), smooth fade-in reveal animations, interactive grid for projects "
            "with animated hover cards, filtering buttons, custom testimonials carousel, details modal for projects, "
            "a stunning timeline for career history, and a fully styled contact form with floating input labels, "
            "validation, and a custom success dialog."
        ),
        "startup": (
            "Create a gorgeous SaaS landing page. Design: Modern dark theme with neon gradients (purple/cyan/indigo), "
            "bold branding typography, sticky responsive navigation bar with clean CTA button, animated hero section "
            "with an email capture form, features section with interactive cards that scale and glow on hover, "
            "a live pricing comparison table with monthly/annual toggle animation, customer success reviews slider, "
            "interactive FAQ accordion, and an elegant footer."
        ),
        "resume": (
            "Create a premium interactive CV/resume. Design: Ultra-clean grid layout, high-contrast typography, "
            "subtle progress bars or radial skill meters, animated experience timeline, clickable projects list, "
            "search/filter for skills, and a styled contact widget."
        ),
        "showcase": (
            "Create a stunning product showcase page. Design: Bold visual hierarchy, large crisp typography, custom "
            "product image slider, interactive color & specs picker with animated preview, detailed technical "
            "specifications grid, interactive customer reviews section with star ratings, and a complete checkout "
            "widget with dynamic cart count and checkout modal."
        ),
        "blog": (
            "Create a beautiful modern blog platform homepage. Design: Creative grid layout, sophisticated serif "
            "typography (e.g. Lora or Playfair Display), featured article cover with read-time and author badge, "
            "post search bar with instant mock search filtering, categories tab menu, responsive posts grid, "
            "newsletter subscription widget, and a reading-time estimator."
        ),
        "custom": (
            "Create a state-of-the-art interactive web application. Design: Highly interactive interface with gorgeous "
            "styling matching the prompt topic. Features: Write extensive, production-grade, bug-free JavaScript logic. "
            "Implement all interactive features completely (e.g., if it's a quiz, include multiple categories, "
            "animated timer, score count, visual progress bar, sound feedback via Web Audio API [synthesize distinct "
            "pleasant tones for correct/incorrect answers], custom modals, local-storage based high score board, "
            "and a restart button). Keep it modern, responsive, and visually outstanding."
        )
    }
    return templates.get(template_type.lower(), (
        "Create a stunning, responsive, and modern web application. "
        "Use a premium color scheme, clear layout hierarchy, modern fonts, and subtle animations."
    ))

def generate_fallback_templates(template_type: str, brief: str) -> dict:
    """
    Generate high-quality fallback templates when both OpenAI and AI Pipe fail.
    This guarantees that the app operates end-to-end even in offline/demo environments.
    """
    logger.warning(f"Generating high-quality fallback files for template: {template_type}")
    
    title = f"AI Generated {template_type.capitalize()}"
    desc = get_template_instructions(template_type)
    
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600&display=swap" rel="stylesheet">
    <style>
        :root {{
            --bg-color: #0b0f19;
            --card-bg: rgba(255, 255, 255, 0.05);
            --border-color: rgba(255, 255, 255, 0.1);
            --text-primary: #ffffff;
            --text-secondary: #94a3b8;
            --primary-accent: #3b82f6;
            --primary-gradient: linear-gradient(135deg, #3b82f6, #8b5cf6);
        }}
        * {{
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }}
        body {{
            font-family: 'Outfit', sans-serif;
            background-color: var(--bg-color);
            color: var(--text-primary);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 2rem;
            overflow-x: hidden;
        }}
        .container {{
            max-width: 800px;
            width: 100%;
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            backdrop-filter: blur(12px);
            border-radius: 24px;
            padding: 3rem;
            text-align: center;
            box-shadow: 0 20px 40px rgba(0, 0, 0, 0.3);
        }}
        .badge {{
            display: inline-block;
            padding: 0.5rem 1.5rem;
            background: var(--primary-gradient);
            border-radius: 50px;
            font-size: 0.85rem;
            font-weight: 600;
            margin-bottom: 1.5rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }}
        h1 {{
            font-size: 2.5rem;
            font-weight: 600;
            margin-bottom: 1rem;
            background: var(--primary-gradient);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        p {{
            color: var(--text-secondary);
            font-size: 1.1rem;
            line-height: 1.6;
            margin-bottom: 2rem;
        }}
        .demo-features {{
            text-align: left;
            margin-top: 2rem;
            background: rgba(255, 255, 255, 0.02);
            padding: 1.5rem;
            border-radius: 16px;
            border: 1px dashed var(--border-color);
        }}
        .demo-features h3 {{
            margin-bottom: 0.75rem;
            color: var(--primary-accent);
        }}
        .demo-features ul {{
            list-style-type: none;
        }}
        .demo-features li {{
            margin-bottom: 0.5rem;
            padding-left: 1.5rem;
            position: relative;
            color: var(--text-secondary);
        }}
        .demo-features li::before {{
            content: "✓";
            position: absolute;
            left: 0;
            color: #10b981;
            font-weight: bold;
        }}
        footer {{
            margin-top: 2rem;
            font-size: 0.85rem;
            color: var(--text-secondary);
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="badge">Demo Mode</div>
        <h1>{title}</h1>
        <p>This is a high-quality mockup website generated in response to your brief: <strong>"{brief}"</strong></p>
        <p><em>Template rules applied: {desc}</em></p>
        
        <div class="demo-features">
            <h3>Features Included</h3>
            <ul>
                <li>Responsive layout structured for {template_type.capitalize()} templates.</li>
                <li>Modern design system utilizing CSS Custom Properties.</li>
                <li>Imported typography via Google Fonts.</li>
                <li>Interactivity enabled via modern Javascript placeholders.</li>
            </ul>
        </div>
        
        <footer>Generated by AI Website Builder</footer>
    </div>
</body>
</html>
"""

    readme = f"""# {title}

This project was automatically generated by the AI Website Generator.

## Brief
{brief}

## Template Type
`{template_type}`

## Design Guidelines Used
{desc}

## Setup & Running Instructions
1. Clone this repository locally.
2. Double-click or open `index.html` in any web browser to view the application.
3. No build steps, servers, or compilers required.
"""
    return {
        "files": {
            "index.html": html,
            "README.md": readme
        }
    }

def generate_app_code(brief: str, attachments=None, checks=None, round_num=1, prev_readme=None, template="portfolio", openai_api_key: str = None, openai_base_url: str = None, openai_model: str = None, github_token: str = None, gemini_api_key: str = None):
    """
    Generate web application files using OpenAI, Gemini, GitHub Models, or AI Pipe with validation and retry healing.
    """
    saved = decode_attachments(attachments or [])
    attachments_meta = summarize_attachment_meta(saved)

    # Automatically detect the template type based on prompt brief
    detected_template = detect_template(brief, template)
    logger.info(f"Original template: {template}, Detected template: {detected_template}")
    template = detected_template

    template_inst = get_template_instructions(template)
    
    context_note = ""
    if round_num >= 2 and prev_readme:
        context_note = f"\n### Previous README.md Context:\n{prev_readme}\n\nRevise and enhance this project starting from the state documented above. Retain previous features while resolving any gaps.\n"

    # Core prompt explaining task, requirements, and strict output schema
    base_prompt = f"""
### Current Phase
Round: {round_num}

### Project Template Type
{template.upper()}
Guidelines: {template_inst}

### Main Project Brief
{brief}

{context_note}

### Provided Attachments Context
{attachments_meta if attachments_meta else "No attachments provided."}

### Evaluation Criteria
{checks if checks else "None specified."}
"""

    openai_key = openai_api_key or os.getenv("OPENAI_API_KEY")
    pipe_token = os.getenv("PIPE_TOKEN")
    gemini_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
    gh_token = github_token or os.getenv("GIT_TOKEN")
    
    max_attempts = 3
    current_attempt = 1
    validation_error_feedback = ""
    
    while current_attempt <= max_attempts:
        logger.info(f"LLM Generation attempt {current_attempt}/{max_attempts}")
        
        system_prompt = make_system_prompt(template)
        user_prompt = base_prompt
        
        if validation_error_feedback:
            user_prompt += f"\n\n⚠️ CRITICAL CORRECTION REQUIRED:\n{validation_error_feedback}\nYour previous JSON output was invalid. Please resolve the issues described above and output the ENTIRE corrected JSON structure."
            
        try:
            text = None
            errors_list = []

            # --- Try OpenAI / OpenRouter ---
            if openai_key and not text:
                try:
                    logger.info(f"Calling OpenAI API Chat Completion (Model: {openai_model or os.getenv('OPENAI_MODEL', 'gpt-4o-mini')}, Base URL: {openai_base_url or 'default'})...")
                    client_kwargs = {"api_key": openai_key}
                    if openai_base_url:
                        client_kwargs["base_url"] = openai_base_url
                    client = OpenAI(**client_kwargs)
                    model_name = openai_model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
                    
                    response = client.chat.completions.create(
                        model=model_name,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        response_format={"type": "json_object"},
                        temperature=0.2
                    )
                    text = response.choices[0].message.content
                    logger.info("Successfully received response from OpenAI.")
                except Exception as e:
                    logger.warning(f"OpenAI/OpenRouter call failed: {e}")
                    errors_list.append(f"OpenAI/OpenRouter error: {e}")

            # --- Try Gemini API ---
            if gemini_key and not text:
                try:
                    logger.info("Calling Gemini API Chat Completion (via OpenAI-compatible endpoint)...")
                    client = OpenAI(
                        api_key=gemini_key,
                        base_url="https://generativelanguage.googleapis.com/v1beta/"
                    )
                    response = client.chat.completions.create(
                        model="gemini-1.5-flash",
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        response_format={"type": "json_object"},
                        temperature=0.2
                    )
                    text = response.choices[0].message.content
                    logger.info("Successfully received response from Gemini API.")
                except Exception as e:
                    logger.warning(f"Gemini API call failed: {e}")
                    errors_list.append(f"Gemini error: {e}")

            # --- Try GitHub Models ---
            if gh_token and not text:
                try:
                    logger.info("Calling GitHub Models API Chat Completion...")
                    client = OpenAI(
                        api_key=gh_token,
                        base_url="https://models.inference.ai.azure.com"
                    )
                    response = client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        response_format={"type": "json_object"},
                        temperature=0.2
                    )
                    text = response.choices[0].message.content
                    logger.info("Successfully received response from GitHub Models.")
                except Exception as e:
                    logger.warning(f"GitHub Models call failed: {e}")
                    errors_list.append(f"GitHub Models error: {e}")

            # --- Try AI Pipe ---
            if pipe_token and not text:
                try:
                    logger.info("Calling AI Pipe completions endpoint...")
                    response = requests.post(
                        "https://api.pipe.ai/v1/responses",
                        headers={
                            "Authorization": f"Bearer {pipe_token}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": "gpt-4",
                            "input": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt}
                            ]
                        },
                        timeout=120
                    )
                    response.raise_for_status()
                    data = response.json()
                    text = data.get("output_text") or ""
                    logger.info("Successfully received response from AI Pipe.")
                except Exception as e:
                    logger.warning(f"AI Pipe call failed: {e}")
                    errors_list.append(f"AI Pipe error: {e}")

            # --- If no key was configured at all ---
            if not openai_key and not gemini_key and not gh_token and not pipe_token:
                logger.warning("No API credentials provided. Generating high-quality templates offline.")
                fallback_data = generate_fallback_templates(template, brief)
                return {"files": fallback_data["files"], "attachments": saved, "detected_template": template}

            # --- If we tried keys but all failed ---
            if not text:
                raise RuntimeError("All configured LLM providers failed: " + "; ".join(errors_list))

            # Parse and Validate output
            try:
                parsed_json = _clean_and_parse_json(text)
                errors = _validate_files_structure(parsed_json)
                if not errors:
                    logger.info("Output parsed and validated successfully.")
                    return {"files": parsed_json["files"], "attachments": saved, "detected_template": template}
                else:
                    validation_error_feedback = "The following file structure errors were found:\n" + "\n".join(f"- {e}" for e in errors)
                    logger.warning(f"Validation failed on attempt {current_attempt}: {validation_error_feedback}")
            except json.JSONDecodeError as je:
                validation_error_feedback = f"Failed to parse output as valid JSON. Error: {je}"
                logger.warning(f"JSON parsing failed on attempt {current_attempt}: {validation_error_feedback}")
                
        except Exception as ex:
            validation_error_feedback = f"An API exception occurred: {ex}"
            logger.error(f"API Error on attempt {current_attempt}: {validation_error_feedback}")
            
        current_attempt += 1
        
    # If we fall through the retry loop, generate the fallback templates
    logger.error("LLM Generation failed all retry attempts. Using high-quality local fallback templates.")
    fallback_data = generate_fallback_templates(template, brief)
    return {"files": fallback_data["files"], "attachments": saved, "detected_template": template}

def make_system_prompt(template_type: str) -> str:
    """Helper to return the structured system instructions."""
    template_inst = get_template_instructions(template_type)
    return f"""You are a world-class principal frontend software engineer and web designer.
Your task is to generate the code files for a fully working, visually stunning single-page web application.

Template Type: {template_type}
Template Guidelines: {template_inst}

You MUST respond ONLY with a valid JSON object matching this schema:
{{
  "files": {{
    "index.html": "Complete HTML code including all CSS styling inside <style> tags and all interactive JavaScript logic inside <script> tags.",
    "README.md": "Documentation about the project, features, and setup instructions."
  }}
}}

CRITICAL INSTRUCTIONS FOR QUALITY:
1. Do NOT wrap your JSON in conversational remarks or markdown code blocks (outside the JSON structure). Only output valid, parseable JSON.
2. Within the 'files' dict, you MUST supply 'index.html' and 'README.md'.
3. NO PLACEHOLDERS OR TODO COMMENTS: Write complete, functional JavaScript code inside <script> tags to make the entire web application work end-to-end. For interactive components, implement robust state tracking, animations, input validation, and user feedback.
4. PREMIUM VISUAL DESIGN & AESTHETICS:
   - Use Google Fonts (e.g., Outfit, Inter, Cabinet Grotesk, Syne, Lora, Playfair Display) to style the typography beautifully.
   - Use a premium, harmonious color scheme (HSL or CSS variables). Avoid default pure primary colors (e.g. #ff0000, #0000ff). Use beautiful dark mode themes, gradient backgrounds, custom glow/box-shadow effects, and glassmorphism (backdrop-filter).
   - Layout: Use CSS Flexbox and CSS Grid. Elements must be fully responsive, with consistent padding/margins, rounded corners (e.g., border-radius: 12px to 24px), and modern card structures.
5. MICRO-ANIMATIONS & INTERACTIVITY:
   - Make the UI feel alive! Add subtle hover scaling (e.g., scale(1.02)), smooth transitions (transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1)), pulse/glow effects on active items, and slide-in animations.
   - Implement satisfying feedback (e.g., custom toast notifications, animated progress bars, toggle switches, checkout confirmation overlays).
   - If appropriate (e.g. for games, quizzes, notifications), use the Web Audio API to synthesize brief, clean client-side sound effects (like a sweet chime for success/correct, a soft buzz for failure) for next-level visual/auditory polish.
6. NO BROKEN ASSETS:
   - Never use local image paths (like 'images/pic.png'). Use beautiful inline SVG icons or premium Unsplash URLs (e.g., 'https://images.unsplash.com/photo-...') matching the context of the website.
7. SINGLE FILE DEPLOYMENT:
   - Package all HTML, CSS, and JS directly inside index.html to guarantee 100% reliability and zero broken references when deployed on GitHub Pages.
"""

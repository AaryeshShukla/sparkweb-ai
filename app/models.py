# app/models.py
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class UserGenerationRequest(BaseModel):
    prompt: str = Field(..., description="Prompt describing the website content and design")
    template: str = Field(..., description="Website type template, e.g. portfolio, startup, resume, showcase, blog")
    repo_name: Optional[str] = Field(None, description="Optional custom name for the GitHub repository")
    github_username: Optional[str] = Field(None, description="Optional custom GitHub username override")
    github_token: Optional[str] = Field(None, description="Optional custom GitHub Personal Access Token override")
    openai_api_key: Optional[str] = Field(None, description="Optional custom OpenAI API Key override")
    openai_base_url: Optional[str] = Field(None, description="Optional custom base URL for OpenAI-compatible client")
    openai_model: Optional[str] = Field(None, description="Optional custom model name override")
    gemini_api_key: Optional[str] = Field(None, description="Optional custom Gemini API Key override")

class UserGenerationResponse(BaseModel):
    status: str = Field(..., description="Success or failure status")
    repository_url: Optional[str] = Field(None, description="URL of the created GitHub repository")
    github_pages_url: Optional[str] = Field(None, description="URL of the deployed GitHub Pages website")
    generation_id: str = Field(..., description="Unique ID for this generation task")
    message: str = Field(..., description="Human-readable execution message")

class EvaluationRequest(BaseModel):
    secret: str
    email: str
    task: str
    round: int = 1
    nonce: str
    brief: str
    evaluation_url: str
    attachments: Optional[List[Dict[str, Any]]] = Field(default_factory=list)
    checks: Optional[List[str]] = Field(default_factory=list)

class GenerationStatusResponse(BaseModel):
    generation_id: str
    prompt: str
    template_type: str
    status: str
    repository_url: Optional[str] = None
    github_pages_url: Optional[str] = None
    created_at: str
    updated_at: str
    error_message: Optional[str] = None

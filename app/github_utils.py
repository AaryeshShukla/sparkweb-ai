# app/github_utils.py
import os
import logging
from github import Github
from github import GithubException
import httpx
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()

logger = logging.getLogger("app.github_utils")

GITHUB_TOKEN = os.getenv("GIT_TOKEN")
USERNAME = os.getenv("GIT_USERNAME")

# Fallback / initialization validation
if not GITHUB_TOKEN:
    logger.warning("GIT_TOKEN is not defined in environment variables.")
if not USERNAME:
    logger.warning("GIT_USERNAME is not defined in environment variables.")

# Initialize Github client
try:
    g = Github(GITHUB_TOKEN)
except Exception as ex:
    logger.error(f"Failed to initialize GitHub client: {ex}")
    g = None

def create_repo(repo_name: str, description: str = "", github_token: str = None):
    """
    Create a public repository with the given name, or return the repository if it already exists.
    """
    # Clean description: remove control characters, replace newlines/tabs with spaces, truncate to 350 chars
    if description:
        import unicodedata
        cleaned_desc = description.replace("\r", " ").replace("\n", " ").replace("\t", " ")
        cleaned_desc = "".join(ch for ch in cleaned_desc if not unicodedata.category(ch).startswith("C"))
        cleaned_desc = " ".join(cleaned_desc.split())
        description = cleaned_desc[:350]
    else:
        description = ""

    token = github_token or GITHUB_TOKEN
    if not token:
        raise ValueError("GitHub client token is not defined. Set GIT_TOKEN in your environment or enter it in the settings.")
        
    try:
        g_client = Github(token)
        user = g_client.get_user()
    except Exception as ex:
        logger.error(f"Failed to initialize GitHub client with token: {ex}")
        raise

    try:
        repo = user.get_repo(repo_name)
        logger.info(f"Repository already exists: {repo.full_name}")
        return repo
    except GithubException as e:
        if e.status != 404:
            logger.error(f"GitHub API error checking for repository: {e}")
            raise
        logger.info(f"Repository {repo_name} does not exist. Creating new public repo...")
        
    try:
        repo = user.create_repo(
            name=repo_name,
            description=description,
            private=False,
            auto_init=False
        )
        logger.info(f"Successfully created repository: {repo.full_name}")
        return repo
    except GithubException as e:
        logger.error(f"Failed to create repository {repo_name}: {e}")
        raise

def create_or_update_file(repo, path: str, content: str, message: str):
    """
    Create a file or update it if the content has changed.
    """
    try:
        # Check if file already exists
        current = repo.get_contents(path)
        sha = current.sha
        decoded = current.decoded_content.decode("utf-8", errors="ignore")
        
        # Avoid creating duplicate commits if content is identical
        if decoded == content:
            logger.info(f"File {path} is identical in {repo.full_name}. Skipping commit.")
            return
            
        repo.update_file(path, message, content, sha)
        logger.info(f"Updated {path} in {repo.full_name}")
    except GithubException as e:
        if e.status == 404:
            repo.create_file(path, message, content)
            logger.info(f"Created {path} in {repo.full_name}")
        else:
            logger.error(f"Failed to create/update file {path}: {e}")
            raise

def create_or_update_binary_file(repo, path: str, binary_content, commit_message: str):
    """
    Create or update a binary file in the repository.
    """
    try:
        try:
            current = repo.get_contents(path)
            
            # Avoid duplicate commits for binary files if they are identical
            if current.decoded_content == binary_content:
                logger.info(f"Binary file {path} is identical in {repo.full_name}. Skipping commit.")
                return True
                
            repo.update_file(
                path=path,
                message=commit_message,
                content=binary_content,
                sha=current.sha
            )
            logger.info(f"Updated binary file {path} in {repo.full_name}")
        except GithubException as e:
            if e.status == 404:
                repo.create_file(
                    path=path,
                    message=commit_message,
                    content=binary_content
                )
                logger.info(f"Created binary file {path} in {repo.full_name}")
            else:
                raise
        return True
    except Exception as e:
        logger.error(f"Error creating/updating binary file {path} in {repo.full_name}: {e}")
        return False

def enable_pages(repo_name: str, branch: str = "main", github_token: str = None, github_username: str = None):
    """
    Enable GitHub Pages via REST API for the given repository.
    Gracefully handles status 409 (Pages already enabled).
    """
    token = github_token or GITHUB_TOKEN
    username = github_username or USERNAME
    
    if not username or not token:
        logger.error("GIT_USERNAME or GIT_TOKEN environment variables missing. Cannot enable Pages.")
        return False
        
    url = f"https://api.github.com/repos/{username}/{repo_name}/pages"
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    data = {"source": {"branch": branch, "path": "/"}}
    
    try:
        r = httpx.post(url, headers=headers, json=data, timeout=30.0)
        if r.status_code in (201, 204):
            logger.info(f"✅ GitHub Pages enabled for {repo_name}")
            return True
        elif r.status_code == 409:
            # 409 Conflict indicates pages configuration already exists
            logger.info(f"✅ GitHub Pages is already enabled/configured for {repo_name}")
            return True
        else:
            logger.warning(f"GitHub Pages API returned unexpected status {r.status_code}: {r.text}")
            # If it's 202 (Accepted) we can treat as success/polling-ready
            if r.status_code == 202:
                logger.info(f"GitHub Pages creation accepted (status 202) for {repo_name}")
                return True
            return False
    except Exception as e:
        logger.error(f"Failed to enable GitHub Pages via REST API: {e}")
        return False

def generate_mit_license(owner_name=None):
    """
    Generate MIT License text for the repository.
    """
    year = datetime.utcnow().year
    owner = owner_name or USERNAME or "Owner"
    return f"""MIT License

Copyright (c) {year} {owner}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

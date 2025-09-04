#!/usr/bin/env python3
"""
Security check script for Image AI project

This script checks for common security issues:
1. Hardcoded secrets (API keys, passwords)
2. Missing .gitignore rules
3. Sensitive files not in .gitignore
4. Insecure settings
"""

import os
import re
import sys
from pathlib import Path
from typing import List, Dict, Tuple

# Pattern for potential secrets
SECRET_PATTERNS = [
    r'(api[_-]?key|apikey|secret|password|passwd|pwd|token)["\']?\s*(?::|=|:=|\s+)\s*["\']([^\s"\']+)["\']',
    r'bearer\s+[a-zA-Z0-9\-_]+\.[a-zA-Z0-9\-_]+\.[a-zA-Z0-9\-_]+',  # JWT pattern
    r'-----BEGIN\s+(?:RSA\s+)?PRIVATE\s+KEY-----',  # Private key
]

# Files/dirs that should be in .gitignore
SENSITIVE_FILES = [
    ".env",
    ".env.*",
    "secrets.json",
    "credentials.json",
    "key.json",
    "private*.pem",
    "*.key",
    "__pycache__",
    "*.pyc",
    "venv",
    "node_modules",
    ".vscode",
    ".idea",
    "*.log",
]

IGNORED_PATHS = [
    "venv/",
    ".git/",
    ".cache/",
    "__pycache__/",
    "node_modules/",
]

def is_ignored(path: str) -> bool:
    """Check if a path should be ignored"""
    for ignored in IGNORED_PATHS:
        if ignored in path:
            return True
    return False

def check_for_secrets(root_dir: str) -> List[Tuple[str, str, str]]:
    """Check for hardcoded secrets in files"""
    potential_secrets = []
    
    for pattern in SECRET_PATTERNS:
        regex = re.compile(pattern, re.IGNORECASE)
        
        for path in Path(root_dir).rglob("*"):
            if path.is_file() and not is_ignored(str(path)):
                try:
                    if path.suffix in ['.py', '.js', '.json', '.yaml', '.yml', '.md', '.txt']:
                        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                            content = f.read()
                            
                        for match in regex.finditer(content):
                            if not (match.group(0).startswith('# ') or 'example' in match.group(0).lower()):
                                potential_secrets.append((
                                    str(path), 
                                    match.group(0),
                                    f"Line containing potential secret"
                                ))
                except Exception as e:
                    print(f"Error scanning {path}: {e}")
                    
    return potential_secrets

def check_gitignore(root_dir: str) -> Dict[str, List[str]]:
    """Check .gitignore for sensitive files"""
    gitignore_path = os.path.join(root_dir, ".gitignore")
    missing_entries = []
    
    if not os.path.exists(gitignore_path):
        return {"missing_file": [".gitignore file doesn't exist!"]}
    
    with open(gitignore_path, 'r') as f:
        gitignore_content = f.read()
    
    for sensitive_file in SENSITIVE_FILES:
        # Check if pattern or similar is in gitignore
        if sensitive_file not in gitignore_content and f"*{sensitive_file}" not in gitignore_content:
            missing_entries.append(sensitive_file)
            
    return {"missing_entries": missing_entries}

def check_env_example(root_dir: str) -> List[str]:
    """Check for .env.example file"""
    issues = []
    env_example_path = os.path.join(root_dir, ".env.example")
    
    if not os.path.exists(env_example_path):
        issues.append(".env.example file missing - users won't know what environment variables to set")
    
    env_path = os.path.join(root_dir, ".env")
    if os.path.exists(env_path):
        issues.append("Warning: .env file exists in the repo - make sure it's in .gitignore")
        
    return issues

def check_security_headers(root_dir: str) -> List[str]:
    """Check for security headers in FastAPI app"""
    issues = []
    
    # Look for main FastAPI app file
    api_files = list(Path(root_dir).rglob("*/main.py")) + list(Path(root_dir).rglob("*/api.py"))
    
    cors_found = False
    security_headers_found = False
    
    for api_file in api_files:
        with open(api_file, 'r') as f:
            content = f.read()
            
        if "CORSMiddleware" in content:
            cors_found = True
        
        # Look for security headers
        if "middleware" in content and "headers" in content and "X-Content-Type-Options" in content:
            security_headers_found = True
            
    if not cors_found:
        issues.append("CORS middleware not found - consider adding CORSMiddleware with appropriate settings")
    
    if not security_headers_found:
        issues.append("Security headers not found - consider adding security headers middleware")
        
    return issues

def main():
    """Main function to run security checks"""
    root_dir = os.path.dirname(os.path.abspath(__file__))
    
    print("\n🔒 Running security checks...\n")
    
    # Check for secrets
    print("Checking for hardcoded secrets...")
    secrets = check_for_secrets(root_dir)
    if secrets:
        print("⚠️ Potential secrets found:")
        for file_path, match, desc in secrets:
            print(f"  - {file_path}: {desc}")
            print(f"    {match}")
    else:
        print("✅ No hardcoded secrets found")
    
    # Check gitignore
    print("\nChecking .gitignore...")
    gitignore_issues = check_gitignore(root_dir)
    if gitignore_issues.get("missing_file"):
        print(f"❌ {gitignore_issues['missing_file'][0]}")
    elif gitignore_issues.get("missing_entries") and len(gitignore_issues["missing_entries"]) > 0:
        print("⚠️ Missing entries in .gitignore:")
        for entry in gitignore_issues["missing_entries"]:
            print(f"  - {entry}")
    else:
        print("✅ .gitignore looks good")
    
    # Check for .env.example
    print("\nChecking environment configuration...")
    env_issues = check_env_example(root_dir)
    if env_issues:
        for issue in env_issues:
            print(f"⚠️ {issue}")
    else:
        print("✅ Environment configuration looks good")
    
    # Check for security headers
    print("\nChecking API security best practices...")
    security_issues = check_security_headers(root_dir)
    if security_issues:
        for issue in security_issues:
            print(f"⚠️ {issue}")
    else:
        print("✅ API security practices look good")
    
    print("\n🔒 Security check complete!")

if __name__ == "__main__":
    main()

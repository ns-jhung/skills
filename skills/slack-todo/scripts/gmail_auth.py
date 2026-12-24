#!/usr/bin/env python3
"""Complete Gmail OAuth on a free local port when the MCP auth command cannot bind port 3000."""
import http.server
import json
import os
import secrets
import sys
import time
import urllib.parse
import urllib.request

KEYS = os.path.expanduser("~/.gmail-mcp/gcp-oauth.keys.json")
CREDS = os.path.expanduser("~/.gmail-mcp/credentials.json")
SCOPES = "https://www.googleapis.com/auth/gmail.readonly"

keys = json.load(open(KEYS))["installed"]
state = secrets.token_urlsafe(16)
result = {"code": None, "error": None}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/oauth2callback":
            self.send_response(404)
            self.end_headers()
            return
        q = urllib.parse.parse_qs(url.query)
        if q.get("state", [""])[0] != state:
            result["error"] = "state mismatch"
            body = b"state mismatch"
        elif "error" in q:
            result["error"] = q["error"][0]
            body = f"error: {q['error'][0]}".encode()
        else:
            result["code"] = q.get("code", [""])[0]
            body = b"Authentication successful! You can close this window."
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = http.server.HTTPServer(("0.0.0.0", 0), Handler)
port = server.server_port
redirect = f"http://localhost:{port}/oauth2callback"
params = urllib.parse.urlencode(
    {
        "access_type": "offline",
        "prompt": "consent",
        "scope": SCOPES,
        "response_type": "code",
        "client_id": keys["client_id"],
        "redirect_uri": redirect,
        "state": state,
    }
)
print(f"Please visit this URL to authenticate: https://accounts.google.com/o/oauth2/v2/auth?{params}", flush=True)

deadline = time.time() + 600
while result["code"] is None and result["error"] is None and time.time() < deadline:
    server.handle_request()
server.server_close()

if result["error"] or not result["code"]:
    sys.exit(f"auth failed: {result['error'] or 'timeout'}")

data = urllib.parse.urlencode(
    {
        "code": result["code"],
        "client_id": keys["client_id"],
        "client_secret": keys["client_secret"],
        "redirect_uri": redirect,
        "grant_type": "authorization_code",
    }
).encode()
req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data)
with urllib.request.urlopen(req, timeout=30) as resp:
    tokens = json.load(resp)
if "refresh_token" not in tokens:
    sys.exit("auth failed: no refresh_token returned")
tokens["expiry_date"] = int(time.time() * 1000) + int(tokens.get("expires_in", 3600)) * 1000
fd = os.open(CREDS, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    json.dump(tokens, f)
print("Authentication successful; credentials saved to ~/.gmail-mcp/credentials.json", flush=True)

# Setup for slack-todo

One-time piece: Gmail access through the local
`@gongrzhe/server-gmail-autoauth-mcp` MCP server. The skill writes to the
`Mail Action Items` Slack List through the already-connected Slack MCP server,
so no Slack app or token is needed.

## Gmail MCP server

Uses `@gongrzhe/server-gmail-autoauth-mcp`, a local stdio MCP server that
stores OAuth credentials in `~/.gmail-mcp/`.

### Create the OAuth client

1. Open https://console.cloud.google.com and create or select a project.
2. **APIs & Services → Library**, enable **Gmail API**.
3. **APIs & Services → Credentials → Create Credentials → OAuth client ID**.
   If prompted for the consent screen, choose **External**, set an app name
   and support email, and save. Add your own Google account under **Audience →
   Test users** when the app is in testing mode.
4. Application type: **Desktop app** (or Web application with redirect URI
   `http://localhost:3000/oauth2callback`). Create it and download the JSON.
5. Save the JSON as `~/.gmail-mcp/gcp-oauth.keys.json`:

   ```bash
   mkdir -p ~/.gmail-mcp
   mv ~/Downloads/client_secret_*.json ~/.gmail-mcp/gcp-oauth.keys.json
   ```

### Authorize

```bash
npx -y @gongrzhe/server-gmail-autoauth-mcp auth
```

If `npx` is unavailable, `bun x @gongrzhe/server-gmail-autoauth-mcp auth`
works too. The command binds port 3000; if that port is already in use, run
`python3 <skill-dir>/scripts/gmail_auth.py` instead, which completes the same
flow on a free local port with the read-only `gmail.readonly` scope. A browser
opens for Google sign-in; on an "app isn't verified" warning choose **Advanced
→ Go to <app name>**. Credentials are saved to `~/.gmail-mcp/credentials.json`.
Re-authorize after expiry with `rm ~/.gmail-mcp/credentials.json` and the same
command.

### Register in Claude Code

```bash
claude mcp add --scope user gmail -- npx -y @gongrzhe/server-gmail-autoauth-mcp
```

With Bun instead of Node:

```bash
claude mcp add --scope user gmail -- bun x @gongrzhe/server-gmail-autoauth-mcp
```

Confirm `claude mcp list` shows `gmail` connected. Its tools include
`search_emails` and `read_email`. The bundled `gmail_auth.py` requests the
read-only `gmail.readonly` scope, which is all this skill uses.

If the workspace blocks Gmail API access or OAuth client creation, stop and
tell the user what is blocked; do not try to work around admin controls.

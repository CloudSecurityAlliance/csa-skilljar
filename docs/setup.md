# Set up csa-skilljar in your AI app

The server runs on your own computer and uses your organization's Skilljar API credentials. There is no sign-in and no
browser step. Set it up once per AI app; the apps on one computer can share one credentials file.

| App | Works? | How far it was checked (2026-12-24, macOS) |
|---|---|---|
| Claude Code | Yes | Used throughout development, on 2.1.358 |
| Claude Desktop | Should work, as documented by Anthropic | Not tried with this server |
| Codex CLI (`codex`) | Should work | The same command form was tried with our Zendesk server on 0.179.0 |
| ChatGPT Desktop | **Not in chats** | [OpenAI says](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) ChatGPT connects to remote servers only. Use Codex |
| Antigravity CLI (`agy`) | Should work | The same command form was tried with our Zendesk server on 1.6.2 |
| Antigravity app | Should work | Uses the same file as `agy`, [according to Google](https://antigravity.google/docs/mcp/) |
| Gemini Desktop | **No** | [Google documents](https://support.google.com/gemini/answer/17209137) custom apps by server URL only. Use Antigravity |

Nothing here has been checked on Windows yet, apart from the automated tests, which run there.

## 1. Before you start

You need at least one of these two credentials. Most tools use the first.

- **A v2 API client.** A Skilljar administrator makes one in the Skilljar dashboard, under the v2 API clients, and
  gets an id and a secret. **Whoever has the secret acts as your organization**, so ask for only the permissions (scopes)
  you need. Read-only ones end in `:read`.
- **A v1 API key**, only for learner progress, commerce (offers, promo codes, purchases, training credits), webhooks,
  instructor-led training, labels and tags, files and learning paths. A v1 key can't be limited: it reaches everything in v1.
- **[uv](https://docs.astral.sh/uv/getting-started/installation/).** It also fetches Python 3.14 if you don't have it.

CSA staff: [DesktopSetup](https://github.com/CloudSecurityAlliance/DesktopSetup) does the installation for you. It doesn't
include a credential.

## 2. Install

```bash
uv tool install --python 3.14 csa-skilljar
```

The same line works in PowerShell. Then find the full path of the server, because desktop apps often can't find a bare name:

| | Command | Usual answer |
|---|---|---|
| macOS | `command -v csa-skilljar-mcp` | `/Users/<you>/.local/bin/csa-skilljar-mcp` |
| Windows PowerShell | `(Get-Command csa-skilljar-mcp).Source` | `C:\Users\<you>\.local\bin\csa-skilljar-mcp.exe` |

If nothing is found, run `uv tool update-shell` and open a new terminal.

## 3. Put the credentials in a file

A file keeps the secret out of your AI app's settings and out of your command history. Changing the secret later means
editing one file.

**macOS**

```bash
mkdir -p ~/.csa_skilljar && chmod 700 ~/.csa_skilljar
touch ~/.csa_skilljar/skilljar.env && chmod 600 ~/.csa_skilljar/skilljar.env
open -e ~/.csa_skilljar/skilljar.env
```

**Windows PowerShell**

```powershell
New-Item -ItemType Directory -Force "$HOME\.csa_skilljar" | Out-Null
notepad "$HOME\.csa_skilljar\skilljar.env"
```

Your user folder is normally private to you and the computer's administrators. To see who can read the file, run
`icacls "$HOME\.csa_skilljar\skilljar.env"` after saving it. The server can't check this on Windows.

Put this in the file, with your own values. Leave out the lines for a credential you don't have.

```
CSA_SKILLJAR_V2_CLIENT_ID=...
CSA_SKILLJAR_V2_CLIENT_SECRET=...
CSA_SKILLJAR_V1_API_KEY=...
```

## 4. Add it to your app

Replace `<path>` with the path from step 2 and `<file>` with the full path of the file from step 3. Keep the quotation
marks.

**Claude Code**

```bash
claude mcp add --scope user csa-skilljar -e 'CSA_SKILLJAR_ENV_FILE=<file>' -- '<path>'
```

**Codex CLI**

```bash
codex mcp add csa-skilljar --env 'CSA_SKILLJAR_ENV_FILE=<file>' -- '<path>'
```

**Antigravity CLI**

```bash
agy mcp add --env 'CSA_SKILLJAR_ENV_FILE=<file>' csa-skilljar '<path>'
```

**Claude Desktop and the Antigravity app** use a settings file. Add the `csa-skilljar` entry beside any servers already
there; don't replace the file.

| App | File |
|---|---|
| Claude Desktop | **Settings → Developer → Edit Config** opens `claude_desktop_config.json` |
| Antigravity app | `~/.gemini/config/mcp_config.json`, or `%USERPROFILE%\.gemini\config\mcp_config.json` on Windows |

```json
{
  "mcpServers": {
    "csa-skilljar": {
      "command": "<path>",
      "env": { "CSA_SKILLJAR_ENV_FILE": "<file>" }
    }
  }
}
```

In JSON, write each `\` in a Windows path twice. **Then quit the app completely and open it again.**

## 5. Check it

Ask your AI app, one line at a time:

1. *"Call csa-skilljar check_access."* It says whether the v2 credential works, whether a v1 key is set, and what
   each one opens. It doesn't try the v1 key: ask for one learner's progress to do that.
2. *"Call csa-skilljar describe_capabilities."* It says what this install may do, and which setting each hidden tool needs.
3. *"Use csa-skilljar to list one course."* With only a v1 key, ask for the list of tags instead.

## 6. Allow changes (optional)

A new install only reads. To allow more, add a setting beside `CSA_SKILLJAR_ENV_FILE`, or in the credentials file:

| Setting | What it does |
|---|---|
| `CSA_SKILLJAR_PROFILE=authoring` | Courses, lessons and quizzes. `describe_capabilities` lists the other profiles |
| `CSA_SKILLJAR_ALLOW_CONTACTING_PEOPLE=true` | Also allows changes that make Skilljar email people |
| `CSA_SKILLJAR_ORANGE=<tool name>` | Also needed for each high-risk tool, by name. The profile must allow it too: `send_password_reset` needs `full` and the setting above |

**None of the tools that change Skilljar has been tested against a real Skilljar site yet.** Try them on something you can
afford to lose, and check the result in Skilljar.

## 7. Update

```bash
uv tool upgrade csa-skilljar
```

Then restart the AI app. Your settings and credentials stay as they are.

## If something is wrong

| What you see | What to do |
|---|---|
| The server isn't listed | Use the full path from step 2, and restart the app completely |
| A tool reports a missing or refused credential | Ask for `check_access`. Trying the tool again won't help |
| A tool is missing, or "not permitted" | Ask for `describe_capabilities`; it names the setting to change |
| A scope is missing | An administrator adds it to the API client in Skilljar. Restart the app afterwards |
| "The change may have been made" | Look in Skilljar before trying again |
| It behaves like an old version | Run `'<path>' --version` (in PowerShell, `& '<path>' --version`). If it isn't the version you upgraded to, correct `<path>` in the app's settings |
| Anything else | Ask for `report_a_problem` |

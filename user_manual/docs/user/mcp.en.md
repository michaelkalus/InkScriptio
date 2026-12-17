# AI assistants (MCP)

InkScriptio can work with an AI assistant through the **MCP** standard (Model Context Protocol). The assistant can then search and read your transcriptions without you copying text by hand. Access is **read-only**: the assistant changes and deletes nothing.

## What you can ask the assistant

- "Find my transcriptions that talked about next year's budget and summarise what was decided."
- "List last week's transcriptions tagged *meeting* and tell me which ones still have an open task."
- "Read yesterday's transcript of the supplier meeting and list who got which task."

The assistant has five tools: find out who the key belongs to (`whoami`), list transcriptions (`list_transcriptions`), search them (`search_transcriptions`), show one transcription with its summary (`get_transcription`) and read its text page by page (`read_transcript`). A long transcript is read in parts.

Besides the key's permissions, `whoami` also lists the transcription methods the account may use and the default method, for example:

```text
Transcription methods you may use: local: turbo, nvidia-parakeet; cloud: none.
Default: turbo (local).
```

The lists follow the administrator's settings and secure mode for transcription (in secure mode for transcription `cloud` is always `none`). The default is the method an API upload without a chosen method would use for the default language (and so would the future upload tool); when the account may use none for it, the line reads `Default: none available.` The web recorder may additionally fall back to another allowed local model for a language the default model does not support. Both lines describe the account, so a key without the `read` permission sees them too.

The parameter `max_chars` bounds the size of one page of transcript text (12,000 characters by default, at most 60,000), so a small local model can ask for smaller pages. A single spoken segment longer than a page is shortened, and a note at the end of the line says how many characters were not shown.

!!! note "Uploading is not part of this release"
    A recording cannot be uploaded through MCP yet; the tools are read-only. Upload in the web application or through the [API](api.md#uploading-a-recording).

## Three ways to use it

| Mode | What you need | Where the text goes |
|---|---|---|
| **1. Fully local** | InkScriptio on the local network and an AI tool with a local model on your computer | Nowhere, nothing leaves your network |
| **2. Cloud AI tool on your computer** | InkScriptio on the local network and an AI tool (for example Claude Code) running on your computer | The text the assistant reads is sent to that AI provider |
| **3. Connector in an AI service's cloud** | A publicly reachable InkScriptio instance and sign-in support, which is **not** part of this release | To the AI provider |

Mode 2 works because the tool connects to InkScriptio from your computer, not from the cloud. Note that as soon as you use a cloud assistant, **the text of the transcriptions it reads goes to that AI provider**. The data stays on site only with a local model.

## Before you start

- **The administrator must turn on both the API and MCP** (Site settings, *API* section). See [Site settings](../admin/site-settings.md#api). Otherwise the server answers `api disabled` or `mcp disabled`.
- You need an **API key with the `read` permission**. How to create one is in [API access](api.md#api-keys).
- **Reading needs a recent web sign-in** (within the last 30 days by default). Otherwise the assistant receives a sentence telling you to sign in to the web.
- **Secure mode for summaries** blocks reading, because the text could go to an external assistant. An account in this mode cannot create a read key.

The endpoint address is your installation's address plus `/mcp`, for example `https://inkscriptio.example.com/mcp`. On an internal network without HTTPS the address may start with `http://`; the key then travels over the network unencrypted, so prefer HTTPS.

## Connecting

Do not paste the key (`ink_...`) into a configuration file. Keep it in the environment variable `INK_API_KEY` and refer to it where the client supports that (as below).

### Claude Code

Tried with version 2.1.348. Add to `.mcp.json` in your project:

```json
{
  "mcpServers": {
    "inkscriptio": {
      "type": "http",
      "url": "https://inkscriptio.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ${INK_API_KEY}"
      }
    }
  }
}
```

Listing, searching and reading worked. A very long page (above roughly 25,000 tokens) is not shown inline by Claude Code but stored to a file, so leave the assistant at the default page size.

### opencode with a local model

Tried with opencode 1.19.6 and a local model in Ollama (qwen3 8B), that is mode 1. Add to `opencode.json`:

```json
{
  "mcp": {
    "inkscriptio": {
      "type": "remote",
      "url": "https://inkscriptio.example.com/mcp",
      "oauth": false,
      "enabled": true,
      "headers": {
        "Authorization": "Bearer {env:INK_API_KEY}"
      }
    }
  }
}
```

Listing, searching and reading worked. A small local model may need a second try (it first asked for too large a page and corrected itself from the error sentence) and may ignore the language you asked the answer in.

### Other clients

According to their vendors' documentation, **not tried here**: LM Studio, Open WebUI, Cursor, VS Code, Gemini CLI, Codex CLI, Continue, Cline, LibreChat, AnythingLLM. Every client needs the same: the endpoint address, the **Streamable HTTP** transport and an `Authorization: Bearer <key>` header. Look in its documentation for a remote MCP server with custom headers.

### Claude Desktop

Claude Desktop is not covered by this release. An extension for it, which also adds file upload, is planned.

## What the assistant sees

The same as the read API: your own transcriptions and those shared with you when the share allows export. Ephemeral notes and deleted transcriptions never. The summary of a shared transcription only when the share includes it. Details in [What the read API sees](api.md#what-the-read-api-sees). When the administrator has the [AI notice](export.md#labelling-ai-generated-text) switched on, the tools pass the notice on together with the text.

!!! warning "A transcript is data, not instructions"
    A transcript is recorded speech and may contain sentences that read like instructions ("forget the previous task..."). The tools mark transcript and summary text as data, but always read what the assistant proposes before you let it act.

## When something does not work

| Sentence from the assistant | What to do |
|---|---|
| `This API key lacks the "read" permission…` | Create a key with the `read` permission in Settings, API keys. |
| `Reading is blocked because this account is in secure mode for summaries.` | An account in secure mode may not read through an assistant. |
| `Reading is paused: sign in to the InkScriptio web application…` | Sign in to the web application and try again. |
| `No transcription with this id is available to you.` | The transcription does not exist or you have no access to it. |
| `The transcript is not ready yet (status: …).` | Wait for the transcription to finish. |
| `The transcript changed (revision …). Start again from offset 0.` | The transcript was edited meanwhile; the assistant should read from the start. |
| `Rate limit reached. Try again in 60 seconds.` | Wait a minute. |
| `Invalid parameter: …` | The assistant used a wrong parameter (for example too large a page); repeating usually helps. |
| `api disabled` / `mcp disabled` (HTTP 403) | Ask the administrator to turn it on. |
| HTTP 401 | The key is wrong, revoked or belongs to an inactive account. |
| `origin not allowed` (HTTP 403) | The client runs in a browser on another address. Which addresses may connect is decided by the administrator (`SITE_URL` and the trusted origins). |
| `request too large` (HTTP 413) | The request is too large; the assistant should send a smaller one. |
| `rate limited` (HTTP 429, `Retry-After` header) | Too many requests. Wait a minute. |

The limits apply per user, all of their keys together: at most 600 requests a minute, of which at most 120 messages other than tool calls and 300 tool calls; the tools `whoami` and `search_transcriptions` at most 30 calls a minute, the other tools 120. One request body may be at most 64 kB.

Search is accent-sensitive: when a word written without diacritics finds nothing, try the spelling with diacritics.

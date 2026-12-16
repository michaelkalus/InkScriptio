# AI assistants (MCP)

InkScriptio can work with an AI assistant through the **MCP** standard (Model Context Protocol). The assistant can then search and read your transcriptions without you copying text by hand. Access is **read-only**: the assistant changes and deletes nothing. The one exception is the [Claude Desktop extension](#claude-desktop), which can also upload a file from your computer for transcription.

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

The lists follow the administrator's settings and secure mode for transcription (in secure mode for transcription `cloud` is always `none`). The default is the method an API upload without a chosen method would use for the default language (and so does the `upload_recording` tool of the [Claude Desktop extension](#claude-desktop)); when the account may use none for it, the line reads `Default: none available.` The web recorder may additionally fall back to another allowed local model for a language the default model does not support. Both lines describe the account, so a key without the `read` permission sees them too.

The parameter `max_chars` bounds the size of one page of transcript text (12,000 characters by default, at most 60,000), so a small local model can ask for smaller pages. A single spoken segment longer than a page is shortened, and a note at the end of the line says how many characters were not shown.

!!! note "Uploading"
    The tools of the `/mcp` endpoint are read-only. The [Claude Desktop extension](#claude-desktop) can upload a recording from the assistant; otherwise upload in the web application or through the [API](api.md#uploading-a-recording).

## Three ways to use it

| Mode | What you need | Where the text goes |
|---|---|---|
| **1. Fully local** | InkScriptio on the local network and an AI tool with a local model on your computer | Nowhere, nothing leaves your network |
| **2. Cloud AI tool on your computer** | InkScriptio on the local network and an AI tool (for example Claude Code or Claude Desktop) running on your computer | The text the assistant reads is sent to that AI provider |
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

Claude Desktop has an extension that installs from a single file and can also upload. It is described in its own section, [Claude Desktop](#claude-desktop).

## Claude Desktop { #claude-desktop }

The Claude Desktop extension (the file `inkscriptio.mcpb`) connects the Claude Desktop application to your InkScriptio. The assistant gets the same tools as in other clients (`whoami`, listing, searching and reading transcriptions) plus two tools that run on your computer:

- `upload_recording` uploads one audio or video file from your computer to your InkScriptio account for transcription,
- `get_job` waits for that transcription to finish and reports its state.

The assistant then reads the transcript, and you can keep working with it in the same conversation, for example have the minutes of a meeting written up.

### Where to get the file

You get `inkscriptio.mcpb` from **your InkScriptio administrator**. The project's automatic build (CI) produces it as a build artifact, which is kept for 14 days; the administrator downloads it there and hands it out. Developers can build it themselves as described in `mcp/desktop/README.md` in the source code. It is not offered in a store or on any public download page.

The extension needs the same as the other clients (see [Before you start](#before-you-start)): the administrator must have the API and MCP turned on, and you need an API key. The extension never goes around these switches: while the administrator has the API or MCP turned off, `upload_recording` uploads nothing and `get_job` asks for nothing; both only answer `An administrator has switched this off in InkScriptio (Site Settings, API).`

### Installing

1. Have the Claude Desktop application installed.
2. Open `inkscriptio.mcpb` with a double-click. Claude Desktop offers to install the InkScriptio extension; confirm.
3. Fill in the three extension settings:

| Setting | What goes in |
|---|---|
| **InkScriptio address** | The address of your InkScriptio, for example `https://inkscriptio.example`. The address you open in the browser is enough; if you add `/mcp` or `/api/v1` by mistake, the extension removes it. |
| **API key** | An API key created in InkScriptio under Settings, API keys (see [API access](api.md#api-keys)). Claude Desktop stores it as a sensitive value. |
| **Allowed upload folders** | The folders the extension may upload from. The defaults are **Downloads** and **Desktop**; you can change them or add others. On Windows with OneDrive folder redirection, the default Desktop folder may not be the Desktop you see (that one lives under OneDrive); choose the folders explicitly then. |

4. Ask the assistant, for example, "Who am I in InkScriptio?". It calls `whoami` and answers who the key belongs to, what the key may do and which transcription methods the account may use. This confirms the setup works.

**Which key to use:**

- A key with **both `read` and `upload`** gives the full experience: browse, search and read transcriptions, and upload.
- A key with **only `upload`** can upload a file and return the transcript text of **this key's own uploads**, but cannot browse or search your other transcriptions.
- A key with **only `read`** can browse and read, but not upload.

Reading through the extension follows your account's rules as well. When the account is in **secure mode for summaries** or you have not signed in to the web for too long (see [Before you start](#before-you-start)), the assistant does not get the transcript text, not even of your own upload; it only reports that the transcription is done. Open the transcript in the web application then.

### Uploading a file

Tell the assistant which file to upload and give the **full path** of the file, for example:

- "Upload /Users/jana/Downloads/board-meeting.m4a and transcribe it in Czech."
- "Upload C:\Users\jana\Desktop\interview.mp3 with the title *Supplier interview* and the tag *purchasing*."

On macOS and Linux the short form `~/Downloads/file.m4a` works too.

You can give the assistant a **title** for the recording (otherwise the file name is used), the **language**, up to 10 **tags** and the **transcription method** (see below). The assistant uploads the file, waits up to two minutes for the upload to finish and reports the job number and the method used, for example *Transcription runs with turbo (local).* A large file keeps uploading in the background, and the assistant asks for the progress with `get_job`. That tool waits for a change for at most 50 seconds at a time, so for a longer transcription the assistant calls it several times. When the wait is over it asks the server nothing more, and a status request still running at that moment is ended; only the first status request of a call (at most 20 seconds when the server is slow) and reading a page of the transcript (at most 60 seconds) can add to the wait.

When the transcription is done, the assistant reads it (with a `read` key through `read_transcript`, with an `upload`-only key page by page straight from `get_job`), and you can work with the text in the same conversation.

**What the extension can and cannot do:**

- It uploads **only from the folders chosen in the settings** (including their subfolders), and only the file whose path you tell the assistant. A file outside these folders is refused; move it into one of them or add its folder in the extension settings.
- **A file attached to the conversation cannot be uploaded.** Attachments go to Claude only; the extension never sees them. Save the file in an allowed folder and tell the assistant its path.
- It uploads **only audio and video files**. The extension checks the beginning of the file for a known audio or video format (the content decides, not the extension), and the server checks the file again. Accepted are WAV, AVI, MP3, raw AAC (`.aac` in the ADTS format), the MP4 family (MP4, M4A, MOV, 3GP, Sony XAVC), Ogg (including Opus), FLAC and WebM/MKV. Not accepted are, for example, `.wma` or `.aiff` files, photos and documents; convert such a recording to M4A or MP3, for example, or upload it in the web application.
- **One file per call.** The assistant uploads several files one after another.
- The largest file size is set by the server. The `Largest upload` line of `whoami` shows it (200 MB by default).
- The server accepts at most **20 uploads per hour** per account (every attempt counts, a repeated upload too). Beyond that the assistant says `The server asks to wait … seconds, then try again.`
- **Uploading the same file again** (the same content, even under another name) sends the file once more, but the server recognises it and neither stores nor transcribes it again: the assistant reports the earlier job and its state. If you really want the file transcribed again, tell the assistant so explicitly (it then uploads it as a new recording). A file that was already uploaded with another key is likewise sent, recognised and not stored again; open it in the web application.
- The extension uploads only after `whoami` answered in the same call. When the extension cannot find out what the key may do (the server is unreachable, limits requests or answers unexpectedly), it uploads nothing and does not even open the file.
- **Closing Claude Desktop during an upload stops the upload**, and the file has to be uploaded again. A job that has already reached the server is transcribed without Claude Desktop; after a restart the assistant can ask for it by its job number.

### Choosing the transcription method

You can tell the assistant which model to use or whether to transcribe locally or in the cloud ("transcribe it locally", "use the turbo model"). **The organization's rules always apply**: a method the administrator does not allow or that secure mode forbids is refused by the server and nothing is stored; it is never silently replaced by another. Without a choice your default method is used. Which methods you may use and which one is the default is shown by `whoami`. Details in [Transcription method](api.md#transcription-method).

### Security

A transcript is recorded speech, someone else's words. It may contain a sentence that reads like an instruction to the assistant, for example to upload some file. The tools mark transcript text as data, and the extension limits what such a sentence could achieve:

- only a file from the folders you chose can be uploaded,
- only a file whose beginning matches a known audio or video format (the server checks it again),
- and only to **your own InkScriptio account**; the extension sends nothing anywhere else.

Claude Desktop asks for permission before it uses a tool. For `upload_recording`, **keep it asking every time** and do not allow it permanently; that way you see and confirm every upload. Keep nothing in the allowed folders that should not go to InkScriptio.

### Network and privacy

- The extension connects **only to your InkScriptio server** and needs no other internet access. The Claude Desktop application itself does talk to its own service, though: **the transcript text the assistant reads goes to the AI provider** you use (mode 2 in the table above). With a client that runs a local model, the text stays on your machines.
- On a local network without HTTPS (the address starts with `http://`), the API key and the recording travel **unencrypted** inside that network. The extension allows such a connection and only writes a warning to its log. Use `https://` where you can.

### When something does not work

| Sentence from the assistant | What to do |
|---|---|
| `INK_SERVER (InkScriptio address) must be an http:// or https:// address…` | Correct the address in the extension settings, for example `https://inkscriptio.example`. |
| `INK_API_KEY (API key) is not set…` | Enter the API key in the extension settings. |
| `Cannot reach InkScriptio at …` | Check the address and the network connection (for an installation on a local network you must be on that network or on the VPN). |
| `The API key is not valid…` | The key is wrong, revoked or belongs to an inactive account. Create a new one and enter it in the extension settings. |
| `This API key lacks the "upload" permission.` | Create a key with the `upload` permission for uploading. |
| `An administrator has switched this off in InkScriptio…` | The administrator has the API or MCP turned off. The extension then uploads nothing and `get_job` asks for nothing. |
| `InkScriptio is limiting requests right now. Try again in a minute.` | The server limits requests (for example `whoami` at most 30 times a minute). The extension uploaded nothing; try again in a minute. |
| `InkScriptio is limiting requests right now. Try again in a minute. Ask again with the same offset.` | Reading a page of the transcript hit the limit. Ask for the same page again in a minute. |
| `The extension is shutting down; nothing was uploaded.` | Claude Desktop was closing the extension. Upload the file again after a restart. |
| `Uploads are limited to the folders chosen in the extension settings…` | The file is outside the allowed folders. Move it or add its folder in the extension settings. |
| `The file is not an audio or video file.` | The extension does not accept this format; see the list above. |
| `The path must be the absolute path of the file.` / `The file was not found.` | Give the full path of the file and check that it exists. |
| `The path does not name a regular file.` | The path leads to a folder or another special item. Give the path of the file itself. |
| `The file is empty.` | The file has no content (for example a recording that failed). Check the file. |
| `The file cannot be read. Check its permissions.` | The file exists but cannot be opened. Check its permissions. On macOS the system may first ask whether Claude may access the Desktop or Downloads folder; allow it (System Settings, Privacy & Security, Files and Folders). |
| `The file is larger than the server allows (… MB).` | The file exceeds the server's limit. Shorten or compress the recording. |
| `The file changed while it was being uploaded. Try again.` | The file changed during the upload (for example it was still downloading). Wait and try again. |
| `This transcription method is not allowed for your account (…).` | The chosen method is not allowed. Ask for `whoami` and choose an allowed method, or none. |
| `No transcription method is available for your account…` | The account has no allowed method; contact the administrator. |
| `This file was uploaded before. Job id …` | The file was uploaded already; the assistant works with the earlier job. |
| `This file was already uploaded with another key; open it in InkScriptio.` | Another key uploaded the file; find it in the web application. |
| `No such upload. The extension may have been restarted…` | Claude Desktop restarted in the meantime. Upload the file again or ask by the job number. |
| `… The transcript cannot be read here: the account is in secure mode…` | The account is in secure mode. Open the transcript in the web application. |
| `… Reading is paused until you sign in to InkScriptio on the web.` | Sign in to the web application and try again. |
| `The job answer is too large to read here. Open the transcript in InkScriptio.` | The job's answer (transcript, summary and AI notice together, more than 2 MB) is too large to read through `get_job`. Use a key with the `read` permission or open it in the web application. |
| `InkScriptio at … sent an answer that is too large. Try again later.` | An answer of the server was larger than the extension reads (4 MB, an error answer 64 kB). Check the address; otherwise try again later. |
| `InkScriptio refused the call (JSON-RPC error …).` | The server refused a call of one of its tools (for example an unknown tool). The extension passes on only the number, not the server's text. |
| `The server asks to wait … seconds, then try again.` | The server is busy or a limit was reached (for example 20 uploads per hour). Wait for the time given. |
| `InkScriptio refused the request (HTTP …).` | The server refused the request for another reason. Try again later; if it repeats, tell the administrator the number. |
| `InkScriptio at … did not answer as expected. Try again later.` | The server sent an answer the extension does not understand (for example a wrong address that leads to another website, or a proxy page instead of the answer of `whoami`). The extension uploaded nothing. Check the address; otherwise try again later. |
| `Still uploading: … % of … MB. Call get_job with id …` | A large file is still uploading. The assistant follows it with `get_job`; keep Claude Desktop open. |
| `No such job for this API key. Jobs are visible only to the key that uploaded them.` | The job number is wrong or belongs to another key. Find the transcription in the web application. |
| `Job …: failed.` / `Job …: failed (…).` | The transcription failed on the server. Try another method or ask the administrator; the details are in the web application. |
| `Job …: done. Read it with read_transcript if this API key can read, or open it in InkScriptio.` | The extension could not find out what the key may do (for example the server was briefly unavailable). With a `read` key the assistant reads the transcript with `read_transcript`; otherwise open it in the web application. |
| `Job …: done. The transcript cannot be read with this API key. Open it in InkScriptio.` | Reading is blocked for an unknown reason. Open the transcript in the web application. |

### Limits

- Transcript text from `get_job` is read in pages (12,000 characters). If someone edits the transcript meanwhile, the pages may shift; have the assistant read again from the start.
- Closing Claude Desktop stops uploads in progress.
- The extension checks the account (`whoami`, and for transcript text from `get_job` also the read block) right before it uploads or reads. A change the administrator makes in that same moment (switching MCP off, turning on secure mode) may not apply to a request already on its way; the server's REST API itself does not check the MCP switch.
- A shortcut (symbolic link) inside an allowed folder that leads outside it is not uploaded. From the answer the assistant can still tell whether its target exists, and on Windows such a link may make the computer contact a network location. Keep no such links in the allowed folders.
- Everything the assistant reads through the server's own tools (`list_transcriptions`, `read_transcript` and the others) comes from your InkScriptio server exactly as the server sends it. The extension passes it on unchanged, except that it removes the API key wherever it appears.
- The file `dist/server.mjs` of the extension can be run with `node` in another client that supports MCP over stdio. Such use is **not supported** and not tested by us.
- According to Anthropic's documentation, owners of Claude Team and Enterprise plans can distribute the extension to their organization centrally. The steps are in Anthropic's documentation, not in this manual.

## Client verification status { #client-verification-status }

So far the Claude Desktop extension has been tried without the Claude Desktop application: with the official MCP client over stdio against a test installation, the whole way from listing through upload and waiting to reading the transcript, including a 150 MB file.

Scenarios: **1** list all my transcriptions including shared ones, **2** find a transcript by title and then by content and read it, **3** upload a file and work with the transcript in the same conversation.

| Client | 1. Listing | 2. Search and read | 3. Upload |
|---|---|---|---|
| Claude Desktop (extension) | not verified yet | not verified yet | not verified yet |
| Claude Code | listing verified (2.1.348), shared not verified yet | verified (2.1.348) | not applicable (no extension) |
| opencode + local model | listing verified (1.19.6, qwen3 8B), shared not verified yet | verified (1.19.6, qwen3 8B) | not applicable (no extension) |
| LM Studio | not verified yet | not verified yet | not applicable (no extension) |
| Open WebUI | not verified yet | not verified yet | not applicable (no extension) |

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

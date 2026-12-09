# AI summaries

InkScriptio can automatically generate a structured summary from a completed transcription. This is especially useful for long meetings, lectures or interviews where you need to capture the key points quickly without reading the whole text.

## How to generate a summary

![Summary in the transcription detail](../assets/screenshots/transcription-summary.png)

1. Open the detail of a completed transcription.
2. In the panel on the right find the **Summary** section (on a phone below the transcript, **Summary ↓** link next to the tabs). If the transcription already has a summary, expand **Create another summary**.
3. Choose a **template** — each template defines what the AI should write out and how (see below).
4. Click **Generate**.
5. Wait — below the form you can see whether the summary is waiting in the queue or being generated. Processing usually takes 20–180 seconds depending on the length of the recording; when it is done the page reloads and opens the **Summary** tab.

A finished summary has its own **Summary** tab in the detail with the full text; the panel on the right shows its beginning and a **Full summary** link.

**Local or cloud summary.** If the administrator has enabled cloud summarisation, a **Local** / **Cloud** switch appears above the template selection. A local summary is produced by a model on your server (Ollama); a cloud summary sends the transcript text to the provider (Claude). The line below the form always says which one will be used. If secure mode for summarisation is on, or cloud summarisation is not enabled, the switch is not shown and summaries are always generated locally.

!!! info "Availability"
    Summaries are available only if the administrator has configured an AI model. If the form is missing from the **Summary** section or generation reports that no model is available, contact your system administrator.

    **Models currently available for summaries:**

    - **Local — Qwen3:8B** (Ollama): data does not leave the server; processing runs directly on your organisation's server.
    - **Cloud — Claude Haiku** (Anthropic): higher speed and capacity for very long transcriptions; data is sent to the Anthropic cloud. *(Currently switched off by the administrator.)* Check Anthropic's terms before use — see [Security and privacy](privacy.md).

## Summary templates

![Managing summary templates](../assets/screenshots/summary-templates.png)

A template tells the AI how to process the transcription. InkScriptio offers predefined templates and lets you create your own.

### Predefined templates

- **Key Points & Actions** — main decisions, tasks and follow-up steps
- **Comprehensive Summary** — a detailed overview that keeps the structure and context
- **Quick Brief** — 3–5 sentences for a quick overview

### Custom templates

If the predefined templates do not suit you, create your own:

1. Go to **Settings → Summary Templates**.
2. Click **New Template**.
3. Enter a name and the instructions for the AI.
4. Save.

The custom template is offered every time you generate a summary from then on.

The templates page (the **Manage templates** link below the summary form) has two lists:

- **My Templates** — your own templates. **Edit** changes the name and the instructions right in the list, **Delete** removes the template.
- **Global Templates** — templates available to all users. They cannot be edited or deleted, but **Duplicate** creates your own copy (with *(copy)* added to the name) that you can then adapt.

**Tip for writing instructions:** Structure the instructions in three parts:

```
ROLE: You are an assistant for [area, e.g. business meetings].

TASK: Process this transcript and list:
- The main topics of the discussion
- Decisions taken
- Tasks and the people responsible for them

FORMAT: Use bullet points. Be brief but specific. Include names, numbers and deadlines.
```

## Managing summaries

- **History**: All summaries for a transcription are kept — each generation creates a new record. When a transcription has several summaries, switch between them with the buttons above the text in the **Summary** tab.
- **Copy**: Click **Copy** to copy the text to the clipboard.
- **Delete**: Individual summaries can be deleted with the **Delete** button.
- **New summary**: You can generate another summary with a different template at any time (**Create another summary** in the panel on the right).

## Exporting summaries

Summaries can be exported as **TXT**, **PDF** and **DOCX** — just like transcriptions. See [Export](export.md).

## Recording length and limits

The local AI can process recordings up to roughly **5–6 hours** long. Longer transcriptions may be truncated. Summarisation does not block other transcriptions — summaries run in a queue of their own. For details on how queues work see [Processing queues](queues.md).

# Sharing transcriptions

You can open a transcription to colleagues from the same organization. Everyone
signs in with their own account, nothing is sent anywhere and nothing leaves
the server. There are no public links without sign-in.

!!! note "Sharing is switched on by the administrator"
    The **Share** button and the **Shared with me** tab appear only when the
    administrator has switched sharing on and your account belongs to the
    organization. Accounts that sign in through SSO belong to it automatically;
    local accounts are added by the administrator.

## Sharing a transcription

1. Open a completed transcription and click **Share**.
2. Enter the colleague's email address. Depending on the administrator's
   setting, either the whole address, or start typing a name and pick from the
   suggestions.
3. Choose the role and decide whether the share includes summaries and the
   recording.
4. Confirm with **Share**.

When the address does not belong to an active account in your organization,
the application only says the person was not found. It does not tell whether
the account does not exist, is outside the organization, or is switched off.

## Roles

| May | Viewer | Editor | Owner |
|-----|:------:|:------:|:-----:|
| read the transcript, search it, copy the text | yes | yes | yes |
| read summaries (when part of the share) | yes | yes | yes |
| play the recording (when part of the share) | yes | yes | yes |
| correct sentences, speakers and the title, add flags | – | yes | yes |
| see the edit history and undo changes | – | yes | yes |
| export (TXT, PDF, DOCX, SRT, VTT) | – | – | yes |
| create and delete summaries, manage tags | – | – | yes |
| share further, delete the transcription or the recording | – | – | yes |

- A recipient can only play the recording. Download of the original file is
  not offered. Keep in mind that whoever can play a recording is technically
  able to save or record it; share without the recording if that matters.
- The recipient does not see your tags. Other transcriptions of the same
  recording are not shared.
- An editor's changes carry their name in the [edit history](transcriptions.md#edit-history)
  and can be undone. When two people change the same sentence, the second one
  gets a warning instead of a silent overwrite.
- The notice that the text was created by AI is shown to the recipient too.

## Changing and ending a share

The **Share** page lists the people you share the transcription with. For each
of them you can change the role and the extent (**Save**) or end the share
(**Stop sharing**). Ending takes effect immediately, also for a page the
recipient has open.

A share also ends by itself:

- when the transcription is deleted (by hand or by data retention) – the
  recipient loses it at the same moment you do;
- when the recording is deleted – the text stays shared, playback does not;
- when the recipient's account is deactivated – for good;
- when your account is deactivated or removed from the organization –
  temporarily, for as long as that lasts.

## Shared with me

Transcriptions somebody shares with you are under **Transcriptions → Shared
with me**. They do not appear in the regular list, on the dashboard or among
files. Each shows who shares it and in which role.

The transcription belongs to its owner: their settings decide how long it is
kept, and the deletion date shown with it is theirs. If you do not want a
shared transcription, choose **Remove from my list** in **More actions**.

## What is recorded

In the audit log the administrator sees who shared what with whom, changes
and ends of shares, and that a recipient opened a shared transcription, played
its recording or edited the text. The text of transcripts and summaries is
never written to the audit log.

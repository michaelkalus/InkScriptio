# Sharing transcriptions

You can open a transcription to colleagues from the same organization. Everyone
signs in with their own account and nothing leaves the server. There are no
public links without sign-in.

!!! note "Sharing is switched on by the administrator"
    The **Share** button and the **Shared with me** tab appear only when the
    administrator has switched sharing on and your account belongs to the
    organization. Accounts that sign in through SSO belong to it automatically;
    local accounts are added by the administrator.

## Sharing a transcription

![The Share page of a transcription](../assets/screenshots/sharing-page.en.png)

1. Open a completed transcription and click **Share**.
2. Enter the colleague's email address. Depending on the administrator's
   setting, either the whole address, or start typing a name and pick from the
   suggestions.
3. Choose the role and decide whether the share includes summaries and the
   recording and whether the recipient may export.
4. Optionally set **Share until** – the date after which the share ends by
   itself.
5. Confirm with **Share**.

When the administrator switched it on, the recipient gets an email with the
name of the person sharing and a link to the application (no title and no
text of the transcription). It is sent only to people who have email
notifications switched on in their settings.

When the address does not belong to an active account in your organization,
the application only says the person was not found. It does not tell whether
the account does not exist, is outside the organization, or is switched off.

## Roles

| May | Viewer | Editor | Manager | Owner |
|-----|:------:|:------:|:-------:|:-----:|
| read the transcript, search it, copy the text | yes | yes | yes | yes |
| read summaries (when part of the share) | yes | yes | yes | yes |
| play the recording (when part of the share) | yes | yes | yes | yes |
| export (when the share allows it) | yes | yes | yes | yes |
| correct sentences, speakers and the title, add flags | – | yes | yes | yes |
| see the edit history and undo changes | – | yes | yes | yes |
| share with more people, change and end their shares | – | – | yes | yes |
| create a link for the organization, share with a group | – | – | – | yes |
| create and delete summaries, manage tags | – | – | – | yes |
| delete the transcription or the recording | – | – | – | yes |

The **Manager** role is offered only when the administrator of the system
allowed it. A manager cannot change their own share (only give it up),
shares only with people from the owner's organization and cannot give more
than their own personal share has: when it comes without the recording or
export, they cannot grant these to others, and what they create or extend
does not end later than their own share. What they have only through a link
for the organization cannot be passed on.

- A recipient's export is the same as yours, including the notice that the
  text was created by AI. While the notice is on, a recipient does not get the
  SRT format, which has no place for it. The application has no control over an exported
  file; allow export only where that is fine.
- Allowing export also makes the transcription readable for the recipient
  through the [API](api.md), for example by their AI assistant. The summary
  only when the share includes summaries. Without export a shared
  transcription is not visible through the API.

- A recipient can only play the recording. Download of the original file is
  not offered. Keep in mind that whoever can play a recording is technically
  able to save or record it; share without the recording if that matters.
- The recipient does not see your tags. Other transcriptions of the same
  recording are not shared.
- An editor's changes carry their name in the [edit history](transcriptions.md#edit-history)
  and can be undone. When two people change the same sentence, the second one
  gets a warning instead of a silent overwrite.
- The notice that the text was created by AI is shown to the recipient too.

## Overview of what you share

In **Transcriptions → My transcriptions** and on the dashboard a shared
transcription carries the **shared** badge; hovering over it tells with whom
(number of people, groups, a link for the organization). The **Sharing**
filter above the list keeps only the transcriptions you share with somebody
right now – all of them, or only those shared with a colleague, with a group
or by a link. Shares that ended or expired do not count.

## Changing and ending a share

The **Share** page lists the people you share the transcription with. For each
of them you can change the role and the extent (**Save**) or end the share
(**Stop sharing**). Ending takes effect immediately, also for a page the
recipient has open.

A share also ends by itself:

- when the **Share until** date passes – the record stays in the list marked
  as expired and a new date renews it;
- when the transcription is deleted (by hand or by data retention) – the
  recipient loses it at the same moment you do;
- when the recording is deleted – the text stays shared, playback does not;
- when the recipient's account is deactivated – for good;
- when your account is deactivated or removed from the organization –
  temporarily, for as long as that lasts. The administrator can transfer the
  transcriptions of a colleague who leaves to another owner; the shares then
  continue under the new owner.

## Sharing with a group

When the administrator allowed it, the **Share** page also offers **Share
with a group**. Groups (a department, for example) come from your
organization's directory and the administrator prepares their list.

- Everyone who was in the group at their last sign-in can open the
  transcription and finds it under **Shared with me**. Nothing is sent to
  anybody.
- Membership is not kept in the application, it comes from the directory:
  for somebody who joins or leaves the group, access changes after their next
  sign-in.
- A group gets the Viewer role, or Editor when the administrator allowed
  that. The extent and the end date are set as for a share with one person.
- A member of the group cannot remove such a transcription from their list;
  the owner ends a share with a group.

## Link for the organization

![The page a link for the organization opens](../assets/screenshots/sharing-join.en.png)

When the administrator allowed it, you can create a link on the **Share**
page. Anyone from your organization who has the link and signs in with their
own account can then open the transcription. It does not work without sign-in
or for people outside the organization.

- The address of the link is shown **only once**, right after it is created.
  Copy it; the application does not store it. If you lose it, create a new
  link.
- The link gives the Viewer role, or Editor when the administrator allowed
  that. You can change its extent (summaries, recording, export, end date) at
  any time; the link stays the same.
- Whoever opens the link signs in and confirms with **Open the
  transcription**. From then on they have it under **Shared with me**. The
  page shows how many people opened it.
- **Switch the link off** ends the access of everyone who opened it. So does
  creating a new link: a transcription has one valid link at a time.
- Send the link only to the people the transcription is meant for. Anyone
  from the organization who gets hold of it can open the transcription.

## Shared with me

![The Shared with me list](../assets/screenshots/shared-with-me.en.png)

![The transcription as its recipient sees it](../assets/screenshots/shared-detail.en.png)

Transcriptions somebody shares with you are under **Transcriptions → Shared
with me**. They do not appear in the regular list, on the dashboard or among
files. Each shows who shares it and in which role.

The transcription belongs to its owner: their settings decide how long it is
kept, and the deletion date shown with it is theirs. If you do not want a
shared transcription, choose **Remove from my list** in **More actions**.

## What is recorded

In the audit log the administrator sees who shared what with whom, changes
and ends of shares, who opened a link for the organization, and that a
recipient opened a shared transcription, played its recording, edited the text
or exported it. The text of transcripts and summaries is
never written to the audit log.

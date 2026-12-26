# Bugs found: media-and-approval

Site: sandbox https://erpdev.reckon.tech, signed in as the owner (System Manager). Tested at 1440 px and 390 px. Browser console had no
script errors; the only red lines were the 417 answers described in MA-01.

| Id | Page | Steps | Expected | Actual | Severity | Status |
|---|---|---|---|---|---|---|
| MA-01 | Media Studio > Your pictures (also Your videos) | Open Your pictures while some drafts are old | Expired drafts are hidden or marked "Expired", as the Waiting for approval tab and the Approval Inbox already do | The tab shows 5 expired drafts as broken images (only the file name) with **Approve** and **Reject** buttons, labelled "Waiting for approval". The picture and video requests answer 417 "This draft expired. Please create it again." (6 red lines in the console). The Waiting for approval tab and the inbox correctly show nothing, so the three places disagree | Medium | Not fixed. The expiry check is in the media service (`api_v1_media.approval_inbox` / `list_assets`), not a small page change |
| MA-02 | Video Studio > In progress | Start a video in one browser, then open Video Studio in another browser or another computer (or clear browser data) | The list of videos being made is the same everywhere, like in Media Studio | The list keeps video ids only in the browser (`localStorage`), so it shows "No videos are being made right now" elsewhere and after clearing data; the video itself is still under Your videos, but a plan waiting for approval cannot be reached | Medium | Not fixed. Needs a server list of video jobs (new API) |
| MA-03 | Video Studio > In progress > Open | Open a finished video | One status line | The line read "Ready for your review · Ready for your review." (status and message were the same words) | Low | **Fixed**: the message is shown only when it differs from the status (`video_studio.js`, `media_studio.js`), test `tests/test_manual_media_pages.py` |
| MA-04 | DocType lists and forms (Media Asset, Media Generation Job, Video Generation Job, Revision) | Open any list or form | Plain words as on the Studio pages ("Waiting for approval", "Ready for your review") | Raw codes are shown: `pending_approval`, `needs_review`, `approved` | Low | Not fixed (DocType JSON is lead-owned) |
| MA-05 | Media Generation Job and Video Generation Job forms | Open any record | Section headings in plain words | A stray heading **Col 1** sits above Language, Shape, Quality level | Low | Not fixed (DocType JSON is lead-owned) |
| MA-06 | Job forms versus Media Studio | Compare a job's cost fields with Check the cost | One currency | Job forms show the company currency symbol (a taka sign), Media Studio always shows US dollars | Low | Not fixed. Needs a decision on which currency to show |
| MA-07 | Media Studio > Your brand | Open the tab when no logo is set and approved pictures exist | Text that fits what is shown | The text says "Approve a picture of your logo first, then choose it here" while approved pictures to choose from are listed right below it | Low | Fixed: the Logo part now has **Use our business logo** and **Upload a logo**; the old text is gone (not retried on screen) |
| MA-08 | DocType lists and forms (all media records) | Open a list or form as System Manager | App-made records have no manual Add or Save | **Add Media Asset** (and similar) and **Save** are shown, although these records are meant to be made only by the app | Low | Not fixed (shared DocType JSON) |
| MA-09 | Media Studio on a phone (390 px) | Open Make something | All fields clear | The floating chat and Aura buttons at the bottom right cover part of the Quality field and the page bottom | Low | Not fixed (global widgets, not this chapter) |
| MA-10 | Manual program | Open `/desk/app/media-asset` as written in SPEC.md | The list | "Page app not found". On this site the route is `/desk/media-asset` (it opens inside the Sales Agent workspace) | Info | SPEC note: examples with `app/` do not work here |

## Behaviour that looked odd but is by design
- The Waiting for approval tab and the Approval Inbox leave out drafts whose temporary file expired (the code says so on purpose).
- The Approval Inbox was empty, so the decision buttons for agent runs and posts could not be seen.

## Not tested, and why
- **Make it**, **See the slides first**, **Write the plan**, **Approve the plan and start**, **Try this scene again**, **Make variations**, **Make another size** (send): they call paid picture, text or video services.
- **Approve**, **Reject**, **Approve and post**, **Approve for later**: the only pictures, videos and posts are other people's test data; the rule is not to decide real items. The Approve, Reject, Make a new version and Post this picture windows were opened and closed with Escape only.
- **Connect Google Drive**, **Reconnect**, **Disconnect and remove access**, **Use a new Reckon Sales Agent folder**, **Disconnect Canva**, **Edit in Canva**: change a shared connection.
- **Save** on Your brand: changes a company-wide setting.
- Plan editing (Step 2 of 3): no video was waiting at that step.
- Different roles (user versus manager): only one signed-in session (System Manager) was available.
- Slow or failing networks: not simulated.

## Records created by this test
None. No records were created, changed or deleted. Browser storage for the video list was set to one existing job id for a screenshot and then removed.

## Light theme retake (screenshots)

All 44 screenshots were retaken in the Light theme. Nothing was changed in the app. No new contrast bugs: text, buttons and status badges are readable. Two small notes (not bugs):
- The pick-a-guide-picture checkboxes (Make something tab) are faint on a pale beige picture.
- The grey placeholder text in the Description box is light but readable.
The signed-in user's name and email in the sidebar footer are hidden in every shot.

## Test data for the light theme retake

**Records created for this chapter: none.** All lists are already filled (10 pictures, 11 picture requests, 4 video requests, 6 approvals, 11 versions, 7 scenes, 16 processing jobs, 6 Drive folders, usage rows), except two:
- **Approval Inbox** (empty) and **Media Publication** (empty). Both are only filled by the app: an inbox item needs a new picture draft (this costs AI credit), and a publication is made by "Approve and post", which approves a real post. A hand-made Media Publication record could be picked up and sent, so none was made. The empty states are shown and described in the chapter on purpose.

## Feature request

**FR-MA-01: No way to upload a reference picture** (and the manual test needed a Drive-only upload screen). Media Studio, Video Studio and the Approval Inbox have no upload control; the only guide is an approved picture the studio made. For people using real brand photos or faces, an upload that saves straight to Google Drive (never to Frappe File) is needed. Not built; for the owner to decide.

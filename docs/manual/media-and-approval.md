# Media and approval

**In short:** this chapter is about making pictures and videos for your marketing and getting a person's approval before anything goes out. You ask in plain words, the studio makes it, a manager approves it, and the approved file is saved in your own Google Drive. It is useful to anyone who markets the business, and essential for the managers and admins who approve and who keep the Drive connection working.

This chapter covers the four pages where pictures and videos are made, checked and saved, and the record types behind them:

| Page | Menu path | What it is for |
|---|---|---|
| Media Studio | Sales Agent > Social Content Agent > Media Studio | Describe a picture or a set of slides, watch it being made, approve it, post it, keep your brand rules and logo, set up daily posts (Autopilot) |
| Video Studio | Sales Agent > Social Content Agent > Video Studio | Describe a short video, check the plan scene by scene, watch it being made, approve it |
| Approval Inbox | Sales Agent > Social Content Agent > Approval Inbox | Everything that waits for a person's decision, in one list |
| Google Drive | Sales Agent > Social Content Agent > Google Drive | Connect the Google Drive where all pictures and videos are saved |

Screenshots were taken on the test site (sandbox), signed in as a System Manager. Email addresses are masked. The test site uses a
fake picture service, so the pictures in the screenshots are plain coloured squares. Nothing here was sent, posted or paid for.

Three rules hold on every page:

- **Nothing is posted anywhere until a person approves it.** Every picture and video waits for approval first. The one exception is Autopilot with **Approve and post automatically** ticked, which is off until a manager switches it on (Task 9).
- **Your Google Drive is the only place media is kept.** Pictures and videos are saved in your own Google Drive. The app keeps only the file's name and its Drive ID.
- **Only an admin or a manager can approve or reject.** Other people can look and make requests, but they do not see the Approve buttons.

---

## 1. Media Studio

**What this is for.** Media Studio is where you ask for pictures and slide sets for your social posts, in plain words, like briefing a designer. It also keeps every picture in one place, with its approval status and your brand rules.

**When you would use it.**
- A marketing person needs a banner for a weekend offer and describes it instead of waiting for a designer.
- A manager opens the Your pictures tab on Monday morning to approve the pictures made last week.
- The owner sets the brand colours and the most the team may spend, so every picture follows the same rules.

### What it is for and who uses it
Media Studio makes pictures and slide sets (carousels) from a short description, in your brand's style. Anyone on the sales team can ask for a
picture; only admins and managers can approve one. It has seven tabs; the last (Waiting for approval) is only shown to admins and managers.

### How to open it
Sales Agent > Social Content Agent > Media Studio. The two buttons at the top right open **Google Drive** and **Approval Inbox**.

### Screen tour
![Media Studio, Make something tab](images/media-and-approval/10-media-studio-make.png)

1. **Tabs**: Make something, In progress, Your pictures, Posts, Your brand, Autopilot, Waiting for approval. (The screenshots were taken before the Autopilot tab and the logo buttons were added.)
2. **Google Drive notice** (not in this picture, because Drive is connected): a yellow note above the tabs appears when Drive is not connected or no folder is chosen. It links to the Google Drive page. Pictures cannot be saved until it is fixed.
3. **Description**: what you want, as you would tell a designer (3 to 4,000 characters).
4. **What kind**: *One picture* or *A set of slides (carousel)*. Choosing the set adds **How many slides?** (2 to 10, default 5) and a button **See the slides first**.
5. **Language of the text**: English or Bangla.
6. **Where will you use it?**: Facebook or Instagram post (square), Facebook or Instagram post (tall), Story, reel or WhatsApp status, LinkedIn post or link preview, Website banner or video cover. Choosing one sets **Shape** for you.
7. **Shape**: Square (feed post), Tall (feed post), Story or reel (full screen), Wide (video cover, website), Link preview.
8. **Quality**: *Lowest cost*, *Balanced* (default), *Best quality*.
9. **Campaign (optional)**: link the picture to one of your campaigns.
10. **Most you want to spend on this (optional)**: a limit in money for this request.
11. **Use an approved picture as a guide (optional, up to 6)**: tick approved pictures of your own business to guide the new one. Until a picture is approved this shows a hint instead.
12. **Check the cost** and **Make it**.

### Task 1: Check what a picture will cost
1. Type a description.
2. Click **Check the cost**.

![The cost shown under the form](images/media-and-approval/17-media-check-cost.png)

You see *Expected cost* and *Left in this month's budget*. If the cost is higher than the budget you get a warning in plain words telling you to change the quality, the slide count or the budget on the Your brand tab. This only estimates; nothing is made or paid.

If you click **Check the cost** or **Make it** with the description empty, the box turns purple with the message *Describe what you want in a few words first.*

![The empty description message](images/media-and-approval/16-media-empty-description.png)

### Task 2: Make a picture (not pressed in the test)
1. Fill the description, choose the kind, language, place, shape and quality.
2. Click **Make it**. A question appears: *This is expected to cost about … Start?* (or *Start making this now?* when no price is available). If the cost is above your budget the question is replaced by the warning.
3. Click **OK**. A green message says *Started. It will appear under "In progress".* and the page moves to the In progress tab.

**Not pressed**: Make it, See the slides first. They call the picture or text service, which can cost money. What they do is taken from the page's own labels and messages.

![Slide options appear for a carousel](images/media-and-approval/18-media-carousel-options.png)

### Task 3: Follow what is being made
Open **In progress**. Each request shows the first words of its description, a status, a message and its cost. While it is running the list refreshes by itself every four seconds, and a **Stop** button appears. When a picture is ready the status is *Ready for your review* and a **Look at it** button opens Your pictures. The list comes from the server, so it survives a refresh and shows on another computer.

![In progress](images/media-and-approval/11-media-in-progress.png)

### Task 3a: See what a job used and what it cost (run log)

Every picture, carousel and video keeps a step-by-step log. It shows which AI model was used and how hard it was asked to think (effort), how many tokens went in and out (and how many came from the cache), what it cost in US dollars, how long it took, how many retries and changes there were, and one plain sentence for every step: what was asked, what came back, each retry and each quality check.

1. In **Media Studio** open **In progress** and press **What it used and cost** under a job. In **Video Studio** press the same button on the video list.
2. Or open the job itself (**Media Generation Job** or **Video Generation Job**) or the **Media Asset**: the log is under **Step by step**; the totals are in the section above it.
3. Read the top boxes first: total cost, AI cost, tokens in and out, time, retries. A carousel adds up its slides.
4. If a box says **price not set**, the AI model has no price in the price table, so the cost shown is at least that much (never zero).

The usage page (**Costs and usage**) also shows what the AI itself cost this month, by model.

**Alert when a job finishes.** When a picture, carousel or video is ready, did not work, or is blocked (for example the AI account is paused at its usage limit), the person who asked gets a note in the bell and one email: what was made, the AI model, tokens in and out, cost, and a link to the record. A failure says why in plain words. A carousel sends one alert, not one per slide. Admins set this per company in **Sales Agent Settings → Alerts when a picture or video is finished**: switch it on or off (on by default), send it to the person who asked, and add other users or email addresses.

### Task 3b: Watch or play what was made

Open the job or the saved picture and the player is at the top of the page. Pictures show as a preview; a carousel has **Previous** and **Next** to move through its slides. Videos and audio have a normal player (play, pause, move along the bar, full screen). A document shows an **Open** link. **Download** appears only if you may read the item. In Media Studio and Video Studio, press **Play** on a job.

If there is nothing to play yet you will see a plain sentence instead, such as "This video is still being made", "This picture could not be made. The log below says why." or "Google Drive is not connected, so the file cannot be shown." Files are shown through Reckon after it checks it is your business's own; nothing is copied anywhere except your Google Drive.

### Task 4: Look at, approve or reject pictures
Open **Your pictures**. Each card shows the picture (or a video player), its approval label (*Waiting for approval*, *Approved*, *Rejected*), the version, the file name and these buttons:

- **Download**: save the file to your computer.
- **Approve** and **Reject** (admins and managers, only while waiting). Approve asks *Approve this picture?* with an optional comment. Reject asks *Reject this picture?* and requires a reason: *Why not? (the next try will use this)*.
- **Make variations**: opens *Make a new version*, where you write *What should be different?*. The picture you have stays as it is; the new version waits for approval.
- **Post it** (approved pictures only): opens the posting window (Task 6).
- **Edit in Canva** (approved pictures, when Canva is connected): see the Canva card on the Google Drive page.

![Your pictures](images/media-and-approval/12-media-your-pictures.png)

![The Approve window](images/media-and-approval/53-approve-dialog.png)
![The Reject window](images/media-and-approval/52-reject-dialog.png)
![Make a new version](images/media-and-approval/50-make-variation-dialog.png)

The windows were opened and closed with Escape; **Approve**, **Reject** and **Make it** inside them were **not pressed**, because the test pictures are real records that other people may use.

### Task 5: Check the Waiting for approval tab
Admins and managers see this tab. It lists the same pictures, videos and Canva returns as the Approval Inbox (section 3). With nothing waiting it says *Nothing is waiting for your approval.*

![Waiting for approval](images/media-and-approval/15-media-waiting-approval.png)

### Task 6: Post an approved picture (not pressed)
Click **Post it** on an approved card. The window **Post this picture** says: only an approved picture can be posted; a manager's choice here approves the post; only the exact text, place and account approved can go out and any change needs approving again; a post can be cancelled before it is sent. Fields: **Where to post** (Facebook Page, LinkedIn, Instagram), **Which account**, **Post text** (required), **Link to add (optional)**, **Describe the picture for people who cannot see it (optional)**, **When** (*As soon as possible* or a time). The button is **Approve and post** for a manager. A person who cannot approve sends it for approval instead.

![The posting window](images/media-and-approval/51-post-it-dialog.png)

**Not pressed**: Approve and post. It would publish.

### Task 7: See your posts
The **Posts** tab lists the posts made from pictures with their status. When there are none it says *Nothing has been posted yet. Approve a picture, then use "Post it".*

![Posts tab](images/media-and-approval/13-media-posts.png)

### Task 8: Set your brand rules
The **Your brand** tab holds the rules every picture and video follows: **Brand name**, **How should it sound?** (with quick choices Friendly, Professional, Bold, Playful, Calm), **Brand colours** (**Add a colour**, up to 8), **Always do**, **Never do**, **Never claim** (one per line), **Logo** (see Task 8a), **Logo position**, **Logo width**, **Space around the logo**, **The logo must be on every picture**, **Limits** (AI services you allow; **Most you want to spend each month (USD)**; **Allow a backup service that follows different data rules**) and **Save**. Other people see the fields locked with *Ask a Sales Agent admin or manager to change these.* **Save** was **not pressed**: it changes a setting shared by the whole company.

![Your brand](images/media-and-approval/14-media-your-brand.png)

### Task 8a: Add your logo
Admins and managers only, under **Logo** on the **Your brand** tab. There are three ways:

- **Use our business logo** takes the logo already on your business (company) record. The button shows only when one is there.
- **Upload a logo** takes a PNG, JPEG or WebP picture from your computer, up to 5 MB and 16 to 4,096 pixels wide and tall. A PNG with a clear background looks best.
- Choose one of your approved pictures and press **Save**.

The first two save at once (*Logo saved.*) and show the logo. The logo is kept in your own Google Drive, so connect Google Drive first. To take it off, tick **Remove the current logo** and press **Save**.

Set **Logo position**, **Logo width** and **Space around the logo**, then **Save**. When **The logo must be on every picture** is ticked and a logo is set, every new picture gets your real logo file in that place. The app does it itself; the picture maker is told not to draw a logo of its own. Look at it once before approving.

### Task 9: Let Autopilot make and post a picture every day
The **Autopilot** tab makes a picture from your own topics every day and prepares it as a post. It uses your monthly picture budget. Everyone can see the tab; only admins and managers can change it.

**Before you start:** connect Google Drive, and connect a Facebook Page or LinkedIn account. Instagram and videos cannot be posted from here.

1. Under **Topics, used in turn**, write for each topic the **Picture to make** and the **Text to post with it**. **Add a topic** adds another (up to 30). Topics are used one after another.
2. Choose **Posts a day** (1, 2 or 3), **Post time**, **Time zone** (Asia/Dhaka for Bangladesh), **Language of the text** and **Shape**. The second and third posts follow 3 hours apart.
3. Choose your **Facebook Page**, your **LinkedIn account**, or both.
4. Tick **Switch autopilot on** and press **Save**.

**Approve and post automatically** is a separate tick, off by default. With it on, posts go public without anyone reading them, in your name, and you are asked to confirm. A picture still waits for a person when the automatic checks did not pass, when it has words in it or a product photograph, when the text uses a claim your brand rules ban, or when the logo is required but none is set.

Without that tick, each picture waits for approval, and then the post waits too (*A manager has to approve the post in the Approval Inbox.*).

Pictures are made about 3 hours before the post time. Times that have already passed when you switch it on are not posted. Something not ready or approved within 48 hours of its post time is left out. **Recent posts by autopilot** lists what happened: Waiting to start, Creating, Waiting for approval, Saving to Google Drive, Post waiting for approval, Will be posted, Posted, Did not work, Not posted or Stopped.

**Stop autopilot** switches it off and cancels the posts not sent yet. Pictures already waiting stay in the approval queue.

**Autopilot pauses or stops** and says why at the top of the tab when: the subscription is not active, the person who switched it on can no longer approve, AI and sending or social posting are switched off, the social account is no longer connected, or Google Drive is not connected.

### What happens next
A request becomes a job. The picture is made, checked automatically (size, text, brand rules), kept as a temporary draft, and shown under Your pictures as *Waiting for approval*. When someone approves it, it is saved to your Google Drive and can be posted. Rejecting it keeps your reason for the next try. A draft that is not decided for a while expires: it is removed from the Waiting for approval tab and the Approval Inbox, and you must make it again.

### Common problems
- *Connect Google Drive first. Your pictures are saved there, in your own account.* Open the Google Drive page and connect.
- *Choose where your pictures are saved in Google Drive.* Connected but no folder yet: choose one on the Google Drive page.
- *This is more than your budget allows.* Lower the quality or the number of slides, or raise the monthly limit on Your brand.
- *Describe what you want in a few words first.* The description needs at least 3 characters.
- A picture that shows only its file name (broken image) with an *Approve* button: the draft has expired (see bug MA-01). Make it again.

### Good to know
- On phones (390 px wide) the page stacks into one column and has no sideways scroll.
- **You cannot upload your own reference picture.** The only guide you can give is an approved picture that the studio already made. There is no upload screen yet (feature request FR-MA-01 in the bugs list).
- Keyboard: Tab moves through the menu and then the page; the tabs are buttons and respond to Enter.
- Costs are shown in US dollars on this page.
- Not tested: the Autopilot tab and the logo buttons (described from the app's own labels and messages, not tried on screen), Make it, See the slides first, Make variations (send), Approve and Reject (send), Post it (send), Edit in Canva, Save on Your brand, Stop.

---

## 2. Video Studio

**What this is for.** Video Studio turns a short description into a finished short video, scene by scene. You check the plan first, so you do not pay for a video you do not want.

**When you would use it.**
- A shop owner wants a 20-second clip for Instagram Reels about a new product.
- A rep wants the same video in a second shape for a different social site.
- A manager checks that a plan has the right scenes before the money is spent making them.

### What it is for and who uses it
Video Studio makes short videos in three steps: describe, check a written plan scene by scene, then watch it being made and approve it. Sales team members describe; only admins and managers approve the plan and the finished video.

### How to open it
Sales Agent > Social Content Agent > Video Studio. The top right button opens **Google Drive**. Tabs: **Make a video**, **In progress**, **Your videos**.

### Screen tour
![Video Studio, Make a video](images/media-and-approval/20-video-studio-make.png)

1. **What is the video about?**: description (3 to 4,000 characters).
2. **Language**: English or Bangla. **Shape**: Story or reel, 9:16 (720 x 1280); Tall feed post, 4:5 (720 x 900); Square feed post, 1:1 (720 x 720); Wide, website or YouTube, 16:9 (1280 x 720). Some video services make only 9:16 and 16:9, and tell you so. **Length**: 10, 15, 20 or 30 seconds. **Quality**: Lowest cost (animated slides), Balanced, Best quality.
3. **Add a spoken voiceover** and **Add subtitles**: ticked by default. **Background music**: *None* (default), *Calm*, *Upbeat* or *Corporate*. The app makes the music itself (not an AI music service), at no extra cost, and it gets quieter while the voice speaks. The plan step shows the music you chose.
4. **Where will it be shown?**: Instagram Reels, TikTok, YouTube Shorts, Square post, Instagram feed, Wide video. Choosing one sets the shape.
5. **Voice**: *Standard voice* or voices offered for the chosen language. **Logo**: starts at the place set on your Brand screen (bottom right unless you changed it); you can pick another corner, Centre or *No logo* for this video. *No logo* is not offered when the Brand screen says the logo must be on every picture and a logo is set.
6. **Words to show on the video (optional)** with **Where should the words go?** (Bottom, Middle, Top).
7. **How to say certain words (optional)**: one per line, like `Reckon = Reckon, as in reckoning`.
8. **Campaign (optional)** and **Most you want to spend on this (optional)**.
9. **Write the plan**.

Clicking **Write the plan** with an empty description shows *Describe the video in a few words first.*

![Empty description](images/media-and-approval/23-video-empty-description.png)

### Task 1: Write the plan (not pressed)
Fill the form and click **Write the plan**. A request is created and the page opens the In progress tab on this video. **Not pressed**: it asks the AI text service to write the scenes, which costs money. Nothing is paid for the video itself yet.

### Task 2: Check the plan and approve it (not tested, no video was waiting at this step)
When the status is *storyboard review*, the page shows **Step 2 of 3: check the plan**. For each scene you can change **What we see**, **What is said** and **Seconds** (1 to 10). The line under the scenes shows the **Total length** and **Expected cost** and updates as you change seconds. An admin or manager clicks **Approve the plan and start** and confirms *This is expected to cost about … Approve the plan and start making the video?* Others see *Ask a Sales Agent admin or manager to approve the plan.* **Stop and discard** cancels the video. This is the step that starts paid work.

### Task 3: Follow the making of a video
Open **In progress** > **Open**. **Step 3 of 3: making your video** lists each scene with its progress. A failed scene has **Try this scene again** (admin or manager). **Stop** cancels. When it is done you see **Your video is ready** with a player and the button **Approve it under "Your videos"**.

![Video in progress list](images/media-and-approval/24-video-in-progress-list.png)
![A finished video](images/media-and-approval/25-video-one-job.png)

### Animated slides (lowest cost, made by Reckon)
Choose **Quality: Lowest cost (animated slides)** and Claude plans the video as short slides instead of asking a video service for film. Each scene is written as plain lines you can edit, for example `Layout: title`, `Headline: Spring sale starts Friday`, `Text: Every shoe, one weekend`, `Items: a | b | c`, `Number: 24/7`, `Site: example.com`. Layouts: **title**, **bullets**, **stat**, **offer**, **cta**. The slides use your brand colours (first colour is the background, second the accent) and move in with a gentle animation. The server draws them itself, so there is no film cost; only the AI that writes the plan is counted, and it shows in the run log. Only one animated video of your company is made at a time; a second one waits until the first is finished. If the server cannot draw slides (no browser or, for Bangla, no Bangla font), this choice is not offered and you are told so in plain words. A person still approves the video before it is saved to Google Drive.

### Task 4: Approve a video or make another size
Open **Your videos**. Each card has the player, the approval label and: **Download**, **Approve**, **Reject** (waiting videos; admin or manager) and, on approved videos, **Make another size**. That window asks **Where will it be shown?** and **How should it fit?** (*pad* keeps the whole picture, *crop* fills the frame) and starts a new version that waits for approval.

![Your videos](images/media-and-approval/22-video-your-videos.png)

**Not pressed**: Approve, Reject, Make another size.

### What happens next
The plan is approved, each scene is made, the voice, any background music and subtitles are added, the scenes are joined and checked, the video is kept as a draft and then saved to Google Drive once approved. Nothing is posted by the studio.

### Common problems
- *Connect Google Drive first. Your videos are saved there, in your own account.* See the Google Drive page.
- *This video could not be found.* The video belongs to another company, or was removed.
- *The plan could not be loaded.* Reload; if it stays, ask support.
- *No videos are being made right now.* This tab only lists videos started in this browser (bug MA-02). Look under **Your videos**, or open the video record (section 5).

### Good to know
- The Video Studio has no Approval Inbox button, but videos waiting for approval appear in the Approval Inbox.
- On a phone (390 px wide) the page fits with no sideways scroll.

![Video Studio on a phone](images/media-and-approval/26-video-phone.png)

---

## 3. Approval Inbox

**What this is for.** The Approval Inbox is one list of everything that is waiting for a person to say yes or no. It exists so nothing goes out, and nothing is saved as final, without a person's decision.

**When you would use it.**
- A manager starts the day here and clears every picture and video waiting for them.
- An owner wants to be sure that nothing was approved by mistake and checks what is still open.
- A team member asks "why has my picture not gone out?" and the answer is that it is still waiting here.

### What it is for and who uses it
One place for everything waiting for a decision: pictures, videos, pictures brought back from Canva, agent runs that paused for approval and posts waiting to go out. Only Sales Agent admins and managers can use it; others see *Ask a Sales Agent admin or manager to do this.*

### How to open it
Sales Agent > Social Content Agent > Approval Inbox, or the **Approval Inbox** button in Media Studio.

### Screen tour
![Approval Inbox (nothing waiting)](images/media-and-approval/30-approval-inbox.png)

1. **Waiting for your decision** with a number badge: how many things wait in total.
2. **Refresh**: reloads the list and shows *Up to date.*
3. Sections, each shown only when it has items: **Pictures**, **Videos**, **Brought back from Canva** (*These are new versions made in Canva. Your original is untouched.*), **Agent runs**, **Posts**.
4. Pictures, Canva returns and videos are cards with **Approve** and **Reject** (as in Media Studio).
5. An **Agent run** row shows the goal, what needs approval and the cost, with **Approve** and **Reject** (both ask for confirmation; Reject needs a reason).
6. A **Post** row shows the picture, text, channel and who asked, with **Approve and post now** (asks *Approve this post and send it now?*), **Approve for later** (asks for a date and time) and **Reject** (*Reject this post? It will not be sent.*).
7. A note *Not shown yet: Agent runs, Posts. They appear here once they are switched on.* shows when a part is not switched on.
8. If the list cannot be loaded: *The list could not be loaded.* with **Try again**.

### Tasks
- **See what waits**: open the page; the badge and sections tell you.
- **Decide a picture or video**: click Approve (optional comment) or Reject (reason needed).
- **Decide a post**: Approve and post now, Approve for later, or Reject.
- **Decide an agent run**: Approve (the agent continues) or Reject (the agent stops here; your reason is used for the next try).

### Test result
The inbox was empty on the test site, so no decision buttons could be shown or tested (they were not pressed in any case). Phone layout: fine.

![Approval Inbox on a phone](images/media-and-approval/31-inbox-phone.png)

### What happens next
An approved picture or video is saved to Google Drive and can be used. An approved post is sent now or at the time you chose, exactly as approved. A rejected item is kept with your reason and is not used.

### Common problems
- The inbox is empty but Your pictures shows *Waiting for approval* items: those drafts have expired (bug MA-01).
- *Ask a Sales Agent admin or manager to do this.* Your role cannot decide.

### Good to know
Approval is a permission, not a score: the app never approves for you. Approving a post is what sends it.

---

## 4. Google Drive

**What this is for.** This page connects your company's Google Drive. All pictures and videos are saved there, in your own account, never in a Reckon store. Without the connection nothing can be kept.

**When you would use it.**
- The admin sets up the Drive connection once, when the company starts using the studios.
- The admin sees that the connection stopped working and reconnects it.
- The company wants pictures saved in a fresh folder, or wants to remove Reckon's access.

### What it is for and who uses it
Shows whether your company's Google Drive is connected and where pictures and videos are saved. Everyone can see it. Only admins and managers see the buttons. The app only sees the folders and files it creates.

### How to open it
Sales Agent > Social Content Agent > Google Drive, or the **Google Drive** button in Media Studio or Video Studio. The **Media Studio** button goes back.

### Screen tour
![Google Drive page](images/media-and-approval/40-drive-connection.png)

1. **Where your media is saved**: a green dot and **Connected**, the **Google account** and **Saving to the folder** (or *Not chosen yet*).
2. **Want your pictures saved somewhere else?** (or *Choose where your pictures are saved.* when no folder is chosen). **Use a new Reckon Sales Agent folder** makes a new folder in your Drive. **Choose a folder in Google Drive** shows only when the folder chooser is switched on for the site (here it is not: *Choosing one of your own folders is not switched on for this site yet.*). Old files stay where they are; new ones go to the new folder.
3. **Reconnect Google Drive**: sign in with Google again (use when access expired).
4. **Disconnect and remove access**: asks *Disconnect Google Drive? Your files stay in Drive, but no new pictures can be saved until you connect again.* It deletes our saved sign-in and removes our access at Google.
5. When not connected: a red dot, *Google Drive is not connected yet.* and **Connect Google Drive** (or *Reconnect Google Drive* when the sign-in expired). People who cannot manage it see *Ask a Sales Agent admin or manager to connect it.*
6. **Canva (optional)**: connect Canva to edit an approved picture and bring it back as a new version for approval. **Disconnect Canva** removes the link. The original is never replaced and nothing is posted without approval. If the site administrator has not set Canva up, the card says **Not set up** and Media Studio shows no Canva buttons; nothing else is affected and no message pops up.

### Tasks
- **Connect**: Connect Google Drive, sign in with Google, allow access to the files the app creates. You return to this page with *Google Drive is connected.* If Google refuses, a red box shows *Google Drive was not connected* and a short reason.
- **Move saving to a new folder**: click Use a new Reckon Sales Agent folder; *Your folder is ready.*
- **Disconnect**: Disconnect and remove access, confirm.

**Not pressed**: Connect Google Drive, Reconnect Google Drive, Disconnect and remove access, Use a new Reckon Sales Agent folder, Disconnect Canva. They change the connection that everyone in the company uses. (What they do is taken from the page's labels and messages.)

![Google Drive on a phone](images/media-and-approval/41-drive-phone.png)

### Common problems
- *Google Drive was not connected* plus a reason after returning from Google: try Connect again, using the right Google account.
- *Google Drive could not be opened. Please try again, or use a new Reckon Sales Agent folder.* The folder chooser failed.
- Pictures stop saving: reconnect Google Drive.

### Good to know
Sign-in details are kept safely by the app and are never shown on screen. Phone layout is fine.

---

## 5. Record types behind the pages

All of these are created by the app, not by people. They are in the Sales Agent workspace and can be opened by searching the name in the search bar (or at `/desk/<name-with-dashes>`, for example `/desk/media-asset`). Admins, managers and users can read them; only System Manager and Vendor Superuser can change them, and you should not: the Studio pages are the safe way. The list pages show an **Add** button and the forms a **Save** button even though people should not create or edit these records by hand.

### Media Asset

**What this is for.** One record for each picture, set of slides or video. It holds the name, the type, the approval status and the Drive file ID. It does not hold the picture itself.

**When you would use it.**
- An admin checks which pictures are approved and which are still waiting.
- Someone is asked "where is that picture saved?" and finds its record and Drive ID.
![Media Asset list](images/media-and-approval/60-list-media-asset.png)
![Media Asset form](images/media-and-approval/80-form-media-asset.png)

One picture, slide or video, with its current approval. Created when a request finishes. Filters: ID, Company, Type, Campaign, File name, Approval.

| Field | What it shows | Example |
|---|---|---|
| Company | Your company (required) | Reckon Technologies Ltd. |
| Type | image, carousel or video | image |
| File name | Name of the file | media-n086akiai0-r1.png |
| File type | The kind of file | image/png |
| Checksum | A fingerprint proving the file is unchanged | b13c5d… |
| Current version | The latest version number | 1 |
| Approval | draft, pending_approval (waiting), approved, rejected | pending_approval |
| Created by | The person who asked | Administrator |
| Slide | Slide number in a carousel (0 for single pictures) | 0 |
| Provider, Model, Prompt version | Which service and settings made it | fake, fake-image-1 |

Further fields (Drive file ID, folder ID, size, origin generated/uploaded/derived, source asset, variant, reference role, human review required) are lower on the form.

### Media Asset Revision

**What this is for.** One record for each version of a picture. Asking for changes makes a new version, and the old one stays.

**When you would use it.**
- A manager wants to see how a picture looked before the last change.
- The team needs proof of which version was approved.
![Media Asset Revision list](images/media-and-approval/65-list-media-asset-revision.png)
![Media Asset Revision form](images/media-and-approval/85-form-media-asset-revision.png)

Each version of an asset (an asset is never overwritten). Fields: Company, Asset, Version, Approval, Drive file ID, Checksum, File type, Size, Width, Height, **Automatic checks** (not_run, passed, needs_attention, failed) with **Check notes**, Generation job, Canva design, Service, Model, Skills used, **Approved by / Approved on**, Created by, Change description, **Human review required** with **Why a person must review**, Operation and Size preset.

### Media Approval

**What this is for.** The record of one decision: who approved or rejected which version, and when. It is the proof that a person said yes.

**When you would use it.**
- An owner checks who approved a picture that went out.
- A manager looks up why a picture was rejected.
![Media Approval list](images/media-and-approval/64-list-media-approval.png)
![Media Approval form](images/media-and-approval/84-form-media-approval.png)

The permanent record of each decision: Company, Asset, Version, **Decision** (approve or reject), **Decided by**, **Decided on**, Comment, Generation job, Requested by, Status (Approved or Rejected). Created when someone approves or rejects; nobody can edit or delete it.

### Media Generation Job

**What this is for.** One record for each picture request, with its progress, cost and any problem. It is the work order behind a picture.

**When you would use it.**
- A rep asks why a picture is taking long and an admin looks at the job.
- The owner checks what a picture cost.
![Media Generation Job list](images/media-and-approval/61-list-media-generation-job.png)
![Media Generation Job form](images/media-and-approval/81-form-media-generation-job.png)

One request for a picture or slide. Fields: Company, **Status** (queued, generating, quality_check, needs_review = ready for your review, uploading, completed, failed, cancelled), Type, Requested by, Campaign, Language, Shape, **Quality level**, **Spending limit**, **Estimated cost**, **Actual cost**, **Brief**, Service, Model, Skills used, Automatic checks, **What went wrong** (when failed), Asset and Version (the result), Drive upload status, Fallbacks used. Slide jobs point to their **Carousel job**; variations point to **Variation of**.

### Video Generation Job

**What this is for.** One record for each video request. It follows the video from the plan to the finished file.

**When you would use it.**
- An admin finds out at which step a video stopped.
- A manager checks the cost of a video.
![Video Generation Job list](images/media-and-approval/62-list-video-generation-job.png)
![Video Generation Job form](images/media-and-approval/82-form-video-generation-job.png)

One video request. Fields: Company, **Status** (queued, storyboard_review, generating_scenes, voice, assembling, quality_check, needs_review, uploading, completed, failed, cancelled), Requested by, Language, Shape, Quality level, **Planned length (seconds)**, **Voiceover**, **Subtitles**, Spending limit, Estimated and Actual cost, **Brief**, **Storyboard** (the plan as text), Video, Voice and Transcription models, Asset and Version, Automatic checks, Progress message, What went wrong, Restarts. Technical detail is for support only.

### Video Scene

**What this is for.** One record for each scene of a video, with its words, picture and status. A video is made of scenes.

**When you would use it.**
- A manager looks at a single scene that failed and needs trying again.
- A writer checks the exact words spoken in scene 3.
![Video Scene list](images/media-and-approval/68-list-video-scene.png)
![Video Scene form](images/media-and-approval/88-form-video-scene.png)

One scene of a video: Company, Video job, **Scene** number, **Status** (pending, generating, done, failed, cancelled), **Seconds**, Attempts, Service, Model, **Cost**, **Picture description**, **Spoken words**, What went wrong, **Saved in Google Drive**.

### Media Publication

**What this is for.** One record for each post made from an approved picture: where it goes, the text, and when. Only exactly what was approved can be sent.

**When you would use it.**
- A manager checks what is scheduled to go out this week.
- An admin finds out why a post failed.
![Media Publication list](images/media-and-approval/63-list-media-publication.png)

A post of a picture. Created from **Post it**. None existed on the test site (empty list: *No Media Publication created*). Fields: Company, Picture, Version, **Channel** (Facebook Page, LinkedIn, Instagram, Fake (test only)), Account, **Status** (draft, pending_approval, approved, scheduled, publishing, published, failed, cancelled), **Scheduled for**, **Text**, Link, Picture description, Requested by, **Post approved by/on**, **Picture version approved by/on**, Attempts, Channel post ID and address, Published on, Problem. Only exactly what was approved can be sent.

### Brand Profile

**What this is for.** The company's brand rules: colours, tone, logo and spending limits. Every picture follows them.

**When you would use it.**
- The owner changes the brand colour once and all later pictures use it.
- A manager lowers the monthly spending limit.
![Brand Profile list](images/media-and-approval/67-list-brand-profile.png)
![Brand Profile form](images/media-and-approval/87-form-brand-profile.png)

The company's brand rules (one per company), edited from the **Your brand** tab: Brand name, Brand colours (hex codes, one per line), Tone of voice, Always do, Never do, Claims we never make, Logo must appear, Logo (Drive file ID), Monthly picture budget (USD), Allowed image services, Allow a backup service with different data rules, Logo position, width and margin. Admins and managers can edit; users can read.

### Media Autopilot Setting and Media Autopilot Item
The **Setting** is one per company: what you chose on the Autopilot tab. An **Item** is one day's post and where it has got to. Both are written by the app; use the tab, not the records.

### Media Storage Connection

**What this is for.** The record of the Google Drive connection of the company. It shows whether Drive is connected and which account.

**When you would use it.**
- An admin checks that Drive is still connected.
- Support looks at the connection when pictures cannot be saved.
![Media Storage Connection list](images/media-and-approval/66-list-media-storage-connection.png)

The Google Drive link of the company (one per company), managed from the Google Drive page. Shows Status (Connected, Expired, Revoked), Google account, Connected by, Root folder name and ID, Last verified, Granted scopes. The **access token** and **refresh token** show only as dots and must never be copied. The form screenshot is left out on purpose because it shows folder IDs.

### Other technical records

**What this is for.** Records the app keeps for its own work: usage and cost rows, processing jobs and Drive folders. Most people never open them.

**When you would use it.**
- The owner looks at the usage rows to see monthly AI spend.
- An admin checks the processing jobs when a video is stuck.
- **Media Generation Usage** (cost lines per request: service, model, quantity, estimated and actual cost, Reserved/Reconciled/Released) ![list](images/media-and-approval/69-list-media-generation-usage.png)
- **Media Processing Job** (the step that saves a file to Drive: operation, status, attempts, cleanup, error details) ![list](images/media-and-approval/70-list-media-processing-job.png)
- **Media Drive Folder** (the folders the app made in your Drive: folder ID, purpose, campaign, display name) ![list](images/media-and-approval/71-list-media-drive-folder.png)

These are for support and audit; users do not need to open them.

### Who can see or change them
Read: Sales Agent Admin, Manager and User (and System Manager). Change: System Manager and Vendor Superuser only (Brand Profile: Admin and Manager can edit). Media Approval is create-only. Records belong to one company; you only see your own company's.

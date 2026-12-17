# Bangla quality pass, December 2026

Scope: `reckon_sales_agent/translations/bn.csv` (5,089 rows, no rows added, removed or reordered; only the Bangla column changed).
Glossary: `docs/language-bn-glossary.md`.

## What was done

1. **Batch 1 (commit 479c17f)**: glossary, then a rule-based terminology sweep over the whole file (557 rows, then 728 more for Save/Edit/Health and similar), plus about 25 hand edits in rows 0-300. Six rows (English rows 220-225) had each other's Bangla (a rotation) and were put back in the right order.
2. **Batch 2**: every row from 300 to the end was read by a reviewer pass; 579 rows were reworded. Two more shifted rows were found and fixed ("Belongs to" and one near 2511). Placeholders, HTML and line breaks were checked automatically for every edited row.

## Rows changed by area (batch 2)

| Area | Rows reworded | Left unsure |
|---|---|---|
| Conversations, Lead Agent, Campaign Studio, Automation (rows 300-900) | 48 | 6 |
| Campaign Studio, Lead Agent settings, Help Center (900-1500) | 70 | 6 |
| Connections, Social Content, Lead Agent errors, field labels (1500-2100) | 56 | 9 |
| Field and DocType labels, Social Content, Drive (2100-2700) | 78 | 7 |
| Drive, Media, Canva, Video, Social Content (2700-3300) | 46 | 5 |
| Conversations, Support assistant, Help Center (3300-3900) | 94 | 8 |
| Lead capture, Review queue, Health, WhatsApp (3900-4500) | 100 | 10 |
| Sales Analytics, WhatsApp, Agent Studio, Health check, errors (4500-end) | 88 | 9 |
| **Total** | **580** | **60** |

Batch 1 sweep: about 1,300 further rows had a term replaced file-wide (the change is mechanical, see glossary). Rows 0-300 (Sales Agent home, Lead Finder, sidebar, Conversations help text, activity feed) were reviewed by hand.

## Glossary decisions (the ones that changed the most rows)

- মেসেজ instead of বার্তা; কনভারসেশন instead of কথোপকথন; রিভিউ instead of পর্যালোচনা; রিসার্চ instead of গবেষণা; রিপোর্ট instead of প্রতিবেদন.
- কানেক্ট / ডিসকানেক্ট / কানেকশন instead of সংযুক্ত / বিচ্ছিন্ন / সংযোগ.
- সেভ instead of সংরক্ষণ (সংরক্ষণ stays only for data retention rules); এডিট instead of সম্পাদনা; শিডিউল instead of সময়সূচি.
- নোটিফিকেশন, ইম্পোর্ট, এক্সপোর্ট, রিমাইন্ডার, আপডেট, সেন্ডার, অ্যাসিস্ট্যান্ট, ফিল্টার, প্রোভাইডার, হেলথ চেক replace the Sanskrit-style or literal words.
- Brand names are in Bangla script (হোয়াটসঅ্যাপ, ফেসবুক, গুগল, মেটা, ইনস্টাগ্রাম, লিংকডইন, ইউটিউব, টিকটক, টেলিগ্রাম). Code names such as `frappe_whatsapp` stay in English.
- বাদ দিন for Reject, বাতিল করুন only for Cancel.

## Rows to confirm with a native speaker (left alone, unclear or not sure)

- `Check whether they` → তারা কি করেছে তা যাচাই করুন : Fragment label; unclear what follows (opened/clicked...). Maybe 'তারা কিছু করেছেন কি না দেখুন'.
- `Could not be decided` → সিদ্ধান্ত নেওয়া যায়নি : Context unclear (email verification result?); maybe 'যাচাই করা যায়নি'.
- `Each path starts with` → প্রতিটি পথ শুরু হয় : Fragment; context unclear.
- `Last name` → পদবি : 'পদবি' can also mean job title; maybe 'শেষ নাম'.
- `Started; follow it in Live activity.` → শুরু হয়েছে; চলমান কার্যকলাপে অনুসরণ করুন। : Check name of 'Live activity' screen matches its own translation elsewhere.
- `Make a new signing secret? The old one stops working.` → নতুন স্বাক্ষরের সিক্রেট বানাবেন? পুরোনোটি আর কাজ করবে না। : 'signing secret' maybe 'সাইনিং সিক্রেট'; native check.
- `Iterate` → পুনরাবৃত্তি করুন : Unclear lifecycle step; 'পুনরাবৃত্তি করুন' is stiff, a native speaker should pick e.g. 'আবার চেষ্টা করুন' or 'উন্নত করুন'
- `Too early` → অনেক আগে : 'Too early' status meaning unclear; 'অনেক আগে' may read as 'long ago'
- `Needs a person` → একজন মানুষের দরকার : 'Needs a person' - 'একজন মানুষের দরকার' reads odd; maybe 'কাউকে দেখতে হবে'
- `e.g. pharmacy, medicine shop, ফার্মেসি` → যেমন: ফার্মেসি, ওষুধের দোকান, ফার্মেসি : English example already contains Bangla ফার্মেসি so Bangla duplicates it
- `Effort` → প্রচেষ্টা : 'Effort' (AI effort level?) 'প্রচেষ্টা' may be unclear
- `Remind {0} when a chat waits longer than (minutes, 0 = off)` → কোনো চ্যাট এর চেয়ে বেশি সময় (মিনিট, ০ = বন্ধ) অপেক্ষায় থাকলে {0}-কে মনে করান : Long sentence; reading order awkward but meaning looks right
- `Sequence` → ক্রম : Glossary says ফলো-আপ সিকুয়েন্স, but this label may mean order/position number; confirm context.
- `Market Summary` → মার্কেট ব্রিফ : Bangla says মার্কেট ব্রিফ; may be intentional per glossary, confirm field meaning.
- `AI Effort` → এআই প্রচেষ্টা : প্রচেষ্টা sounds odd for an AI reasoning-effort setting; need context.
- `Choose Off, Assist or Auto-send.` → বন্ধ, সহায়তা বা স্বয়ংক্রিয় পাঠানো বেছে নিন। : Option names (বন্ধ, সহায়তা, স্বয়ংক্রিয় পাঠানো) must match the dropdown labels.
- `Leave Out` → বাদ দিন : Unclear if label or action.
- `No written channel for this lead: {0}` → এই লিডের জন্য কোনো লিখিত চ্যানেল নেই: {0} : লিখিত চ্যানেল is stiff; meaning of written channel (email/SMS/WhatsApp) unclear.
- `{0} has no active Sales Agent subscription. Vendors can list their own companies` → {0}-এর কোনো সক্রিয় সেলস এজেন্ট সাবস্ক্রিপশন নেই। ভেন্ডররা নিজেদের কোম্পানি তালিকাভুক্ত কর : English source is truncated; Bangla complete.
- `Confidence` → আস্থা : আস্থা reads odd for a score; maybe নিশ্চয়তা.
- `Version` → সংস্করণ : সংস্করণ vs ভার্সন: consider ভার্সন across all rows.
- `Answer to a Reply` → উত্তরের জবাব : Unclear which record it points to; 'উত্তরের জবাব' reads odd. Check the field's purpose.
- `Discovery Campaign` → আবিষ্কার ক্যাম্পেইন : Glossary: Discovery = অনুসন্ধান, but 'আবিষ্কার' (discover/invent) is used for Discovery Campaign/Job/Limit (rows 2180, 2228, 2327, 2346). Decide one term (e.g. 
- `Separate Dimensions` → আলাদা মাত্রা : 'Separate Dimensions' unclear (image sizes? chart axes?). 'আলাদা মাত্রা' may be wrong.
- `Next Start After This Run` → এই রানের পর পরের শুরু : Meaning of 'Next Start After This Run' unclear; Bangla is stiff but not certain of the right wording.
- `Twilio connected first` → আগে টুইলিও কানেক্ট করা : Unclear context (prerequisite label?). Bangla is literal.
- `Sales Market Segment` → সেলস বাজার সেগমেন্ট : 'বাজার সেগমেন্ট' vs 'মার্কেট' terms (Market brief = মার্কেট ব্রিফ). Check consistency of 'Market Segment' naming.
- `Please send the values to me by a safe channel (not in a group chat). Thank you.` → অনুমোদনের অপেক্ষায় বা ইতিমধ্যে প্রকাশিত সোশ্যাল মিডিয়া পোস্ট। : MISALIGNED: Bangla is the translation of row 2518 (social media posts); fixed to the right translation of this English sentence.
- `The original picture is never replaced. A new version is added for approval.` → আসল ছবি কখনো বদলানো হয় না। অনুমোদনের জন্য একটি নতুন সংস্করণ যোগ হয়। : 'সংস্করণ' (version) is used throughout Media Studio; a native speaker may prefer 'ভার্সন'. Left as is for consistency.
- `One per line, like: Reckon = Reckon, as in reckoning` → প্রতি লাইনে একটি, যেমন: রেকন = রেকন, যেমন হিসাব করা অর্থে : Example about pronunciation rules (Reckon = Reckon, as in reckoning) is hard to localise; check the example reads sensibly.
- `Week of {0}` → {0} থেকে শুরু সপ্তাহ : '{0} থেকে শুরু সপ্তাহ' reads a bit stiff; unsure of best phrasing without context.
- `Apply` → প্রয়োগ করুন : 'প্রয়োগ করুন' for Apply; may want 'অ্যাপ্লাই করুন' depending on context.
- `Go out on` → প্রকাশের সময় : 'Go out on' unclear label context.
- `Belongs to` → নিরাপত্তা পরীক্ষায় আটকানো হয়েছে : MISALIGNED: Bangla was a copy of the next row (safety check). Fixed to 'যার অধীনে'; please confirm what this label means in context.
- `No promises yet.` → এখনও কোনো প্রতিশ্রুতি নেই। : 'Promises' probably means answer-time commitments (SLA); unclear, left as is.
- `Passages` → অংশ : Knowledge-base text chunks; 'অংশ' may be unclear to users.
- `Snooze until` → স্নুজ করুন যতক্ষণ না : Changed to 'কখন পর্যন্ত স্নুজ'; check this label's context (may be a field label).
- `Order` → ক্রম : Unclear if sort order or customer order; left as 'ক্রম'.
- `High` → উচ্চ : Priority labels 'উচ্চ' / 'কম' are asymmetric; native speaker may prefer উচ্চ/নিম্ন or বেশি/কম.
- `Take turns` → পালাক্রমে : Changed to 'পালা করে' (round-robin assignment); confirm.
- `Something went wrong.` → কিছু একটা ভুল হয়েছে। : Added next step 'আবার চেষ্টা করুন।' that is not in the English; confirm acceptable.
- `Place look-ups` → স্থান খোঁজা : 'স্থান খোঁজা' may be better as 'লোকেশন খোঁজা' per glossary (Locations = লোকেশন); unsure.
- `Writes replies for my team to approve` → আমার দলের অনুমোদনের জন্য উত্তর লেখে : 'দল' (used throughout this range) vs glossary Team = টিম: left as 'দল' as it reads naturally; lead may choose one globally.
- `This connection needs attention. Press Test, or sign in again.` → এই কানেকশনে সমস্যা আছে। “পরীক্ষা” চাপুন, অথবা আবার সাইন ইন করুন। : Button name '“পরীক্ষা”' in quotes: confirm the real Test button label in the UI.
- `Kept (scrambled)` → রাখা হয়েছে (গোপন চিহ্ন) : 'গোপন চিহ্ন' for a hashed fingerprint: native speaker should confirm it is clear.
- `(Settings → SMTP & API → API keys), verifies its sender address in Brevo, then p` → (Settings → SMTP ও API → API keys) থেকে একটি কী তৈরি করুন, Brevo-তে পাঠানোর ঠিকানা যাচাই ক : English starts mid-sentence with '(Settings...': fragment of a longer sentence; check alignment with the previous row.
- `changed by a person` → একজন মানুষ বদলেছেন : 'changed by a person' is a tag; 'একজন মানুষ বদলেছেন' fine but confirm context.
- `To review` → যাচাই বাকি : Changed যাচাই to রিভিউ for review-queue statuses; 4090 now says 'রিভিউ তালিকা'. Confirm the product wants রিভিউ here rather than যাচাই.
- `Due date` → শেষ তারিখ : 'Due date' => 'শেষ তারিখ' could be misread; 'পরিশোধের শেষ তারিখ' may be clearer, unsure.
- `Claude reads everything only works while all your articles fit in one request, a` → "Claude সবকিছু পড়ে" ততক্ষণই কাজ করে যতক্ষণ আপনার সব আর্টিকেল একটি অনুরোধে ধরে, আর প্রতিটি : 'এমবেডিং/ভেক্টর অনুসন্ধান' are technical; native check on tone.
- `articles` → টি লেখা : 'টি লেখা' suffix for 'articles': depends on use (number prefix); ok but verify where used.
- `Paused: the assistant does not use this source. Press Resume to use it again.` → বিরতি: অ্যাসিস্ট্যান্ট এই উৎস ব্যবহার করছে না। আবার ব্যবহার করতে "চালু করুন" চাপুন। : Paused state: unsure whether the button label is 'Resume' = 'চালু করুন'
- `More than 24 hours have passed since the customer last wrote. A free reply is no` → গ্রাহক শেষ লেখার পর ২৪ ঘণ্টার বেশি সময় পার হয়েছে। এখন হোয়াটসঅ্যাপে মুক্ত উত্তর দেওয়া য : 'free reply' = ফ্রি-ফর্ম/সরাসরি উত্তর? 'মুক্ত উত্তর' is stiff but meaning unclear (free-form vs no-cost)
- `No customer-record lookups are available yet.` → গ্রাহকের রেকর্ড খোঁজার কোনো সুবিধা এখনও নেই। : 'customer-record lookups' wording 'খোঁজার সুবিধা' unclear what English means
- `On: the meaning index is still being built, so some answers still use words only` → চালু: অর্থ-সূচি এখনো তৈরি হচ্ছে, তাই কিছু উত্তর এখনো শুধু শব্দ ধরে খোঁজা হয়। : 'meaning index' = অর্থ-সূচি is a stiff coinage; unsure of preferred term (e.g. সেমান্টিক ইনডেক্স)
- `On: your knowledge is larger than the meaning index holds, so part of it is foun` → চালু: আপনার তথ্য অর্থ-সূচির ধারণক্ষমতার চেয়ে বেশি, তাই কিছু অংশ শুধু শব্দ ধরে খোঁজা হয়। : same 'অর্থ-সূচি' term; keep consistent with 4854
- `Conversations has moved: WhatsApp, Messenger, website chat and email now arrive ` → কনভারসেশন সরে গেছে: হোয়াটসঅ্যাপ, মেসেঞ্জার, ওয়েবসাইট চ্যাট ও ইমেইল এখন কনভারসেশনে আসে : English is truncated in view; check full sentence; 'কনভারসেশন সরে গেছে' reads a bit odd
- `Website chat now lives in Conversations: look and feel, allowed websites, spam r` → ওয়েবসাইট চ্যাট এখন কনভারসেশনসে: চেহারা, অনুমোদিত ওয়েবসাইট, স্প্যাম রিভিউ, মানুষ যাচাই ও  : 'মানুষ যাচাই' (human check) and 'চেহারা' (look and feel) stiff but unsure of the intended UI labels
- `TikTok account` → টিকটক অ্যাকাউন্ট : Brand X rendered as 'এক্স' here but 'X' elsewhere (4788, 4796 etc.); pick one
- `On: the assistant also finds answers by meaning, including questions written in ` → চালু: অ্যাসিস্ট্যান্ট অর্থ ধরেও উত্তর খোঁজে, বাংলিশে লেখা প্রশ্নসহ। : 'বাংলিশে' ok but check 'অর্থ ধরে' phrasing

## The 40 screens and sentences to read first

1. The AI suggests approving {0} and setting aside {1}. Leads it is unsure about stay here. → এআই {0}টি অনুমোদন এবং {1}টি আলাদা করে রাখার পরামর্শ দিচ্ছে। যেগুলো নিয়ে সে নিশ্চিত নয়, সেগুলো এখানে থাকে।
2. The content check found issues. Approve anyway? → কনটেন্ট পরীক্ষায় সমস্যা পাওয়া গেছে। তবু অনুমোদন করবেন?
3. Created and submitted. A manager approves it before anything is sent. → তৈরি ও জমা হয়েছে। কিছু পাঠানোর আগে একজন ম্যানেজার অনুমোদন দেবেন।
4. Copy it now. It is not shown again. → এখনই কপি করুন। এটি আর দেখানো হবে না।
5. Delete this form? People who signed up stay on your list. → এই ফর্ম মুছবেন? যারা সাইনআপ করেছেন তারা আপনার তালিকায় থাকবেন।
6. Send a test of this email to your own address, with sample values? Nobody else receives it → নমুনা তথ্যসহ এই ইমেইলের একটি টেস্ট কপি আপনার নিজের ঠিকানায় পাঠাবেন? আর কেউ এটি পাবেন না।
7. Retire this template? Campaigns that already use it keep working. → এই টেমপ্লেট আর ব্যবহার করবেন না? যে ক্যাম্পেইন এটি ব্যবহার করছে সেগুলো চলতে থাকবে।
8. Done. Research and scoring continue in the background; leads appear in Prospect Review. → সম্পন্ন। রিসার্চ ও স্কোরিং ব্যাকগ্রাউন্ডে চলছে; লিড প্রসপেক্ট রিভিউয়ে দেখা যাবে।
9. 24-hour window closed: send an approved template → ২৪ ঘণ্টার সময়সীমা শেষ: একটি অনুমোদিত টেমপ্লেট পাঠান
10. A meeting fits here. Draft a meeting proposal for you to approve? → এখানে মিটিং করলে ভালো হয়। আপনার অনুমোদনের জন্য মিটিংয়ের প্রস্তাবের খসড়া করবেন?
11. Agents may research, find, score and draft; launching and sending stay with a person. → এজেন্টরা রিসার্চ, খোঁজা, স্কোর দেওয়া ও খসড়া করতে পারে; চালু করা ও পাঠানো মানুষই করেন।
12. This sign-in link expired or belongs to someone else. Start again from Channels. → এই সাইন-ইন লিংকের মেয়াদ শেষ হয়ে গেছে, অথবা এটি অন্য কারও লিংক। চ্যানেল থেকে আবার শুরু করুন।
13. Calls are allowed only between {0} (Bangladesh time). → কল শুধু {0}-এর মধ্যে করা যায় (বাংলাদেশ সময়)।
14. Say how this person agreed to hear from you. → এই ব্যক্তি কীভাবে আপনার কাছ থেকে যোগাযোগ পেতে রাজি হয়েছেন তা লিখুন।
15. A test can be sent for email templates. Preview SMS and WhatsApp in the builder. → ইমেইল টেমপ্লেটের টেস্ট ইমেইল পাঠানো যায়। এসএমএস ও হোয়াটসঅ্যাপের প্রিভিউ বিল্ডারে দেখুন।
16. This is expected to cost about {0}. Start? → এতে প্রায় {0} খরচ হবে বলে ধরা হচ্ছে। শুরু করবেন?
17. Disconnect Google Drive? Your files stay in Drive, but no new pictures can be saved until  → গুগল ড্রাইভ ডিসকানেক্ট করবেন? আপনার ফাইল ড্রাইভেই থাকবে, কিন্তু আবার কানেক্ট না করা পর্যন্ত নতুন ছবি সেভ হবে না।
18. First you get a written plan, scene by scene. Nothing is paid for until you approve the pl → প্রথমে দৃশ্য ধরে ধরে একটি লিখিত পরিকল্পনা পাবেন। পরিকল্পনা অনুমোদন না করা পর্যন্ত কোনো খরচ হয় না, আর আপনার অনুমোদন ছাড়া কোথাও কিছু পোস্ট হয় না।
19. We are connecting “{0}” to our Reckon Sales Agent ({1}). Could you please arrange the foll → আমরা “{0}” আমাদের রেকন সেলস এজেন্টের ({1}) সঙ্গে কানেক্ট করছি। অনুগ্রহ করে নিচের বিষয়গুলোর ব্যবস্থা করে দিতে পারবেন?
20. Approve the plan and start making the video? → পরিকল্পনা অনুমোদন করে ভিডিও বানানো শুরু করবেন?
21. Disconnect Canva? Your designs stay in your Canva account, but you cannot edit or bring ba → ক্যানভা ডিসকানেক্ট করবেন? আপনার ডিজাইন আপনার ক্যানভা অ্যাকাউন্টেই থাকবে, কিন্তু আবার কানেক্ট না করা পর্যন্ত ছবি এডিট বা ফিরিয়ে আনা যাবে না।
22. A manager has to approve the post first. It waits in the Approval Inbox and nothing goes o → প্রথমে একজন ম্যানেজারকে পোস্টটি অনুমোদন করতে হবে। এটি অনুমোদনের ইনবক্সে অপেক্ষা করে এবং তার আগে কিছুই যায় না।
23. Sent for approval. Nothing is posted until a manager approves it. → অনুমোদনের জন্য পাঠানো হয়েছে। একজন ম্যানেজার অনুমোদন না করা পর্যন্ত কিছুই পোস্ট হবে না।
24. Do not approve this post? It will not be sent. → এই পোস্ট অনুমোদন করবেন না? এটি পাঠানো হবে না।
25. The Google Drive connection has expired. Please reconnect. → গুগল ড্রাইভের কানেকশনের মেয়াদ শেষ হয়ে গেছে। আবার কানেক্ট করুন।
26. Nothing is sent until you approve it. → আপনি অনুমোদন না দেওয়া পর্যন্ত কিছু পাঠানো হবে না।
27. The assistant will reply to customers without a person reading the reply first. You can tu → অ্যাসিস্ট্যান্ট আগে কোনো মানুষ না পড়েই গ্রাহকদের উত্তর দেবে। আপনি যেকোনো সময় এটি বন্ধ করতে পারেন।
28. Turn on automatic replies? → স্বয়ংক্রিয় উত্তর চালু করবেন?
29. Remove this channel? Its past conversations stay in Conversations. → এই চ্যানেল সরাবেন? আগের কনভারসেশন কনভারসেশনে থেকে যাবে।
30. The old embed code will stop working. Continue? → পুরনো এম্বেড কোড কাজ করা বন্ধ করবে। চালিয়ে যাবেন?
31. Only a company admin can turn this on. It replies only inside your working hours, only on  → শুধু কোম্পানির অ্যাডমিন এটি চালু করতে পারেন। এটি শুধু আপনার কাজের সময়ে উত্তর দেয়, শুধু যে ওয়েবসাইট, মেসেঞ্জার ও ইনস্টাগ্রাম ইনবক্সে "নিজে থেকে উত্তর দেয়" ঠি
32. The assistant can look up a customer's own records, for example their orders, invoices or  → অ্যাসিস্ট্যান্ট গ্রাহকের নিজের রেকর্ড, যেমন অর্ডার, ইনভয়েস বা মিটিং, দেখে তা থেকে উত্তর দিতে পারে। এটি শুধু পড়ে, কিছু বদলায় না। এটি শুধু সেই গ্রাহকের জন্য কর
33. Off (recommended): answers that use money or order details wait as a draft for a person to → বন্ধ (প্রস্তাবিত): টাকা বা অর্ডারের তথ্য থাকা উত্তর খসড়া হয়ে থাকে, একজন মানুষ অনুমোদন করলে যায়। চালু: অ্যাসিস্ট্যান্ট নিজেই পাঠায়, তবে শুধু যাচাই করা গ্রাহক
34. Approve {0} prospects? Approved leads are copied to the CRM. → {0}টি প্রসপেক্ট অনুমোদন করবেন? অনুমোদিত লিড সিআরএম-এ কপি হয়।
35. Erase the data of {0}? This cannot be undone. → {0}-এর তথ্য মুছবেন? এটি ফেরানো যাবে না।
36. Let the assistant answer customers on this WhatsApp number by itself? It starts in test mo → অ্যাসিস্ট্যান্টকে এই হোয়াটসঅ্যাপ নম্বরে গ্রাহকদের নিজে থেকে উত্তর দিতে দেবেন? এটি টেস্ট মোডে শুরু হয়, তাই টেস্ট মোড বন্ধ না করা পর্যন্ত কিছুই পাঠানো হয় না।
37. Turn off test mode? The assistant will then send its replies on WhatsApp without a person  → টেস্ট মোড বন্ধ করবেন? তখন অ্যাসিস্ট্যান্ট কোনো মানুষ আগে পড়ে না দেখেই হোয়াটসঅ্যাপে উত্তর পাঠাবে।
38. Without this, the first reply to someone you have never written to always waits for your a → এটি চালু না থাকলে, যাকে আপনি কখনো মেসেজ করেননি তাকে প্রথম উত্তর পাঠানোর আগে সবসময় আপনার অনুমোদন লাগে।
39. Only a company admin can turn this on. It replies only inside your working hours, only on  → শুধু কোম্পানির অ্যাডমিন এটি চালু করতে পারেন। এটি শুধু আপনার কাজের সময়ের মধ্যে উত্তর দেয়; শুধু সেইসব ওয়েবসাইট, মেসেঞ্জার ও ইনস্টাগ্রাম ইনবক্সে, যেগুলো আপনি "R
40. Meta charges you directly: add your own payment method in WhatsApp Manager (we cannot pay  → মেটা আপনার কাছ থেকে সরাসরি চার্জ নেয়: হোয়াটসঅ্যাপ Manager-এ নিজের পেমেন্ট মেথড যোগ করুন (আমরা এর টাকা দিতে পারি না)।

## Notes for the reviewer

- "Something went wrong." now ends with "আবার চেষ্টা করুন।" (the English has no such sentence; it was added so the user knows the next step). Confirm.
- Review-queue statuses now say রিভিউ instead of যাচাই; confirm with the product owner.
- Discovery is অনুসন্ধান in the glossary; a few DocType labels still say আবিষ্কার and need one decision.
- CI for these commits could not be read when this report was written (GitHub rate limit). Read it before deploy.

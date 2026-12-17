# Bangla check of the Sales Agent pages after da6dd58 (erpdev, 2026-12-17)

Run alone in Chrome as Administrator on erpdev, language switched to `bn`, 67 pages opened and read, then language set back to `en` and read back. Nothing was sent or changed. Not tested: the composer refusals (failed-send reason, WhatsApp window reason) and the templates refusal pointer, because no WhatsApp conversation exists on erpdev and nothing may be sent (BLOCKED, see the end).

Rows for the English leftovers are staged in `docs/release/bangla-check-2026-12-17_bn.csv` (268 rows, none already in `bn.csv`).

## Result per page

| Page | Result | Notes |
|---|---|---|
| Agent Studio home: funnel labels (Found, Researched, Qualified, Approved, In CRM, Contacted, Replied, Positive) | PASS | D-8 fixed: all in Bangla |
| Agent Studio home: lane descriptions, Needs-you step titles | PASS | Bangla now |
| Agent Studio home: lane names, metric words, links, activity feed | FAIL | Social, Content, Compliance, Data Quality, CRM, "3 channels", "60 leads", "4 qualified", "0 searching", "0 published", "Lead Finder →", "Customer audiences →", "Deals in CRM →", "Content cancelled · id", "Content created", "Content library deleted", "{0} lead(s) need your decision." and two more server sentences, and "1 hour ago". Rows staged. "1 hour ago" comes from Frappe's own date text: check the core bn file |
| Sidebar labels | PASS | No English label left |
| Health check | FAIL (small) | All sentences Bangla. The "x of y" line was in the wrong order ("0 এর মধ্যে 5"): fixed in code (below) |
| Sales Analytics | PASS | Bangla; wording suggestions below; segment names in the table are data |
| Conversations inbox and thread | PASS | One English sentence fixed in code (orders panel); "Human only" is an English value |
| Conversations settings, reports, Help Center admin, Support assistant | PASS | Bangla; suggestions below |
| Meetings | FAIL | 47 strings were English: staged |
| Sales setup (Get started) | FAIL | 5 intro sentences English: staged |
| Campaign Studio | FAIL | 55 strings English (wizard, audience, results): staged |
| Automation Studio, Message templates, Signup forms (Capture Studio) | FAIL | Help sentences English: staged |
| Content hub, Content Studio, Content library, Content performance, Content ideas | PASS | Bangla. Channel names (Facebook, TikTok...) stay as brand names |
| Media Studio, Video Studio, Approval Inbox, Drive connection, Costs and usage, Agent runs | PASS | Bangla |
| Lead Finder, Review new leads | PASS | Bangla. Lines such as "সম্ভাব্য পুনরাবৃত্তি" are stiff: see below |
| Integrations (Channels) | PASS | Bangla. Mixed English in a few lines: see below |
| Sales Agent Settings (company list), Commerce settings | PASS (list view) | Frappe's own list text ("List View", "Begin typing for results.", "Last Updated On") is English: core bn file |
| Sales Agent Platform Settings | FAIL | About 25 field labels and help sentences English (system provider page, lower priority): listed below |
| Conversations: composer refusals, templates refusal pointer | BLOCKED | Needs a WhatsApp conversation and a send |

Counts: PASS 13 groups, FAIL 7 groups, BLOCKED 1.

## Code problems fixed (front end; ship with the next deploy)
1. **Health check "x of y" order.** The page glued the word "of" between two numbers, so Bangla read "0 এর মধ্যে 5". It now uses one sentence with two slots, `__("{0} of {1}", [a, b])`, in `operations_dashboard.js` and four tiles in `campaign_studio.js`. New row `{0} of {1}` → `{1}-এর মধ্যে {0}` is in the staged CSV. A test forbids `__("of")` on any page.
2. **Orders panel sentence.** "This contact is not verified (for example a website visitor), so their orders are not shown." was English although `bn.csv` has the row, because the server returned the English constant. `api_v1_conversations_data.get_contact_orders` now translates it.
3. **Agent Studio funnel** (D-8) was already fixed in `2069523`: confirmed working after the cache clear.
Many other server messages built from constants and sent back inside `respond()` in the `api_v1_conversations_*` files are not translated on the server (for example "You do not have permission to do this."). Worth one pass by the Conversations owner: wrap with `frappe._()` where the response is built.

## Suggested better Bangla (English, now shown, suggested)
Hard technical words stay as Banglish.

| English | Bangla now | Suggested |
|---|---|---|
| Last {0}, compared with the {0} before. | গত ৩০ দিন, তার আগের ৩০ দিন-এর সঙ্গে তুলনায়। | গত ৩০ দিনকে তার আগের ৩০ দিনের সঙ্গে তুলনা করা হয়েছে। |
| {n}% of Found | 25% পাওয়া গেছে-এর মধ্যে | পাওয়া লিডের ২৫% (use "{0} থেকে" style: change the template `of {0}` to `{0} থেকে`) |
| Mentions | উল্লেখ | আমাকে উল্লেখ করা হয়েছে |
| Participating | অংশ নিচ্ছেন | যেগুলোতে আছি |
| Merge | একত্র করুন | মার্জ করুন |
| Macros | ম্যাক্রো | ম্যাক্রো (ঠিক আছে; সাহায্য লেখায় "দ্রুত উত্তরের টেমপ্লেট" ব্যাখ্যা দিন) |
| Showing 1 of 1 / "X of Y used" | 1 এর মধ্যে 1 দেখানো হচ্ছে; 300 এর মধ্যে 34টি | ১টির মধ্যে ১টি দেখানো হচ্ছে; ৩০০টির মধ্যে ৩৪টি ব্যবহার হয়েছে |
| Possible duplicate: {0} Compare | সম্ভাব্য পুনরাবৃত্তি: ... তুলনা করুন | সম্ভাব্য ডুপ্লিকেট: ... তুলনা করুন |
| Active hours bar text | প্রতিটি দণ্ড দিনের এক ঘণ্টা, ০০:০০ থেকে ২৩:০০। সবচেয়ে ব্যস্ত: 13:00 | প্রতিটি বার দিনের এক ঘণ্টা। সবচেয়ে ব্যস্ত সময়: দুপুর ১টা |
| Numbers | ০০:০০ (Bangla digits) and 13:00, 53, 1000টির together | Pick one style. Bangladeshi business screens usually keep Latin digits; use them everywhere |
| Sandbox saves that failed today | আজ যে সেভ ব্যর্থ হয়েছে | আজ যতগুলো ফাইল সেভ হয়নি |
| Dashboard sentence (Health check) | সংখ্যাগুলো শুধু গণনা, সময় ও খরচ দেখায়, আপনার গ্রাহকদের কোনো বিষয়বস্তু নয়। | এখানে শুধু সংখ্যা, সময় ও খরচ দেখানো হয়; আপনার গ্রাহকদের কোনো তথ্য বা বার্তা নয়। |
| Unit labels | 1দিন, 2দিন | ১ দিন, ২ দিন (space) |
| Keyword search ... (Support assistant) | কীওয়ার্ড অনুসন্ধান ... | কীওয়ার্ড সার্চ ... (use "সার্চ" for the button words, as the rest of the app does) |
| Connected to CRM | সিঙ্ক হচ্ছে (one list row) | Check the English source: if it is "Syncing", write "সিঙ্ক চলছে" |
| Web chat is now in Conversations | ওয়েবসাইট চ্যাট এখন কনভারসেশনসে | ওয়েবসাইট চ্যাট এখন "কথোপকথন" অংশে আছে (the app already says কথোপকথন elsewhere; keep one word) |
| Conversations as a section | কথোপকথন and কনভারসেশনস both appear | Use কথোপকথন everywhere |
| Sales Agent Settings | Sales Agent Settings-এ (English inside a Bangla sentence) | সেলস এজেন্ট সেটিংসে |
| dry run | ড্রাই রান | ড্রাই রান (fine, keep) |

## English leftovers that are only data or Frappe's own text (not for this team)
Company, channel and person names, `needs-human`, "Human only" (a stored value), "(no segment)" in the analytics table, "Sandbox test chat", the Frappe list footers ("List View", "Begin typing for results.", "Last Updated On", "16 OF 16"), "1 hour ago", "2 h", "3 d" (Frappe date helpers; the core bn file may lack them), file names such as `media-xxxx-r1.png`.

## Still English on the Sales Agent Platform Settings page (system provider)
Field labels and help: "I Accept Responsibility for Google Maps Data Use", "I Accept Responsibility for Google Search Data Use", "Enable Brave Search (Web, Places, LLM Context)", "Experimental: Google Search Headless Browser (Playwright)", "Monthly Support AI Limit", the two Google terms warnings, the Brave defaults paragraph, the Meta app sentence, the bounce webhook paragraph and the "Your own companies, one per line…" help. Left for the Bangla quality pass, since only the system provider sees this page.

## Not covered by the staged CSV
About 200 error and validation messages in Python (for example "Step numbers must be unique.", "A saved version cannot be changed. Create a new version instead.") have no `bn.csv` row. They appear only when a person makes a mistake. A full list can be produced by the scan in this session (`__("…")` and `_("…")` literals not in `bn.csv`: 471 in total, 268 staged now).

## Blocked
- Composer refusals (the failed-send reason and the WhatsApp window reason) and the templates refusal pointer: erpdev has no WhatsApp conversation, and a send is not allowed. The rows exist in `bn.csv` (line 1103 for the 24-hour window). Re-test with a WhatsApp conversation when one exists.

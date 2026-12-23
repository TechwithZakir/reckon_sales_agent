# Social Content: bugs found during the manual pass

Site: erpdev.reckon.tech (sandbox). Pages: Content Hub, Calendar, Post Composer, Library, Ideas, Performance, and the Content DocTypes.

| ID | Page | Steps | Expected | Actual | Severity | Status |
|---|---|---|---|---|---|---|
| SC-1 | Content Library | Type "Picture", "Dec" or "Dec 17" in Search and press Enter | Cards named "Picture from Dec 17" are found | "Nothing matches." The card name is made in the browser from the created date; the server searches only the file name and campaign | Medium | Not fixed. Needs a decision: search the same label on the server, or filter in the browser |
| SC-2 | Content Library | Open the page; look at thumbnails and the browser console | Every approved item shows a preview | Console shows four `500` answers from `api_v1_media.asset_file` (assets with revision 1 and 2); the video card is a plain grey box | Medium | Not fixed (media/Drive backend, not this chapter) |
| SC-3 | Desk lists and forms of Content Item, Idea, ... | Open `/desk/sales-agent/content-item` | The Sales Agent sidebar keeps its current item | "Home" is highlighted in the sidebar | Low | Not fixed (sidebar is lead-owned) |
| SC-4 | Post Composer | Open a new post | "Go out on" box looks like normal input | The box is shaded grey and its placeholder `2026-12-20 09:00` is pale grey (very dark in the dark theme), so the box looks switched off | Low | Not fixed |
| SC-5 | Post Composer | Look at the channel buttons | Each button has a logo or no gap | A blank gap on the left of each round channel button (icon missing) | Low | Not fixed |
| SC-8 | Content Performance | Add a results file with `captured_at` 2026-12-20 10:00 and `posted_at` 2026-12-19 10:00 | The record shows the same times | The Content Metric shows "Numbers taken at 20-12-2026 04:00:00" and "Posted at 19-12-2026 04:00:00" (Asia/Dhaka), six hours earlier, so the page says the numbers are "3 hours old" when the file said 10:00 | Low | Not fixed (time zone handling in the results file; needs a developer) |
| SC-6 | Content Calendar | Press **+** on today | A sensible time later today | Composer opens with today 09:00 and the warning "That time has already passed." at once | Low | Not fixed |
| SC-7 | All content pages | Scroll the Hub at 1440x900 | Nothing hides text | The floating "Conversations" button covers the left of the lowest rows (for example the name of the fourth channel in Your channels) | Low | **Fixed** 2026-12-23: the floating button is gone (`sales_dock.js`) |

No JavaScript errors were seen on any page (apart from the SC-2 `500` answers). Phone width (390 px) shows no sideways scrolling on the Hub, Composer or Calendar.

## Not tested, and why
- All AI actions (Give me this week's plan, Write it for me, Start from a web page, Suggest hashtags, Check tone and facts, Give me new ideas, Ask for picture/slides/video): they spend AI allowance or money.
- Send for approval, Approve, Schedule it, Post it now: forbidden by the program rules (they could publish).
- The exact left-menu names (only the shortcut buttons at the top of each page were used to move between pages).
- Calendar drag-and-move and the Move button, Library Copy/Delete, a results file with several rows or with mistakes.

## Records created (nothing was deleted; owner to clean up)
- Content Item `68b21m2h1c` "MAN-social-content Winter offer" (Draft, Facebook variant has words; LinkedIn is empty)
- Content Idea `7uegnbsb4s` "MAN-social-content Idea: customer story" (left in status New)
- Test data added for the light-theme retake (all Draft or sample; nothing sent, scheduled or published):
  - Content Item `vm7k041glk` "MAN-social-content Packaging tips" (Facebook, go out on 2026-12-22 10:00, Draft)
  - Content Item `vp2sq5gmfs` "MAN-social-content Customer story" (LinkedIn, 2026-12-23 09:30, Draft)
  - Content Item `vrvfjdcoij` "MAN-social-content New year offer" (Facebook and Instagram, 2026-12-28 18:00, Draft; Instagram has no words)
  - Content Template `08pacm8nfd` "MAN-social-content Weekly offer caption"
  - Content Hashtag Set `0pvidmpd8u` "MAN-social-content Packaging tags"
  - Content Metric `cm-e9f3c79c0a6ce06a24ece4451b033d` (one results row for the Packaging tips Facebook variant `vm7o7un67v`, added from a small CSV with Add results from a file)
  - Content Variant rows that belong to the three items above (made by the Composer)

## Light theme retake

All screenshots in `images/social-content/` were retaken in the light theme (page background rgb 244,243,251) with the signed-in user's name and email in the sidebar footer hidden. No new contrast bugs found. What looked different from the dark theme: the library video card is a plain light-grey box (SC-2 still applies), the grey "Go out on" box and the blank gap in the channel buttons (SC-4, SC-5) are still there, and the floating **Conversations** button still covers the lower left of the page (SC-7). Test data was added so the calendar, performance page, template, hashtag and metric screens show rows (listed above). The idea `7uegnbsb4s` now sits on the New tab (it was moved back after the test).

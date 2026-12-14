# Save to Reckon: a guide for managers

For the admin or manager of a company that wants its team to save businesses from Chrome into Reckon Sales Agent.
Page: **Sales Agent > Connect and settings > Chrome extension** (`/desk/lead-capture-tokens`). Technical contract: `leadcapture-api.md`.
Privacy statement for the extension: `/lead-capture-privacy` (a **draft** until our lawyers have reviewed it).

## 1. Switch it on
1. Open the Chrome extension page and turn on **Allow the Chrome extension for this company**. Only an admin or manager can.
   (It is the setting `leadcapture_enabled` in Sales Agent Settings; it is off until you do this.)
2. While it is off nobody can make a connection, and extensions already connected do nothing.
3. Every business saved this way counts as **one result** in your plan's monthly discovery allowance. A business that is already
   in your list is not saved twice and does not count.
4. Optional: if you want the extension to find the exact place on Google Maps, save **your own Google Places key** in Sales Agent
   Settings (Save to Reckon). It is billed to your own Google account. Without it people can still save a business by typing it in.

## 2. Connect a computer
1. Press **Create connection**, type a name (for example "Rahim's laptop").
2. Copy the **secret code**. It is shown **once**. Close the page and it cannot be shown again; make a new connection if you lose it.
3. Paste the code and the **site address** shown on the page into the extension, then press Connect.
4. A connection stops working after 90 days. Each person may hold up to 10 active ones.

Installing the extension: see `extension/README.md` (it is shared privately, not listed in Chrome Web Store search).

## 3. Look after connections
* The table shows name, owner, created, last used, end date and what each can do. Tick **Show everyone's in this company** to see
  the whole team (managers only). Everyone else sees their own.
* **Switch off** stops one connection at once. **Switch off all my connections** (or everyone's, for a manager) stops them all.
* Connections end automatically when the person is disabled, loses their Sales Agent role or leaves the company.
* The extension is cut off by itself, and managers get an activity line, if one connection suddenly makes far more calls than a person can.

## 4. Usage today
Managers see this hour's and today's counts for the company against the limits (businesses saved, place look-ups, all calls) and the plan allowance.
If a limit is hit the extension waits and tries again; nothing is lost.

## 5. What people save, and what you still control
* Saved businesses arrive in **Prospect Review as Pending**: a person approves each one before anything can be sent to it.
* A business on your do-not-contact list is saved flagged and can never be contacted from it.
* The extension reads only the address and title of the tab someone presses Save on, and what they type.

## 6. Still open (be aware)
Counsel's review of Google's terms for this feature, and the other open legal questions in `chrome-extension.md` section 4, are **not
finished**. The page says so. Until then, use it for businesses your team would look up by hand anyway, never for bulk copying.

## 7. If something goes wrong
| What people see | What to do |
|---|---|
| "Ask your admin to turn on Save to Reckon" | Turn the switch on (section 1) |
| "Connect again" | The connection ended or was switched off: make a new one |
| "You are saving too fast" | Wait a few minutes |
| Plan allowance used up | Ask your system provider for a larger plan |

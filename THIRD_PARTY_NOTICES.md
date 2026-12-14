# Third-party notices

This file carries the attribution and licence notices that third-party material in this repository requires. Each entry
corresponds to a record in `THIRD_PARTY_SOURCE_REGISTER.md`.

**Nothing has been ported from Chatwoot at Step 0; its notice is in place before the first ported file (see
`docs/conversation-agent/SOURCES.md`).** Runtime dependencies installed through package managers (for example `anthropic`) keep their own licences and
are not reproduced here.

## Notice template

```
### <name> (<SPDX licence id>)

Source: <repository URL> at commit <SHA>
Used in: <paths in this repository>
Modified: yes/no, summary
Copyright: <holder and year, exactly as upstream states>

<the licence text or notice the licence requires, verbatim>
```

## Notices

### Chatwoot (MIT Expat)

Source: https://github.com/chatwoot/chatwoot at commit f2f360b04947dfc5005644cadec5d7f674633f52 (files outside the enterprise/ directory only)
Used in: see docs/conversation-agent/SOURCES.md section 5 (each file carries a header comment naming its upstream file)
Modified: yes (ported from Ruby/Vue to Python/Frappe and plain JavaScript and adapted; see SOURCES.md)
Copyright: Copyright (c) 2017-2026 Chatwoot Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.

Chatwoot is a trademark of Chatwoot Inc. No trademark licence is granted or implied; this product is not affiliated with or endorsed by Chatwoot Inc.

## Social Content Agent

The channel adapters in `providers/social/` call the official Facebook, Instagram, LinkedIn, X, TikTok and YouTube APIs over HTTPS and contain no vendor code. No third-party source was copied for the content studio. Each vendor's platform terms apply to the owner's app registration (see `docs/content-agent/channels.md`).

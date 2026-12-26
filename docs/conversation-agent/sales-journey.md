# Sales journey (from first message to close)

Entry points: `conversations/assistant/journey.py` (`context`, `after_reply`; neither raises).

| File | Holds |
| --- | --- |
| `journey_rules.py` | Pure rules: buying evidence, accepted demo time, next stage, history and next step |
| `journey_records.py` | Read-only lookups, always filtered by Company; who a CRM lead may be shown to |
| `deal_mover.py` | Background job (`short` queue) queued by `after_reply` |

## What happens automatically
- A CRM lead is opened, or an older one linked when the channel proved the phone or email.
- A first-stage deal is opened on a demo, quotation, discount or buying request.
- Demo times are proposed (the invitation stays a draft). An offered time the customer clearly accepts is booked.
- One open follow-up task of each kind (only when "Create CRM tasks" is on).

## What waits for a person
- Every later deal stage (a pending change in the CRM approvals list).
- Discounts, confirming an order, Won and Lost.
- A chat contact whose typed details match an existing lead (a ToDo asks someone to check).

Nothing is sent. Opted-out, blocked and "Human only" conversations are left alone. Complaints and refund requests with no
buying evidence open no lead.

## Stages
`customer`: the person's lead has a won deal. `in_deal`: an open deal or a demo proposed, booked or held. Else `new`.
The history holds dates, channels and stage names only: no names, contact details, amounts, notes or message text.

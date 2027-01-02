# CRM readiness on "All leads and contacts"

Each lead shows how many campaigns it is in, messages sent, opened, clicked and replied, a CRM score (0 to 100) and a
suggestion. Code: `campaigns/readiness.py` (pure rules), `campaigns/readiness_service.py`, `api_v1_readiness.py`.

## Score
`engagement + 30% of the fit score`, capped at 100. Engagement: opened 5 (10 when more than one message), clicked 30
(40), answered 50 (65 when interested), bounced -15. A "not interested" answer caps the score at 10. Do not contact is 0.

## Suggestion
| Suggestion | When |
|---|---|
| Do not contact | the person's flag, a suppression entry, unsubscribe or complaint (also typed into the Inbox) |
| Already in CRM | has a CRM lead |
| Set aside | rejected or merged |
| Ready for CRM | answered (and not "not interested"), or clicked with a score of 50 or more |
| Follow up | clicked, or opened with a fit score of 60 or more |
| Not yet | everything else |

Opens are weak: mail apps load images in advance and scanners open messages, so opens alone never make "Ready".

## When the numbers update
Hourly, and when someone opens the page (at most once a minute per Company). Sending is not touched. A message a person
writes in the Inbox after a campaign counts as a reply.

## Move to CRM
A person selects rows and chooses Actions > Move to CRM. Each is re-checked, then goes through `crm_sync.sync_to_crm`,
which links an existing CRM lead instead of making a second one. Never automatic.

## Possible duplicates
Menu > Show possible duplicates lists records with the same email, phone number or name. It changes nothing.

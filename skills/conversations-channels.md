# Conversations: channels and the website widget (CA3)

Recipes for working on `conversations/channels/*` and `conversations/widget/*`.

- **A new channel** = one adapter file in `conversations/channels/` that implements the `ChannelAdapter` protocol
  (`verify_inbound`, `parse_inbound`, `send`, `health`, `can_reply`) and registers in `channels/base.py`. Inbound always ends
  in `conversations.intake.receive_message`. Provider calls live in `providers/`. Keep the adapter importable without Frappe
  (import frappe lazily) so the unit tests run in the plain venv.
- **A guest endpoint** goes in `api_v1_conversations_public.py`: `allow_guest=True, methods=["POST"]`, `@rate_limit`, body
  `text/plain` JSON, answer through `_reply`. The logic lives in `widget/service.py` against the `Store` protocol, so it is tested
  with `tests/conv_widget_fakes.py`. Resolve the Company from the signed session, never from the body.
- **Never**: put the token in a URL, header or cookie; render server or visitor text with `innerHTML`; store customer media
  anywhere but Drive; log a token or message body.
- **A test for a widget rule** uses `World` (two Companies, a recording intake, a fake clock). Always add a cross-Company case.
- Lessons: the Frappe cache API and www header setting could not be checked on the build machine; confirm on a bench.

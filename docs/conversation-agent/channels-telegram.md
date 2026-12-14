# Telegram: how to finish the stub

`conversations/channels/telegram.py` is a stub (decision D8). Every method raises `ChannelNotAvailable`, and Chat and
channels shows "Telegram is coming soon". To build it:

1. **Bot.** The Company creates a bot with BotFather and pastes the token into Integrations. Store it encrypted
   (Password field); never log it or return it.
2. **Webhook.** Call `setWebhook` with `url=https://<site>/api/method/…telegram_webhook` and a random `secret_token`.
   Telegram sends it back in the `X-Telegram-Bot-Api-Secret-Token` header on every update. In `verify_inbound` compare that
   header with `hmac.compare_digest`; reject anything else with the same "denied" answer.
3. **Parse.** Take `message.chat.id` as the thread, `message.from` as the sender, `message.message_id` + chat id as the
   external id (qualify it with the inbox). Ignore updates that are not text or a supported file. End in
   `conversations.intake.receive_message`.
4. **Send.** `sendMessage` with `chat_id`. On HTTP 429 read `parameters.retry_after` and return it as the `SendResult`
   retry delay; do not retry sooner. Map 403 (blocked by the user) to a permanent failure.
5. **Reply window.** None; `can_reply` is always open.
6. Put the HTTP call inside `providers/channels.py` (provider code lives there), add tests with a fake transport, turn
   `ready` on in `CHANNEL_CATALOG` and remove the "coming soon" text.

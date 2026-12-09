# ADR-005: Provider adapter and model registry (extend providers/llm.py, factory.py, usage.py)

- Status: Proposed (Phase 0, awaiting owner approval)
- Date: 2026-12-09
- Review date: 2027-03-09

## Context

What exists:

- `providers/llm.py`: `LLMProvider` protocol with `complete_json`, `ClaudeProvider`, `OpenAICompatibleProvider`,
  plain-language errors, account pause on provider billing/key failures.
- `providers/factory.py`: pure `choose_ai(platform, company)` and `get_llm(company)`: platform default, optional
  Company override gated by vendor switches (`allow_company_ai_override`, `allow_company_ai_endpoints`), HTTPS and
  SSRF checks on tenant endpoints, per-scope pause.
- `usage.py`: monthly call quotas per Company (`Sales Usage Ledger`); `providers/router.py`: per-family monthly
  request caps for lead search, with silent fallback.
- A single model string per provider (`constants.DEFAULT_AI_MODEL`).

Missing: capability and price metadata, task routing, retention and residency metadata, tenant allowlists, image,
video, TTS and STT adapters, cost (money, tokens, seconds), estimate/reserve/reconcile, logged fallback. The
`reserve` check-then-insert is also not atomic.

## Decision

Extend the existing modules; do not introduce a parallel stack.

1. **Adapter interface.** Generalise `LLMProvider` into capability interfaces (text/JSON, image, video, TTS, STT,
   embeddings) in `providers/`. Each adapter wraps one vendor SDK; SDK imports occur only inside adapters.
   `ClaudeProvider` and `OpenAICompatibleProvider` stay and are the reference implementations.
2. **Model registry.** A Frappe DocType (vendor-managed) with: provider, model ID, display name, capabilities,
   input/output modalities, context limit, structured-output support, availability, region, effective-dated
   pricing, data retention policy, tenant allowlist and default task mapping. `choose_ai` reads it; existing
   settings fields keep working as the default and override path (backward compatible).
3. **Routing.** A pure routing function (like `choose_ai`) selects by task, quality, language, latency, budget,
   data classification, tenant restrictions and availability. Fallback is explicit, logged to the activity log
   with the reason, and never moves customer data to a provider with materially different retention or residency
   without an allowlist entry. The silent fallback in `router._first_working` is changed to log.
4. **Usage and cost.** Extend `usage.py`: `estimate` before an expensive task, `reserve` against the Company's
   budget with an atomic update, `reconcile` with actual provider usage; record units (tokens, images, seconds,
   characters, requests) and money in a usage record (Media Generation Usage for media; the existing ledger for
   quotas). Provider response metadata is stored without secrets or signed URLs.
5. **Credentials.** Stay in Password fields at Company or platform level as today; adapters receive them from the
   factory, never from graph state.
6. **Verification before use.** Each provider's access, region, rights, pricing and retention are verified and
   recorded in the registry before it is enabled (blueprint 6.1).

## Alternatives

- Adopt a gateway library (LiteLLM, LangChain model abstraction). Rejected for now: another dependency with its
  own licensing and behaviour; the existing protocol is small and tested. Can be wrapped as an adapter later.
- Per-feature direct SDK calls. Rejected: provider lock-in and no cost control.

## Consequences

- Positive: one place to add providers, cost control before spend, auditable fallback.
- Negative: registry data must be maintained (prices change); schema work before Phase 3.
- Security: tenant endpoint rules (HTTPS, public address) apply to every adapter that accepts a tenant URL.
- Migration: existing Company settings continue to resolve through `choose_ai`; registry seeds from current
  defaults. Atomic `reserve` replaces the current check-then-insert.

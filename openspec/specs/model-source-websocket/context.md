# Native Responses WebSocket for model sources

The contract is [spec.md](spec.md). This capability serves Responses WebSocket clients for OpenAI-compatible sources in one of two ways. It forwards native JSON WebSocket traffic to a source that explicitly opted in. Any other streaming Responses source is bridged: the client keeps its WebSocket and codex-lb sends one HTTP/SSE request per turn. SSE streaming alone does not imply native WebSocket compatibility; the native flag only selects how codex-lb reaches the source.

## Configuration and example

In **Settings → Advanced → Models → Model sources**, enable **Responses WebSocket** together with **Responses** and model **Streaming**. The management API field is `supportsResponsesWebsocket`; omission on PATCH preserves the value. Setting it true while Responses is false is rejected. Selecting WebSocket in the dashboard also enables the dependencies; disabling either dependency clears the checkbox.

A source with base URL `https://provider.example/custom/v1` and public alias `team/model` pointing to `provider-model` connects to `wss://provider.example/custom/v1/responses`. Only that source's API key is sent upstream. Both `/v1/responses` and `/backend-api/codex/responses` support explicit trailing slashes.

```json
{"type":"response.create","model":"team/model","input":"Hello"}
```

A follow-up includes its `previous_response_id` and tool output or new input. The proxy keeps one upstream connection, one active turn and at most one waiting turn. The waiting turn has no quota reservation and spends its request budget while queued.

## Supported profile and failures

The supported subset is sequential `response.create`, JSON response events and `generate:false` warmup. Named `stream_id`, steering, application `response.cancel`, binary messages and background responses are rejected. Closing the downstream connection cancels the active session. Payload size, upstream buffering, idle time, sends and per-turn lifetime are bounded using existing proxy settings and the source timeout. Socket count uses the existing proxy WebSocket bulkhead.

The source capability defaults false. Opt in only after testing the provider's actual WebSocket endpoint, warmup and tool continuation. A provider that accepts HTTP Responses but has no native WebSocket endpoint stays HTTP-only upstream; its WebSocket clients are bridged (see below). The local test fixture does not certify a third-party provider or a particular Codex release.

A reconnect preserves source ownership, not the contents of the former upstream connection. Provider-local response state may be unavailable on the new connection. The proxy returns a failure without removing the anchor or replaying the request against another source. The client can explicitly start over with full context. Switching public model, source, upstream alias or credentials requires reconnect.

A recognized missing previous response keeps the existing recovery classifier: `previous_response_not_found` on the Codex-native route and `stream_incomplete` on the public route. The message is sanitized; provider details and the missing ID are withheld. Ordinary initial payload validation errors keep the socket available for a corrected create, including errors found only after handing input to subscription validation. The backend binds after preparation succeeds. For example, an unsupported subscription image file reference can be corrected by sending a valid source create on the same socket.

Shared preparation uses the established WebSocket domain-error formatter. A revoked key retains `authentication_error`, model/reasoning policy rejection retains `permission_error`, and exhausted source quota retains `rate_limit_error`. Supplied parameters survive; for example, a forbidden effort still identifies `reasoning.effort`. This applies before backend selection, including subscription-only requests, and after source socket reuse. Upstream provider failures continue through their separate redaction path.

Security requirements inherited through parent tasks, session IDs, turn state or previous responses are resolved before selecting a source, including references introduced by source overrides. Lookup failure stops routing. During a subscription transport outage, the source handshake exemption checks effective model policy; an unrelated source cannot exempt a key forced to a subscription model.

An explicit turn-state header with a subscription owner under the same API key keeps that ownership, even without `previous_response_id`. Conflicting or unavailable owner lookup stops dispatch. A synthesized turn-state placeholder returned by an earlier source connection can reconnect when it has no subscription owner. Source overrides that introduce a subscription-owned previous response also require a reconnect instead of crossing backends.

HTTP and WebSocket share source revision hashes and the ownership store. Output references are published before events reach the client. Failover is limited to a portable initial request with a proved pre-send connection/handshake failure, up to five sources. A send failure is never replayed automatically.

### Delayed pongs during generation

Some sequential providers defer reading WebSocket control frames while streaming a response. Source connections keep sending transport pings but set no independent pong deadline. These keepalive probes do not allocate acknowledgment futures, keeping bookkeeping bounded even when a provider completes many turns without ever sending a pong. The connection owns and cancels the keepalive task; delayed pongs are harmless. The first-frame, stream-idle, total-turn and downstream-idle budgets still close stalled or unused sessions according to [spec.md](spec.md). This avoids cutting off an otherwise progressing response solely because the provider has not yet read its ping. For example, a generation can stream for 60 seconds and complete normally even if its first pong arrives only after completion.

On October 2, 2026, CLIProxyAPI disconnects clustered around 42–44 seconds after connection, consistent with the previous 20-second ping interval plus 20-second pong timeout and close handling. Provider logs reported broken pipes while writing events. These observations support the heartbeat explanation but do not prove the cause of every production disconnect; the public error groups several connection failures together. Local route tests reproduce the delayed-pong failure with a finite timeout and exercise progress, continuation, silent-source deadlines and real peer closure without relaxing replay or ownership rules.

The fix needs an application rollout to take effect on new source connections; no source configuration or database migration is needed. Compare truncation and timeout logs after rollout. Real peer disconnects still fail the active turn and do not trigger automatic replay. This change adds no new close-code diagnostic fields.

Selection may lose an admission slot while effective policy is being read. A portable initial request then tries another eligible source, with at most five candidates and no extension of the original deadline. The replacement's capability, controls and ownership are checked before quota acquisition. A bound socket or owned continuation does not move sources after losing admission.

## Accounting and operations

Each generation owns admission and quota settlement independently of the reusable socket. Success uses provider usage; a limited key with missing usage uses the existing estimate. Warmup uses input accounting with zero estimated output. Failure and truncated responses release their reservation. A disconnect after content uses the existing cancellation estimate. Estimated values are not presented as observed usage in logs.

If disconnect or a send timeout races a terminal event, an observed failure still releases quota and a successful terminal handed to the transport keeps successful settlement. The session closes without sending a contradictory second error. A terminal waiting for ownership publication or the downstream write lock has not been delivered. For example, a successful `generate:false` warmup without usage still settles estimated input when the client closes during the terminal send.

Reported usage in a withheld terminal does not turn pre-content cancellation into delivery. If the client disconnects before any content has been handed to its transport, native settlement releases the reservation even when that terminal carried usage. Previously delivered content retains the existing cancellation accounting policy.

Responses turns use `http_responses_stream_request_budget_seconds` through the same budget helper as subscription WebSockets. The selected source's own timeout can shorten that deadline. The generic proxy request budget, including dashboard overrides, is the fallback only when the stream-specific setting is absent. Connect and downstream idle timeouts retain dashboard overrides. For example, with a generic budget of 60 seconds, stream budget of 7200 seconds and source timeout of 3600 seconds, an active turn is not cut off at 60 seconds. A shorter stream budget still expires the turn.

Retry preparation spends the original request budget and keeps the earliest source timeout already applied to the generation, including when a replacement source allows more time. A timeout closes the source connection before returning its inference slot. Session lifecycle ownership starts before initial policy and source lookup. A separate observer handles disconnect, expired drain and active deadlines even when acquisition, ownership publication or settlement defers cancellation. Session teardown closes both transports before waiting for persistence, waits at most the existing cleanup budget or remaining drain deadline, and leaves unfinished work in the service's tracked cleanup set. Database recovery can therefore complete the original settlement without keeping the socket or ASGI scope alive. For example, if quota acquisition commits after timeout, tracked cleanup releases that reservation once without contacting the provider.

While initial lookup runs, one reader preserves raw input and receipt times in a buffer bounded to 16 frames and 16 MiB. A subscription handoff receives those frames in order without source normalization; excess read-ahead closes the socket with a best-effort queue error. After selecting a source, only one waiting create is admitted behind the active turn. Receipt time, including time spent in preparation, counts against each waiting request's budget.

The first source create and reused source messages share a 128-MiB limit on the original UTF-8 JSON text, the same as the default websocket ingress budget. Codex resends the whole conversation in a create after a reconnect, so a long session with screenshots passed the former 16-MiB limit and every later turn failed with `Expected a bounded JSON text object`. Frames from the provider keep the 16-MiB limit. With the default ingress budget, a message over 128 MiB is closed by Uvicorn with `1009` before the application can reply or log it. Whitespace and JSON escapes count toward the limit; reserializing the parsed object would lose that information. A rejected first create holds no admission or quota and leaves the socket available for corrected input. Subscription-bound messages retain their existing larger ingress allowance. For example, adding whitespace past 128 MiB to a source create produces `invalid_request_error` even when its parsed body is small.

An active reservation heartbeat retries after a transient database error. This matters for explicitly configured long generations: a single failed touch must not let the stale-reservation reaper reclaim a live reservation. Each touch uses its own background session; cancellation still stops and awaits the heartbeat.

Request logs identify `transport=websocket`, `upstream_transport=openai_compatible_websocket` (native) or `openai_compatible_http` (bridged), public model and source identity; no subscription account or OAuth state is created. A failed source handshake does not update the subscription WebSocket failure marker. Global HTTP transport still rejects ordinary handshakes with 426. Drain rejects new turns and closes idle/expired sessions while finalizing admitted work.

Upgrade all replicas and apply the additive migration before enabling the native flag. Keep it false during a mixed-version rollout. Existing connections cannot migrate between HA replicas. Test the intended provider and client in staging, then enable the source and regenerate the client installer. Disabling the native flag stops new native upstream WebSocket sessions only: a streaming source without it is then bridged over HTTP/SSE, and its clients keep WebSocket. To refuse new client WebSocket handshakes, set the global upstream stream transport to `http`. Previously admitted work completes cleanup either way. Production deployment is separate from this change.

Discovery is conservative about streaming: all enabled, permitted Responses candidates for a public model must stream, natively over WebSocket or through the HTTP/SSE bridge, before `prefer_websockets` becomes true. For source-only keys, installer WS support additionally requires a nonempty, entirely streaming model set and global policy permitting it. Other key classes retain their installer policy. The installer flag is frozen when exported; rerunning an old script refreshes the catalog only. For mixed/unrestricted keys, a non-streaming source model still fails after upgrade with `model_source_requires_http_transport`.

Catalog and installer capability follow effective model routing, including key enforcement, exact source aliases, canonical fallback and fast-mode prohibition. They evaluate the whole permitted pool for the model that will actually receive the request. For example, an enforced `gpt-5.4-high` alias can use a capable canonical `gpt-5.4` source when no exact source alias exists. With fast mode prohibited, an enforced `gpt-5.4-fast` instead uses `gpt-5.4`; a streaming fast-alias source cannot enable WebSocket when the canonical source does not stream. An explicitly configured non-prohibited alias keeps its own source precedence.

Allowlisted names without an eligible Responses source do not enter the installer's aggregate capability decision. For example, a capable Responses model and a Chat-only model can share an allowlist without disabling WebSocket for the Responses model. Disabled, unassigned and unknown models behave the same way. An eligible Responses source that lacks streaming still disables the aggregate, and an empty eligible set or an enforced model without an eligible source keeps WebSocket disabled.

The ownership helper is shared by HTTP and WebSocket, so it creates the existing
HTTP error envelope before transport adaptation. For example, after an HTTP
response publishes `resp_A`, disabling its source makes a continuation return
409 `previous_response_owner_unavailable` with `type=server_error`, even when
that source never enabled WebSocket. An output-item reference uses
`model_source_owner_unavailable` with the same type. Neither denial starts a
provider attempt or reserves quota. This preserves the classification of
unavailable upstream state rather than treating it as malformed client input.

## HTTP-only sources: the WebSocket bridge

A streaming Responses source without `supportsResponsesWebsocket` is served to WebSocket clients through a bridge. The client socket and the session lifecycle are the same as for native sources. Each turn becomes one streaming `POST …/responses`. Source SSE `response.*` and `error` events are relayed as WebSocket JSON messages with the native validation, sanitization, ownership publication and settlement. SSE comments, `[DONE]` and vendor events such as `codex.rate_limits` are dropped. A session prefers native sources when any eligible candidate has one, binds to its first source, revision, model and mode, and never moves after that.

Continuation is the hard part. Over WebSocket, Codex 0.163 sends `previous_response_id` plus only the items added since its last completed response. That baseline is the previous request's input plus the items of `response.output_item.done`. An HTTP source with `store: false` keeps no such state. The bridge therefore keeps, per socket, the last completed response's id with its full client input and delivered output items, stored as compact JSON text. A continuation of exactly that id is expanded before routing: the field is dropped and `input` becomes the stored items followed by the new ones. The source thus receives what Codex itself would have resent over HTTP. Ownership validation pins the request to the same source and revision, and the request prefix stays byte-stable for upstream prompt caching. No other `previous_response_id` is forwarded. After subscription-anchor and ownership checks, it fails with the route's continuity classifier, which Codex answers with a full resend. Failed or incomplete responses, reconnects, deploys and transcripts above the Responses HTTP body limit all end continuation the same way. Forwarding an unknown id instead would risk silently truncated context on relays that ignore the field.

HTTP Responses has no `generate:false`, so a bridged warmup is answered locally after full routing and policy checks. It produces `response.created` and `response.completed` for a fresh `resp_…` id with empty output. It reserves no quota, contacts no source, writes no request-log row and releases its admission claim on every exit. Codex's next request continues from that id, and the bridge sends the warmup input as the full input.

Example from the 2026-10-18 local acceptance with codex-cli 0.163 against an HTTP-only stub:

1. Codex sent `generate:false` with `input: []` and got a local `resp_b034…`.
2. It continued with that id and three messages. The source received the two user messages; the developer message was hoisted into `instructions` as on HTTP.
3. The model called a tool. Codex continued with `previous_response_id = resp_src1` and only the `function_call_output`. The source received the earlier input, then the `function_call`, then the output, and every non-input field was unchanged.

Request logs show `transport=websocket` and `upstream_transport=openai_compatible_http`.

Discovery treats every enabled streaming Responses source model as WebSocket-capable. Catalogs prefer WebSocket, newly exported source-only installers set `supports_websockets = true`, and source-only handshakes are accepted. Pools with a non-streaming model keep the HTTP path: 426 at a source-only handshake, and `model_source_requires_http_transport` after upgrade for mixed keys. Exported installers keep their embedded flag, so regenerate the installer to move a source-only key from HTTP to WebSocket. Subscription-anchored source-only turns still receive `model_source_requires_http_transport`.

Operations: the bridge needs no setting or migration and takes effect when the runtime is deployed. To send every client back to HTTP, set the dashboard upstream stream transport to `http`, which refuses ordinary WebSocket handshakes with 426. The earlier behavior, where HTTP-only sources forced Codex to fall back to HTTP, is described in the change `add-model-source-websocket`. Design and verification for the bridge are in the change `bridge-source-websocket-over-http`.

Compaction: Codex 0.163 sends auto-compaction over the same socket as a `response.create` whose input ends with a terminal `compaction_trigger`. Until 2026-10-21, source preparation treated the trigger as a structural subscription exclusion, a leftover from before the bridge existed. Every compaction of a bridged session therefore got 409 `websocket_reconnect_required`, then a terminal ChatGPT 400 for the source-only slug after the reconnect. Compaction turns now route like ordinary source turns, with transcript expansion on bridged sessions and `request_kind=compaction` in request logs. A completed bridged compaction clears the continuation state, because its stored input ends with the request-only trigger and holds the history it replaced. Codex then resends its compacted history in full. Subscription anchors keep their usual meaning: a registry model stays with its recorded owner, and a source-only model gets `model_source_requires_http_transport`. See the change `route-websocket-compaction-through-sources`.

Pre-content replay (2026-10-23). `ch-relay` sometimes reset the bridged HTTP response right after the lifecycle prefix (`response.created`, `response.in_progress`, `response.metadata`, about 33 KB), at 15–30% of turns per hour. With the relay's internal retry disabled, the same failures arrive as clean `response.failed`/`server_is_overloaded` terminals. Codex retried either shape, and after six WebSocket failures in a row it moved the whole session to HTTP fallback.

- **Holding the prefix.** The first attempt of a bridged turn now holds back that prefix: lifecycle envelopes with no output, and `response.metadata` carrying only `type`, `metadata`, `headers`, `response_id` and `sequence_number`. It holds them until another event arrives, bounded by the 2 MiB withheld-bytes cap.
- **Replaying once.** A reset or EOF, or a `server_is_overloaded` terminal, that arrives while the prefix is still held back finalizes that attempt with its own row and released reservation, then re-sends the same effective body once to the same source. The client sees only the replacement's events.
- **What is not replayed:** other codes, failures after any handoff, a 2xx whose body fails before its first chunk, a changed effective body, warmups, native sessions, and drain.
- **Residual risk:** this is not exactly-once upstream, and relay orphans are not cancelled.

Design and evidence are in the change `replay-pre-content-bridged-source-failures`.

## Empty bridged completions (2026-10-25)

ch-relay 1.1.84 sometimes completed a bridged turn with only reasoning and an assistant `message` whose text was `""`, after sending about 23k fewer input tokens upstream than codex-lb forwarded. The stream was complete, so the pre-content replay never fired, and Codex ended the turn silently with an empty final message.

- **What is held.** The first attempt of a bridged turn now holds back every output-free event until its first visible output: the lifecycle prefix, reasoning items and `response.reasoning_*` events, and the scaffolding of an assistant `message` while all of its text is empty after trimming whitespace. Any other event, including an unknown type, is visible and releases the held events in source order. The 2 MiB withheld-bytes bound still applies, and past it the attempt is no longer replayable.
- **What is empty.** Only a `response.completed` that arrives while everything before it is still held back, and whose `response.output` holds nothing but reasoning items and assistant messages without non-empty text or refusal. The envelope check matters: a source may send only `response.created` and a `response.completed` carrying the whole answer, and without the check every turn on it would be paid and sent twice. A message with no `assistant` role counts as visible. `response.incomplete` is delivered unchanged, since a replay would hit the same token limit.
- **A billed success.** The empty attempt is finalized as `status=success` with `error_code=model_source_empty_completion`, settling its reported usage (or the existing estimate for a limited key without reported usage), so dashboards and log-based key limits count its tokens. Its trial result is `inconclusive`: the source answered, so it is neither rewarded nor put into cooldown.
- **No exposure.** Held events are not published to source ownership and the response id is not kept as a continuable transcript. The client sees only the replacement's events, with one `response.created`.
- **Replay.** It uses the existing `_bridged_replacement` path: same body check, fresh admission and reservation, original deadline, at most one replay. A replacement that also completes empty is delivered.
- **When the replacement is unavailable.** The client receives the WebSocket error `model_source_empty_completion` with status 502 and Codex retries the turn, because delivering the empty answer would end it silently. A settlement failure of the empty attempt is not replayed and surfaces as `usage_settlement_failed`.
- **Residual risk:** the empty attempt and its replay both spend upstream quota (about 0.15% of this source's turns), and the relay bug remains.

Design, incident evidence and operations notes are in the change `replay-empty-bridged-source-completions`.

## MODIFIED Requirements

### Requirement: Responses balance authorized equivalent model sources

Portable HTTP Responses requests without credential-bound history MUST distribute among enabled Responses-capable sources declaring the exact public model and permitted by the presenting API key. Selection MUST prefer fewer in-flight dispatches and rotate equally loaded sources, exclude saturated sources and sources cooling after an explicit refusal, and apply each selected source's own alias and credential. Failure state MUST be kept per source and public model, bounded and replica-local. A source that hung before its first response frame, or that answered 400 or 404 with code `model_not_found`, MUST be ranked after every other available source for 60 seconds but MUST remain selectable; opening a response successfully MUST end that demotion and MUST NOT end a cooldown. The outcome of an attempt that began before the source was reconfigured MUST NOT change the state recorded since. Source membership MUST remain distinct from availability so unavailable pools do not fall through to subscription accounts. A request with one permitted source MUST NOT be refused because of that source's failure state, over HTTP or WebSocket. Single-source requests MUST retain their admission policy and accept externally created state when there is no conflicting ownership evidence.

#### Scenario: Five credentials share one public model

- **GIVEN** five eligible sources with separate credentials and the same public alias
- **WHEN** sequential requests arrive without a previous response anchor
- **THEN** the sources share requests instead of always selecting the first name
- **AND** the client retains one endpoint, codex-lb API key and public model

#### Scenario: Scope and capacity constrain selection

- **WHEN** some matching sources are disabled, lack streaming capability, are outside the key's assignment, saturated or cooling
- **THEN** only available authorized capable sources may be dispatched
- **AND** an unavailable pool returns an OpenAI-format 503 with Retry-After without acquiring a usage reservation

#### Scenario: Declared collaboration tools and neutral controls survive pooling

- **GIVEN** equivalent sources declare the requested collaboration namespace capability
- **WHEN** a fresh request declares collaboration tools or neutral generation controls such as `background: false`, `max_tool_calls`, or `stream_options.include_obfuscation`
- **THEN** adding a second eligible source MUST NOT turn that supported request into an ownership error
- **AND** reference-free supported namespace tools MUST reach the selected upstream unchanged
- **AND** replay eligibility MUST remain distinct from supported initial dispatch and MUST NOT authorize cross-credential replay of opaque state

#### Scenario: A failing model does not rest its siblings

- **WHEN** a source answers 429 for one public model
- **THEN** requests for that model prefer other sources
- **AND** requests for other models of the same source are still dispatched to it

#### Scenario: Lone timeouts do not empty the pool

- **WHEN** every source of a model has timed out once within 60 seconds
- **THEN** the next request is dispatched to one of them instead of receiving 503

### Requirement: Source failover owns and settles each attempt

Before returning a Responses stream or non-stream response, a request MUST be retried on another eligible source after an explicit upstream 401/403, 429 or 5xx rejection, a 400 or 404 rejection with code `model_not_found`, a proven connection failure, or, for a streaming request, the expiry of the header or first-frame deadline. After such an expiry every later attempt of the request MUST be limited to sources whose effective body is a portable transcript, because the first source may have executed the request; when the body sent to the source that expired declared a provider-executed tool, at the top level or in an `additional_tools` input item, no other source MUST receive the request, even one that would not run the tool. A rejection received after a redirect MUST NOT be retried. A source whose request overrides replace `input` or change `generate` relative to the client's request MUST NOT replace another source or be replaced by one. Before each retry the proxy MUST re-read the API key and the sources it permits. A revoked key MUST end the request with its authorization error, a change to what the key permits, enforces, limits or is assigned MUST end the failover with the last source error, and a failed read MUST return 502 `model_source_lookup_failed`. A retry MUST NOT be sent when 115 seconds have passed since the first attempt began or the client has left; this MUST be checked after the retry's reservation and, for Responses, its shaped body are ready, and a retry that is not sent MUST release its reservation without a request log. Opening a replacement stream MUST end with 504 `model_source_timeout` when that budget runs out; the first attempt keeps its own deadlines. Retry MUST visit at most five distinct sources, recheck candidate availability, finalize the prior reservation and release its admission before updating cooldown or creating another reservation, and log each dispatched attempt. Exhaustion MUST preserve the final upstream error envelope and Retry-After. Credential, rate and transient failures SHALL temporarily cool the failed source with a bounded Retry-After policy. Replacing a source's key or endpoint MUST clear stale cooldown. Single-source source-error passthrough MUST remain unchanged except for the explicit redirect and ownership persistence requirements.

#### Scenario: Rejected credential advances after cleanup

- **WHEN** a source rejects credentials and another authorized source succeeds
- **THEN** the first attempt's reservation and slot are released before the second is reserved
- **AND** both source attempts are recorded and subsequent requests skip the cooling source

#### Scenario: Unsafe replay is declined

- **WHEN** a request is anchored, a stream has been returned, the client disconnects, a stream goes idle, a non-stream request times out, a successful upstream body is malformed or reservation finalization fails
- **THEN** the request is not replayed on another credential
- **AND** client cancellation and idle disconnects do not penalize otherwise healthy sources

#### Scenario: A hung source does not hang the request

- **WHEN** a streaming request receives no response headers or no first frame from its source within the deadline and another source can repeat it
- **THEN** the other source answers the client and the first attempt is logged as an error with its reservation released
- **AND** following requests prefer the other source

#### Scenario: A hosted tool may already have run

- **WHEN** a source hangs on a request that declares a provider-executed tool, such as `code_interpreter`
- **THEN** no other source receives it, even after a later attempt was refused, and the client receives the timeout

#### Scenario: Access is withdrawn during the first attempt

- **WHEN** a source is disabled or removed from the API key while another source is processing the request and then fails
- **THEN** the withdrawn source receives nothing
- **AND** the same holds when the key's models, reasoning efforts, limits or other policy changed meanwhile
- **AND** renaming the key or reordering its lists does not end the failover

### Requirement: Source response continuity preserves credential ownership

Recorded source response anchors MUST resolve within the presenting API key and public model scope and remain on the recorded source. A known owner that is disabled, removed, disallowed, saturated or cooling MUST NOT cause an anchor to switch to another source. An owner is live for a request when it is an enabled Responses source offering the request's public model within the API key's allowed sources, regardless of the request's streaming or sub-agent filters and of its load or cooldown state; any other owner is retired for that request. A conversation without such anchors MUST stay on one owner: the source a bridged WebSocket session is bound to, otherwise the live owner of the latest input item that carries a recorded reference. An owner that is cooling, demoted after a hang, or already failed in this request MUST NOT hold the conversation; saturation and the streaming and sub-agent filters MUST NOT release it. When anchors name an owner, that owner decides even while it is failing. Conflicting anchors or missing ownership in a multi-source pool MUST fail closed. Existing subscription-owned and file-pinned routing MUST remain authoritative. Ownership lookup failures MUST fail closed without dispatch. When a candidate source may continue a conversation that holds state recorded under another source, or under its own earlier credential, endpoint or upstream-model revision, the proxy MUST NOT forward that opaque state; it SHALL instead forward a portable projection of that input prefix to the candidate as specified below, and otherwise MUST fail closed.

#### Scenario: Resume on a different replica

- **GIVEN** a completed source response is recorded in shared request logs
- **WHEN** the client continues with its response ID on another replica
- **THEN** the same eligible source handles the request regardless of rotation state

#### Scenario: Unknown or inaccessible owner

- **WHEN** an anchor has no unambiguous permitted owner in a pool or its recorded owner is no longer eligible
- **THEN** the response reports unavailable continuity without contacting a different source

#### Scenario: File and subscription ownership wins

- **WHEN** the payload references an uploaded file or a subscription-owned response
- **THEN** the existing account ownership path handles the request and source pooling does not bypass its restrictions

#### Scenario: Credential-bound history cannot rotate

- **WHEN** a request includes conversation state, item references or other state that projection cannot remove
- **THEN** a multi-source pool MUST resolve unambiguous ownership or decline without dispatch
- **AND** the request MUST NOT fail over to another credential
- **AND** conflicting anchors and credential replacement MUST fail closed, except for the projections defined below

#### Scenario: Known source owner has no eligible candidate

- **WHEN** a known source-owned request has no matching eligible source because sources were removed or their capability no longer matches
- **THEN** it MUST fail closed before subscription dispatch
- **AND** lookup MUST retain the original public-model scope when request normalization changes its spelling
- **AND** authoritative file and subscription ownership handling MUST retain its existing precedence

#### Scenario: Saving an identical upstream token

- **WHEN** an operator saves exactly the currently configured upstream token without changing its endpoint or upstream model
- **THEN** existing response ownership MUST remain usable on the same source across backends
- **AND** replacing the token with a different credential MUST still invalidate incompatible continuity

#### Scenario: Overrides introduce different continuity references

- **WHEN** source request overrides change reference-bearing input, conversation or previous-response state
- **THEN** conflicting or unknown ownership in the effective forwarded payload MUST be rejected before upstream dispatch
- **AND** each effective reference MUST be individually resolved; a known response owner MUST NOT authorize another unresolved response ID
- **AND** ownership SHALL be evaluated separately for each candidate; references introduced only by another candidate MUST NOT block a valid owner
- **AND** a post-generation publication failure MUST NOT be the first ownership check for those references

#### Scenario: Unresolved tool outputs refer to another owner

- **WHEN** a request combines an anchor owned by one source with an unresolved tool result whose `call_id` belongs to another source
- **THEN** it MUST fail closed without dispatch
- **AND** only complete, ordered, type-matched call/result pairs without opaque upstream state SHALL bypass reference ownership; partial calls and mismatched results MUST retain their ownership checks
- **AND** a complete pair retaining its returned bookkeeping item IDs SHALL use the same portability classification; its forwarded body MUST stay unchanged for the source that recorded those IDs, and MUST omit them, keeping the `call_id` values, for any other source

#### Scenario: Same-source reconfiguration projects stale inline state

- **GIVEN** a source served earlier turns of a conversation and its token, endpoint or upstream-model mapping has since changed
- **WHEN** a request resends that conversation's input and every conflicting owner of its references is the same source under an earlier revision
- **THEN** the proxy MUST dispatch the request to that same source after projecting the input prefix that ends at the last input item whose own references (including the item IDs and call IDs of complete call/result pairs) were recorded under an earlier revision of that source
- **AND** the projection MUST drop `reasoning` items and completed `web_search_call`, `tool_search_call` and `tool_search_output` items, MUST remove the `id` of every other prefix item, and MUST keep `call_id` values and all remaining content
- **AND** input items after that prefix MUST be forwarded unchanged
- **AND** the forwarded body MUST NOT contain any item ID or encrypted content recorded under the earlier revision, including one reintroduced by an input override; `call_id` values of complete call/result pairs are not continuity references and remain
- **AND** the earlier-revision references MUST NOT be recorded under the current revision
- **AND** ownership MUST be re-checked on both the projected client request, so its anchors stay authoritative even when an override removes them, and the projected effective body, before dispatch

#### Scenario: Stale state that projection cannot remove still fails closed

- **GIVEN** a source's token, endpoint or upstream-model mapping has changed
- **WHEN** an earlier-revision reference is a `previous_response_id`, `conversation`, `prompt`, container or vector-store reference, a compaction item's encrypted content, or an unresolved tool `call_id`, or the stale prefix contains an `item_reference`, or the projection would leave no input items
- **THEN** the request MUST fail with the existing 409 envelope without upstream dispatch
- **AND** a reference owned by a different source that still holds the conversation MUST NOT be projected away to enable a switch

#### Scenario: Moving a model to another source projects the retired owner's inline state

- **GIVEN** source A served earlier turns of a conversation on a public model
- **AND** the operator then disabled A, disabled or removed the model on A, or removed A from the API key's allowed sources, while source B offers the model to the key
- **WHEN** a request resends that conversation's input to B
- **THEN** the proxy MUST dispatch it to B after the projection defined for same-source reconfiguration, where the prefix ends at the last input item whose own references were recorded under a retired owner or an earlier revision of B
- **AND** the forwarded body MUST NOT contain any item ID or encrypted content recorded under the retired owner
- **AND** moving the model back later MUST project the state of the owner retired by that move in the same way
- **AND** anchors, compaction content and unresolved call IDs owned by the retired owner MUST still fail with the existing 409 envelope without dispatch

#### Scenario: A healthy owner keeps its conversation

- **GIVEN** the owner of a request's inline state is an enabled Responses source offering the public model within the API key's allowed sources
- **WHEN** that owner is saturated, or is excluded from the request's candidates only because the request streams and its model does not, or because the request is a spawned sub-agent that the owner blocks
- **THEN** no other source MUST receive the request, and the existing refusal or owner error MUST be returned

#### Scenario: Live-source lookup fails

- **WHEN** determining whether an owner is retired requires the live-source lookup and that lookup fails
- **THEN** the request MUST fail with the existing `502 model_source_lookup_failed` envelope without dispatch

#### Scenario: A conversation leaves a failing source

- **GIVEN** source A answered earlier turns and source B offers the same model to the key
- **WHEN** A refuses or cannot be reached, or is resting after an earlier failure, and the request has no anchor owned by A
- **THEN** B MUST receive the projected transcript, with messages, tool calls and tool results and without A's item IDs or encrypted content
- **AND** this includes the item IDs of complete call/result pairs, whose `call_id` values remain
- **AND** later turns MUST stay on B after A recovers, and MUST move back to A only when B fails

#### Scenario: A conversation holds state from two sources

- **WHEN** a request resends inline state recorded under two live sources
- **THEN** the owner of the latest recorded item receives it with the other source's state projected away
- **AND** an anchor owned by one of them keeps the request on that source

### Requirement: The source header deadline grows with the request body

For a streaming Responses request to a model source, the proxy MUST wait for the source's response headers at most 20 seconds plus one second for each whole MiB (1,048,576 bytes) of the serialized outbound body. That deadline MUST NOT exceed 80 seconds or the source's total budget. On expiry the attempt MUST fail with `504 model_source_timeout`, which the client receives when no other source may answer, and the proxy MUST release the source connection, and report the applied deadline in both the error message and the warning log.

The outbound body MUST be serialized once, and the proxy MUST NOT keep its serialized copy while it waits for the first response frame. Chat completions streams MUST NOT be subject to this deadline.

#### Scenario: A small body keeps the 20 second deadline

- **GIVEN** an outbound body smaller than 1 MiB
- **WHEN** the source sends no response headers
- **THEN** the request fails with `504 model_source_timeout` at 20 seconds

#### Scenario: A large body that needs more than 20 seconds succeeds

- **GIVEN** an outbound body of 45,100,000 bytes
- **WHEN** the source sends its response headers after 20 seconds and before 63 seconds
- **THEN** the client receives the source's stream with status `200`
- **AND** the source received the same bytes and headers as before this change

#### Scenario: A large body to a hung source still fails

- **GIVEN** an outbound body of 45,100,000 bytes
- **WHEN** the source sends no response headers
- **THEN** the request fails with `504 model_source_timeout` at 63 seconds
- **AND** the message and the warning log report `63s`

#### Scenario: The deadline has a ceiling

- **GIVEN** an outbound body of 61 MiB
- **WHEN** the source sends no response headers
- **THEN** the request fails at 80 seconds

#### Scenario: The source's total budget is shorter

- **GIVEN** a source with a total budget of 40 seconds and an outbound body of 45,100,000 bytes
- **WHEN** the source sends no response headers
- **THEN** the request fails at 40 seconds and reports `40s`

## ADDED Requirements

### Requirement: Chat Completions, Embeddings and Audio share and fail over equivalent sources

Chat Completions, Embeddings and Audio transcription requests MUST distribute among the enabled sources that declare the capability and the exact public model and are permitted by the API key, with the selection, cooldown and five-source limit used for Responses. An attempt that fails before a response is returned, by an explicit 401/403, 429 or 5xx rejection, a 400 or 404 rejection with code `model_not_found`, or a proven connection failure, MUST be retried on another such source under the same key re-read, 115-second and departed-client rules as Responses. Each attempt MUST take its own reservation, release it and write one request log before the next begins. A result that a source returned MUST be settled and logged even when the client leaves meanwhile, and a result without the usage a limited key requires MUST be refused with 502 `usage_unavailable`, released, logged and not retried. When a release fails the proxy MUST schedule its retry, still write the log, MUST NOT contact another source, and MUST return the source's error. A client that leaves during that cleanup MUST NOT cause another attempt. A cancelled attempt MUST be released and logged in the same way, with status `cancelled`. When every one of several sources is cooling or at its concurrency limit the proxy MUST answer 503 `model_source_busy` with Retry-After without contacting one. With one permitted source, its errors MUST be returned as before and MUST NOT rest it.

A Chat request that carries `previous_response_id`, `conversation`, `input` or `audio`, or a message with `encrypted_content` or `audio`, MUST go only to the first matching source by name, since only one provider account can read that state.

#### Scenario: One source refuses

- **WHEN** the first of two equivalent sources answers 503 to a Chat, Embeddings or Audio request
- **THEN** the client receives the second source's result
- **AND** one reservation is released, one is settled, and both attempts are logged

#### Scenario: The request itself is invalid

- **WHEN** a source answers 400 with a code other than `model_not_found`
- **THEN** the client receives that error and no other source is contacted

#### Scenario: Generated audio is referenced later

- **WHEN** a Chat request asks for audio output and a later one refers to that audio by ID
- **THEN** both requests go to the same source

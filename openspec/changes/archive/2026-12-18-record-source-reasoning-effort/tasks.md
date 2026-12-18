## 1. Implementation

- [x] 1.1 Add a read-only `extract_source_reasoning_effort` probe that normalizes reasoning aliases without mutating the payload
- [x] 1.2 Carry the effort on `SourceDispatch` and write it from `write_row` for HTTP and WebSocket source Responses
- [x] 1.3 Thread the effort through every Chat Completions source log call site; leave embeddings and audio empty

## 2. Verification

- [x] 2.1 Unit tests for the alias table, non-mutation and `write_row`
- [x] 2.2 Integration tests for HTTP Responses (stream, cancel before usage, source override, no effort), WebSocket bridge with override, native two-turn WebSocket, compaction and Chat Completions lifecycle paths, asserting the upstream payload, the log row and `GET /api/request-logs`

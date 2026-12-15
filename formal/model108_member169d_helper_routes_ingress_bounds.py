"""Wave 169D xmtp-member helper route, reporter, ingress, and local boundary invariants."""

from model67util import SourceCase, run_source_cases

MODEL = "wave171a-member169d-helper-routes-ingress-boundary"

SOURCE_CASES = {
    "workers/xmtp-member/src/helper/reporterLimits.ts": (
        SourceCase(
            "reporter-target-cap",
            "Reporter target maps share the fixed 1024-entry cap",
            "Reporter state grows without bound across seats or rooms",
            (
                "export const MAX_REPORTER_TARGETS = 1024;",
            ),
        ),
        SourceCase(
            "reporter-timer-delay-clamped",
            "Configured reporter delays clamp to the signed 32-bit timer maximum",
            "An oversized delay overflows the platform timer",
            (
                "const MAX_TIMER_DELAY_MS = 2_147_483_647;",
                "? Math.min(MAX_TIMER_DELAY_MS, Math.floor(value))",
            ),
            gap=300,
        ),
        SourceCase(
            "reporter-invalid-delay-fallback",
            "Missing, nonfinite, or too-small reporter delays fall back instead of becoming timer values",
            "An invalid configured delay reaches a timer",
            (
                "return value !== undefined && Number.isFinite(value) && value >= min",
                ": fallback;",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/helper/cloudSeat.ts": (
        SourceCase(
            "cloud-seat-input-closed-shape",
            "Cloud seat polling rejects malformed seat identifiers and token text before any request",
            "A control-bearing token or path-shaped seat id reaches the Hub API",
            (
                "if (!SEAT_ID_RE.test(options.seatId) || !validAgentTokenText(options.agentToken)) {",
                'throw new Error("invalid_cloud_seat_input");',
            ),
            gap=100,
        ),
        SourceCase(
            "cloud-seat-explicit-revocation-confirmed",
            "Only explicit revocation responses confirm that local credentials may be removed",
            "An ambiguous response is treated as proof of credential deletion",
            (
                "if (explicitRevocation(res.status, res.body) ||",
                'return { ...fail("removed", res.status), confirmedRemoval: true };',
            ),
            gap=300,
        ),
        SourceCase(
            "cloud-seat-ambiguous-403-404-fail-closed",
            "Ambiguous 403 and 404 responses still stop the seat but do not confirm removal",
            "An ambiguous authorization failure leaves the seat running or deletes credentials",
            (
                'if (res.status === 403 || res.status === 404) return fail("removed", res.status);',
            ),
        ),
        SourceCase(
            "cloud-seat-malformed-timestamp-removed-or-unknown",
            "Malformed seat timestamps confirm removal only for the exact removed seat row and otherwise become unknown",
            "A malformed seat payload is trusted as active or paused",
            (
                'if (invalidTimestamp && body.seat_id === options.seatId && body.group_status === "removed") {',
                "if (body.seat_id !== options.seatId ||",
                "invalidTimestamp) {",
                'return fail("unknown", res.status);',
            ),
            gap=500,
        ),
        SourceCase(
            "cloud-seat-poller-interval-bounded-unref",
            "Cloud seat polling uses a safe positive 32-bit interval and an unreferenced timer",
            "A malformed polling interval overflows or keeps the process alive",
            (
                "const intervalMs = Number.isSafeInteger(configuredInterval) && configuredInterval >= 1 && configuredInterval <= 2_147_483_647",
                "? configuredInterval : SEAT_POLL_INTERVAL_MS;",
                "timer.unref();",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/helper/seats.ts": (
        SourceCase(
            "seat-record-magic-keys-rejected",
            "Seat record validation rejects magic object keys before accepting parsed JSON",
            "Prototype-polluting keys survive seat record parsing",
            (
                "function hasMagicSeatRecordKey(value: object): boolean {",
                'return ["__proto__", "constructor", "prototype"].some',
            ),
            gap=100,
        ),
        SourceCase(
            "seat-record-hidden-identifiers-rejected",
            "Seat records reject hidden Unicode in agent, room, and group identifiers",
            "A visually hidden identifier is written or reused as a seat identity",
            (
                "if (HIDDEN_IDENTIFIER_RE.test(record.agentKey) || HIDDEN_IDENTIFIER_RE.test(record.roomId) ||",
                "(record.xmtpGroupId !== null && HIDDEN_IDENTIFIER_RE.test(record.xmtpGroupId))) return false;",
            ),
            gap=100,
        ),
        SourceCase(
            "seat-record-read-bounded-private-nofollow",
            "Seat records are read through the bounded private no-follow file helper",
            "A symlinked, oversized, or world-readable seat record is trusted",
            (
                'const text = await readStateFileNoFollow(file, "seat record", SEAT_RECORD_MAX_BYTES, { requirePrivate: true });',
            ),
        ),
        SourceCase(
            "seat-directory-identity-rechecked",
            "The seat directory device and inode are rechecked after reading the record",
            "A swapped seat directory passes the read-time invariant",
            (
                'if (dirStAfter.dev !== dirSt.dev || dirStAfter.ino !== dirSt.ino) throw new Error(`refusing to read seat directory ${seatId}: directory changed`);',
            ),
        ),
        SourceCase(
            "seat-reporting-never-breaks-supervisor",
            "Work-state and workstream reporting failures are contained away from seat process management",
            "A reporting failure crashes or corrupts seat supervision",
            (
                "void deps.workStateReporter",
                ".catch(() => {});",
                "void deps.workstreamHeartbeatReporter",
            ),
            gap=500,
        ),
    ),
    "workers/xmtp-member/src/helper/server.ts": (
        SourceCase(
            "server-host-must-be-loopback",
            "Every helper request first requires a loopback Host header",
            "A DNS-rebound hostname reaches local helper routes",
            (
                "if (!host || !isLoopbackHostname(hostHostname(host))) {",
                "return { ok: false, status: 403 };",
            ),
            gap=100,
        ),
        SourceCase(
            "server-owner-write-exact-origin-owner-header",
            "Owner writes require the owner header and an exactly same-origin loopback Origin when present",
            "Another local port or a website origin performs an owner write",
            (
                'if (input.ownerHeader !== "1") return { ok: false, status: 403 };',
                "if (origin !== null && !isSameLoopbackOrigin(origin, input.host)) return { ok: false, status: 403 };",
            ),
            gap=300,
        ),
        SourceCase(
            "server-json-body-object-only",
            "JSON request bodies must decode to objects rather than arrays or scalar literals",
            "A scalar or array body is treated as a route input object",
            (
                'if (!body || typeof body !== "object" || Array.isArray(body)) {',
                'throw new HelperHttpError(400, "bad_json");',
            ),
            gap=100,
        ),
        SourceCase(
            "server-json-body-recursive-finite-number",
            "Parsed JSON bodies are recursively scanned and nonfinite numbers are rejected",
            "A legal but nonfinite JSON number reaches helper route state",
            (
                'if (typeof value === "number" && !Number.isFinite(value)) {',
                'throw new HelperHttpError(400, "bad_json");',
                'if (value !== null && typeof value === "object") pending.push(...Object.values(value));',
            ),
            gap=200,
        ),
        SourceCase(
            "server-uri-identifier-hidden-rejected",
            "Decoded URI identifiers reject hidden Unicode before reaching route handlers",
            "A hidden identifier in the path addresses a seat, agent, or integration",
            (
                'if (HIDDEN_IDENTIFIER_RE.test(value)) throw new HelperHttpError(400, "bad_uri_segment");',
            ),
        ),
        SourceCase(
            "server-duplicate-security-headers-forbidden",
            "Ambiguous duplicate security headers fail closed before route dispatch",
            "Conflicting Host, Origin, owner, or capability headers confuse authorization",
            (
                "const ambiguousSecurityHeader =",
                "hostHeaders.length !== 1 || originHeaders.length > 1 || ownerHeaders.length > 1 || capabilityHeaders.length > 1;",
                "if (ambiguousSecurityHeader) {",
                'send(403, { ok: false, reason: "forbidden" });',
            ),
            gap=4000,
        ),
        SourceCase(
            "server-body-framing-rejected",
            "Bodies on safe methods and transfer-encoding framing are rejected before classification",
            "A smuggled or unexpected request body reaches helper routes",
            (
                'if (["GET", "HEAD", "OPTIONS"].includes(method) && (declaredLength > 0 || hasTransferEncoding)) {',
                'rejectBodyAndClose(400, "body_not_allowed");',
                "if (hasTransferEncoding) {",
                'rejectBodyAndClose(400, "transfer_encoding_not_allowed");',
            ),
            gap=400,
        ),
        SourceCase(
            "server-connection-timeouts-bounded",
            "The helper server keeps fixed connection, header, and request timeout bounds",
            "Slow local clients exhaust helper sockets or stall requests forever",
            (
                "const MAX_CONNECTIONS = 64;",
                "headersTimeout: HEADERS_TIMEOUT_MS, requestTimeout: REQUEST_TIMEOUT_MS",
                "server.maxConnections = MAX_CONNECTIONS;",
            ),
            gap=20000,
        ),
    ),
    "workers/xmtp-member/src/helper/serverSeatRoutes.ts": (
        SourceCase(
            "seat-route-agent-key-control-rejected",
            "Seat creation rejects hidden control characters in agent keys before trimming or lookup",
            "A visually hidden agent key enters seat creation",
            (
                'if (typeof b.agent_key === "string" && CONTROL_CHARS.test(b.agent_key)) httpError(400, "invalid_agent_key");',
            ),
        ),
        SourceCase(
            "seat-route-room-ticket-control-rejected",
            "Seat creation rejects hidden control characters in local room ids and tickets",
            "A hidden room id or ticket crosses the helper wire boundary",
            (
                'if (via === "local" && typeof b.room_id === "string" && CONTROL_CHARS.test(b.room_id)) httpError(400, "invalid_room_id");',
                'if (via === "ticket" && typeof b.ticket === "string" && CONTROL_CHARS.test(b.ticket)) httpError(400, "invalid_ticket");',
            ),
            gap=100,
        ),
        SourceCase(
            "seat-route-hub-grant-before-local-write",
            "The Hub seat grant is obtained before constructing and saving the local seat record",
            "A failed Hub join still leaves a local seat identity on disk",
            (
                "const grant = await hub.createSeat(reqBody);",
                "const record: SeatRecord = {",
                "await deps.store.save(record);",
            ),
            gap=700,
        ),
        SourceCase(
            "seat-route-stale-copy-stopped-before-remove",
            "Stale same-agent same-room copies are stopped before their records are removed",
            "An old member process survives replacement with stale credentials",
            (
                "if (s.seatId !== grant.seat_id && s.agentKey === agentKey && s.roomId === grant.room_id) {",
                "await deps.supervisor.stop(s.seatId);",
                "await deps.store.remove(s.seatId);",
            ),
            gap=200,
        ),
        SourceCase(
            "seat-route-delete-fails-closed-on-hub-error",
            "Seat deletion keeps the local record unless Hub deletion succeeds or is already absent",
            "A failed Hub delete leaves an orphaned cloud seat",
            (
                "if (!(err instanceof HubError && err.status === 404)) {",
                'throw new HelperHttpError(502, "hub_delete_failed");',
                "await deps.store.remove(seatId);",
            ),
            gap=500,
        ),
    ),
    "workers/xmtp-member/src/helper/trayState.ts": (
        SourceCase(
            "tray-offline-threshold-three-heartbeats",
            "The offline threshold is exactly three 30-second heartbeat intervals",
            "A stale seat remains visually online past the specified threshold",
            (
                "export const HEARTBEAT_INTERVAL_SECONDS = 30;",
                "export const HEARTBEAT_OFFLINE_THRESHOLD_SECONDS = HEARTBEAT_INTERVAL_SECONDS * 3;",
            ),
            gap=100,
        ),
        SourceCase(
            "tray-pending-count-normalized",
            "Pending decision counts are normalized to a nonnegative safe integer before deriving state",
            "A fractional, negative, or nonfinite pending count corrupts the tray badge",
            (
                "const pending = Math.max(0, Math.floor(signals.pendingDecisions));",
            ),
        ),
        SourceCase(
            "tray-offline-overrides-all-other-states",
            "Offline is evaluated before pending, paused, working, and idle states and carries no badge",
            "A stale heartbeat still shows work or decision pressure as current",
            (
                "if (!Number.isFinite(age) || age > HEARTBEAT_OFFLINE_THRESHOLD_SECONDS) {",
                'return { state: "offline", badgeCount: 0 };',
                'if (pending > 0) return { state: "needs_you", badgeCount: pending };',
            ),
            gap=200,
        ),
    ),
    "workers/xmtp-member/src/helper/up.ts": (
        SourceCase(
            "up-restore-keeps-paused-seat-stopped",
            "Helper restart never auto-resumes a seat with a durable paused marker",
            "A deliberately paused seat restarts after helper or machine restart",
            (
                "if (seat.pausedAt) {",
                "continue;",
                "await supervisor.start(seat.seatId);",
            ),
            gap=300,
        ),
        SourceCase(
            "up-remove-forgets-reporters-and-clears-state",
            "Seat removal forgets reporter lanes and progress state before deleting the sandbox",
            "A removed seat continues to receive state or heartbeat uploads",
            (
                "await store.remove(seatId);",
                "workStateReporter.forget?.({ roomId: record.roomId, seatId });",
                "workstreamHeartbeatReporter.forget?.({ roomId: record.roomId, seatId });",
                'await rm(path.join(rootDir, "sandbox", seatId), { recursive: true, force: true });',
            ),
            gap=400,
        ),
        SourceCase(
            "up-heartbeat-validates-seat-id-arrays",
            "Heartbeat pause and removal arrays must contain only closed-shape seat identifiers",
            "A malformed Hub heartbeat causes path-shaped or arbitrary local seat operations",
            (
                "const validSeatIds = (value: unknown): value is string[] =>",
                'Array.isArray(value) && value.every((id) => typeof id === "string" && SEAT_ID_RE.test(id));',
                "if (res.revoked !== false || !validSeatIds(res.seats_to_stop) ||",
            ),
            gap=300,
        ),
        SourceCase(
            "up-removal-overrides-pause",
            "Heartbeat removal wins over pause for the same seat before lifecycle work begins",
            "A removed seat is merely paused and retains local credentials",
            (
                "const pauseSet = new Set(res.seats_to_pause ?? []);",
                "const removed = new Set(res.seats_to_stop);",
                "for (const seatId of removed) pauseSet.delete(seatId);",
            ),
            gap=200,
        ),
    ),
    "workers/xmtp-member/src/helper/workStateReporter.ts": (
        SourceCase(
            "workstate-delays-clamped",
            "All work-state reporter timer settings pass through the shared delay clamp",
            "A malformed reporter timing reaches a platform timer",
            (
                "const debounceMs = reporterDelayMs(options.debounceMs, DEFAULT_DEBOUNCE_MS, 0);",
                "const refreshMs = reporterDelayMs(options.refreshMs, DEFAULT_REFRESH_MS);",
                "const retryMaxMs = reporterDelayMs(options.retryMaxMs, DEFAULT_RETRY_MAX_MS);",
            ),
            gap=300,
        ),
        SourceCase(
            "workstate-target-map-capped",
            "Work-state reporter entries are not created beyond the shared target cap",
            "Many seat targets create unbounded reporter state",
            (
                "if (entries.size >= MAX_REPORTER_TARGETS) return undefined;",
            ),
        ),
        SourceCase(
            "workstate-request-body-closed-shape",
            "Work-state uploads serialize only state, sequence, and epoch while credentials stay in headers",
            "Room plaintext or unnecessary metadata enters the work-state request body",
            (
                "const body: WorkStateRequestBody = { work_state: record.state, seq: record.sequence, epoch };",
                'Authorization: `Bearer ${credentials.helperToken}`,',
                "body: JSON.stringify(body),",
            ),
            gap=300,
        ),
        SourceCase(
            "workstate-latest-wins-aborts-stale",
            "A newer pending state replaces the old one, resolves its caller, and aborts a changed in-flight report",
            "A stale working report overtakes a newer idle or blocked state",
            (
                "entry.pending?.resolve();",
                "entry.pending = record;",
                "if (entry.inflight && entry.inflight.state !== state) {",
                "entry.inflightAbort?.abort();",
            ),
            gap=300,
        ),
        SourceCase(
            "workstate-retry-only-current-sequence",
            "Retry is scheduled only while the failed sequence is current and no newer pending report exists",
            "An obsolete failure retries over newer state",
            (
                'outcome.kind === "retryable" &&',
                "entry.latestSequence === candidate.sequence &&",
                "!entry.pending",
                "scheduleRetry(target, entry, candidate);",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/helper/workstreamHeartbeatReporter.ts": (
        SourceCase(
            "workstream-delays-clamped",
            "All workstream heartbeat timer settings pass through the shared delay clamp",
            "A malformed heartbeat timing reaches a platform timer",
            (
                "const debounceMs = reporterDelayMs(options.debounceMs, DEFAULT_DEBOUNCE_MS, 0);",
                "const refreshMs = reporterDelayMs(options.refreshMs, DEFAULT_REFRESH_MS);",
                "const retryMaxMs = reporterDelayMs(options.retryMaxMs, DEFAULT_RETRY_MAX_MS);",
            ),
            gap=300,
        ),
        SourceCase(
            "workstream-target-map-capped",
            "Workstream reporter entries are not created beyond the shared target cap",
            "Many seat targets create unbounded heartbeat state",
            (
                "if (entries.size >= MAX_REPORTER_TARGETS) return undefined;",
            ),
        ),
        SourceCase(
            "workstream-fingerprint-latest-wins",
            "Heartbeat payloads are fingerprinted so duplicate phases dedupe and changed in-flight events abort",
            "A stale workflow phase overwrites a newer heartbeat",
            (
                "const payload = buildWorkstreamHeartbeat({",
                "const fingerprint = workstreamHeartbeatFingerprint(payload);",
                "entry.lastAcceptedFingerprint === fingerprint &&",
                "entry.inflightAbort?.abort();",
            ),
            gap=900,
        ),
        SourceCase(
            "workstream-unsupported-cooldown-bounded",
            "Unsupported rooms enter a bounded cooldown and clear refresh instead of hot retrying",
            "An old Hub causes unbounded retry or unsupported-room memory growth",
            (
                '} else if (outcome.kind === "unsupported") {',
                "unsupportedRooms.set(target.roomId, now() + unsupportedCooldownMs);",
                "while (unsupportedRooms.size > 512) unsupportedRooms.delete(unsupportedRooms.keys().next().value as string);",
                "clearRefresh(entry);",
            ),
            gap=300,
        ),
        SourceCase(
            "workstream-success-clears-cooldown-and-retries",
            "Successful heartbeat upload clears unsupported state and retry count before scheduling refresh",
            "A recovered room remains in cooldown or keeps obsolete retry state",
            (
                'if (outcome.kind === "success") {',
                "unsupportedRooms.delete(target.roomId);",
                "entry.retryCount = 0;",
                "scheduleRefresh(target, entry, candidate);",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/localGuard.ts": (
        SourceCase(
            "localguard-host-header-canonical",
            "Host headers reject whitespace, controls, credentials, paths, queries, and fragments before loopback checks",
            "A crafted Host header bypasses DNS-rebinding protection",
            (
                r"if (!trimmed || /[\s\x00-\x1f\x7f@/?#\\]/.test(trimmed)) return null;",
                'if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;',
            ),
            gap=100,
        ),
        SourceCase(
            "localguard-loopback-closed-set",
            "Loopback recognition is limited to localhost forms, ::1, and validated IPv4 127/8",
            "A non-loopback hostname or pseudo-IP is treated as local",
            (
                'if (h === "localhost" || h === "::1") return true;',
                "if (isIP(h) !== 4) return false;",
                r"return /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(h);",
            ),
            gap=200,
        ),
        SourceCase(
            "localguard-origin-canonical-exact",
            "An Origin must be an exactly canonical http or https origin serialization",
            "A normalized or decorated Origin string bypasses origin comparison",
            (
                'if ((url.protocol === "http:" || url.protocol === "https:") && url.origin === origin) return url;',
            ),
        ),
        SourceCase(
            "localguard-write-exact-same-origin",
            "Non-GET local writes require the owner header and exact same-origin host comparison when Origin exists",
            "Another loopback port performs a browser write",
            (
                'if (input.ownerHeader !== "1") return false;',
                'if (originUrl.protocol !== "http:" || originUrl.host !== hostUrl.host) return false;',
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/localLoop.ts": (
        SourceCase(
            "loop-limit-decimal-safe-bounded",
            "Loop guard limits parse only decimal safe integers from zero through 1000",
            "A malformed environment value creates an unbounded or negative loop guard",
            (
                r"if (!/^\d+$/.test(raw)) return undefined;",
                "if (!Number.isSafeInteger(value) || value < 0 || value > 1_000) return undefined;",
            ),
            gap=100,
        ),
        SourceCase(
            "loop-chain-agent-increments-human-resets",
            "Consecutive-turn counting increments only for agent senders and resets for humans",
            "Human intervention fails to reset the loop guard",
            (
                "const agentChain = senderIsAgent ? prevChain + 1 : 0;",
                "const guardActive = guardLimit > 0 && agentChain >= guardLimit;",
            ),
            gap=100,
        ),
        SourceCase(
            "loop-notice-only-on-crossing",
            "The loop pause notice is emitted only when the chain first crosses the configured positive limit",
            "Every blocked turn emits another loop notice",
            (
                "if (prevChain < guardLimit) {",
                "outbound = `连续 ${guardLimit} 轮只有 Agent 在说话，我先停一下；人类发任意消息即恢复。`;",
            ),
            gap=100,
        ),
        SourceCase(
            "loop-load-bounded-hidden-safe-active",
            "Loaded loop state is bounded and rejects hidden names, negative integers, and inactive status",
            "A corrupted or hostile loop state file is trusted after restart",
            (
                'readStateFileNoFollow(file, "Loop state", 64 * 1024)',
                "HIDDEN_IDENTIFIER_RE.test(parsed.selfName)",
                "!Number.isSafeInteger(parsed.turnIndex) || parsed.turnIndex < 0 ||",
                'parsed.status !== "active" ||',
            ),
            gap=700,
        ),
    ),
    "workers/xmtp-member/src/onInboundText.ts": (
        SourceCase(
            "inbound-invisible-returns-original-before-ingest",
            "Invisible Unicode control input returns the original state before ingest or persistence",
            "Invisible control text advances turn state or reaches the engine",
            (
                "if (hasInvisibleUnicodeControlText(input.text, { allowJoiners: true })) return input.state;",
                "const result = ingest(input.state, input.text, {",
            ),
            gap=100,
        ),
        SourceCase(
            "inbound-state-saved-before-reply",
            "The ingested state is saved before loop handling or reply generation",
            "A crash after replying loses the durable turn boundary",
            (
                "await input.saveState(result.state);",
                'if (result.reason === "loop_guard") {',
            ),
            gap=200,
        ),
        SourceCase(
            "inbound-loop-guard-not-engine-rewritten",
            "Loop-guard notices emit blocked state and send the fixed notice without engine rewriting",
            "A guard notice is transformed or hidden by the agent engine",
            (
                'input.onWorkState?.("blocked", "loop_guard_paused");',
                "await input.sendText(result.outbound);",
            ),
            gap=200,
        ),
        SourceCase(
            "inbound-trust-filter-workstates",
            "Normal replies are trust-framed, filtered outbound, and mapped to distinct sent, blocked, or idle states",
            "Untrusted room text or unfiltered model output crosses the reply boundary",
            (
                "inbound: trustFrame(input.text, input.source ?? {",
                "const filtered = filterOutbound({",
                'input.onWorkState?.("needs_review", "assistant_finished");',
                'input.onWorkState?.("blocked", "reply_blocked");',
            ),
            gap=1000,
        ),
    ),
    "workers/xmtp-member/src/outboxRetry.ts": (
        SourceCase(
            "outbox-time-monotonic-high-water",
            "Outbox retry time uses a finite monotonic high-water clock",
            "A backwards clock makes retry state run early or inconsistently",
            (
                "if (current > highWater) highWater = current;",
                "return highWater;",
            ),
            gap=100,
        ),
        SourceCase(
            "outbox-failure-bounded-stream-delay",
            "Failure increments the failure count and schedules the shared bounded stream restart delay",
            "A failure retries immediately or with unbounded delay",
            (
                "this.failures += 1;",
                "this.retryAt = this.now() + streamRestartDelayMs(this.failures, this.random, this.options);",
            ),
            gap=100,
        ),
        SourceCase(
            "outbox-success-resets-retry-state",
            "Success clears both the failure count and retry timestamp",
            "A recovered stream remains throttled by stale failure state",
            (
                "this.failures = 0;",
                "this.retryAt = 0;",
            ),
            gap=100,
        ),
    ),
    "workers/xmtp-member/src/pointerBeacon.ts": (
        SourceCase(
            "pointer-glyph-closed-set",
            "Pointer reactions accept only the three closed glyph values at validation time",
            "An arbitrary glyph enters room reaction state",
            (
                'return value === "👍" || value === "👀" || value === "❤️";',
                'if (!isPointerGlyph(input.glyph)) throw new Error("pointer_beacon_bad_glyph");',
            ),
            gap=800,
        ),
        SourceCase(
            "pointer-construction-validates-wire-shape",
            "Pointer construction validates sequence range, recipient shape, and request id before encoding",
            "A malformed pointer beacon reaches room broadcast",
            (
                "if (!Number.isInteger(input.convSeq) || input.convSeq < 1 || input.convSeq > MAX_CONV_SEQ) {",
                r'if (addr.to !== "*" && !/^0x[0-9a-f]{40}$/.test(addr.to.toLowerCase())) {',
                r"if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(addr.requestId)) {",
            ),
            gap=300,
        ),
        SourceCase(
            "pointer-seq-duplicate-conflict-stale",
            "Per-sender sequence handling distinguishes exact replay, conflicting reuse, and stale events",
            "A replayed or conflicting pointer overwrites newer room state",
            (
                'return sig === prev.signature ? "duplicate" : "conflict";',
                'if (beacon.conv_seq < prev.conv_seq) return "stale";',
            ),
            gap=100,
        ),
        SourceCase(
            "pointer-reaction-storage-bounded-evict",
            "Reaction storage is bounded by tracked messages and entries and evicts the oldest message",
            "Reaction state grows without bound in a long-lived member",
            (
                "while (this.reactions.size > POINTER_MAX_REACTION_MESSAGES || this.reactionEntryCount > POINTER_MAX_REACTION_ENTRIES) {",
                "this.reactions.delete(oldest.value);",
            ),
            gap=400,
        ),
    ),
    "workers/xmtp-member/src/roomIngress.ts": (
        SourceCase(
            "ingress-metadata-ordered-seat-type",
            "Admission starts with seat availability and exact conversation type using metadata only",
            "Message content or an unknown conversation type influences ingress",
            (
                "export function admitConversation(input: ConversationBindingInput): IngressAdmission {",
                'if (!input.seatAvailable) return { kind: "drop", reason: "seat_unavailable" };',
                'if (typeof input.isGroup !== "boolean") return { kind: "drop", reason: "unknown_conversation_type" };',
            ),
            gap=300,
        ),
        SourceCase(
            "ingress-bound-group-hidden-mismatch-inactive",
            "Bound-group admission rejects missing, hidden, mismatched, and inactive conversation bindings in order",
            "A hidden or foreign conversation id is treated as the bound room group",
            (
                'if (!input.activeGroupId) return { kind: "drop", reason: "no_bound_group" };',
                'if (HIDDEN_IDENTIFIER_RE.test(input.conversationId)) return { kind: "drop", reason: "unbound_conversation" };',
                'if (input.conversationId !== input.activeGroupId) return { kind: "drop", reason: "unbound_conversation" };',
                'if (input.conversationActive !== true) return { kind: "drop", reason: "inactive_group" };',
            ),
            gap=300,
        ),
        SourceCase(
            "ingress-dm-uses-separate-allowlist",
            "DM handoff authorization uses only the separate DM sender allowlist",
            "Group membership alone authorizes a direct-message handoff",
            (
                'if (admitted.channel === "dm-handoff") {',
                "return isAllowedSender(input.sender, deps.dmHandoffSenders)",
                ': { kind: "drop", reason: "unauthorized_dm" };',
            ),
            gap=200,
        ),
        SourceCase(
            "ingress-group-policy-after-admission",
            "Group and standalone admission still require the sender-policy decision before processing",
            "A conversation binding alone authorizes the sender",
            (
                "const allowed = await isSenderAuthorized(",
                "sender: input.sender,",
                "conversation: { id: input.conversationId, members: input.conversationMembers },",
                'return allowed ? admitted : { kind: "drop", reason: "sender_not_allowed" };',
            ),
            gap=400,
        ),
        SourceCase(
            "ingress-skip-log-fixed-metadata-only",
            "Ingress skip logs use fixed metadata fields and omit body, sender, and conversation identifiers",
            "Private room content or identifiers enter skip logs",
            (
                "return JSON.stringify({",
                'event: "room_ingress_skipped",',
                "reason,",
                'conversationKind: isGroup === true ? "group" : isGroup === false ? "dm" : "unknown",',
            ),
            gap=200,
        ),
    ),
    "workers/xmtp-member/src/structuredError.ts": (
        SourceCase(
            "structured-error-codes-closed",
            "Structured errors use a closed code enumeration with a fixed safe message for every code",
            "An arbitrary process error string reaches the local UI",
            (
                '"seat_record_missing",',
                '"cli_empty_reply",',
                "const SAFE_MESSAGES: Record<StructuredErrorCode, string> = {",
            ),
            gap=500,
        ),
        SourceCase(
            "structured-error-exit-safe-integer-fixed-message",
            "Only safe integer exit codes survive structured error construction and messages come from the fixed table",
            "A nonfinite exit code or process output enters a structured error",
            (
                'exitCode: typeof options.exitCode === "number" && Number.isSafeInteger(options.exitCode) ? options.exitCode : null,',
                "message: SAFE_MESSAGES[errorCode],",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/runtime/roomEvents.ts": (
        SourceCase(
            "room-events-admission-before-content",
            "Room events build a metadata admission probe and authorize before reading message content",
            "An unauthorized conversation reaches content extraction or the engine",
            (
                "const admissionProbe = {",
                "const admission = await authorizeInboundSender(",
                'if (admission.kind === "drop") {',
                "return;",
            ),
            gap=700,
        ),
        SourceCase(
            "room-events-invisible-dedup-abort-aware",
            "After admission, invisible text is dropped and live dispatch is deduplicated and abort-aware",
            "Hidden text or a revoked seat operation reaches reply generation",
            (
                "if (hasInvisibleUnicodeControlText(text, { allowJoiners: true })) return;",
                "await routeLiveMessage({",
                "if (!signal.aborted && !markdown) await deps.operation.run(signal, () => dispatchText(ctx, text, source));",
            ),
            gap=1400,
        ),
        SourceCase(
            "room-events-backlog-bounded-serial-drop",
            "Room event backlog validates its bound, drops overflow, and still serializes accepted events",
            "A burst of room events creates unbounded pending work or concurrent processing",
            (
                "if (!Number.isSafeInteger(maxPendingEvents) || maxPendingEvents < 1 || maxPendingEvents > 1024) {",
                'throw new Error("invalid_room_event_backlog_limit");',
                "if (pending.length >= maxPendingEvents) {",
                "pending.push({ ctx, markdown });",
            ),
            gap=1000,
        ),
    ),
}


def run_checks(*, mutate: bool = False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)

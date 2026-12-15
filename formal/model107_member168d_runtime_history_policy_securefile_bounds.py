"""Wave 168D member runtime, history, policy, and secure file boundaries."""

from model67util import SourceCase, run_source_cases

MODEL = "wave170a-member168d-runtime-history-policy-securefile-boundary"

SOURCE_CASES = {
    "workers/xmtp-member/src/runtime/config.ts": (
        SourceCase(
            "runtime-room-dot-segments",
            "Hub room identifiers reject standalone dot segments",
            "A dot segment can change the meaning of the binding URL path",
            (
                "if (value === \".\" || value === \"..\") return false;",
            ),
        ),
        SourceCase(
            "runtime-origin-exact-shape",
            "The runtime validates Hub origins with the shared origin parser",
            "The runtime accepts URL syntax outside the shared origin contract",
            (
                "if (!isHttpOrigin(value)) return false;\n"
                "    const url = new URL(value);",
            ),
        ),
        SourceCase(
            "runtime-name-validation",
            "Both configured self-name and participant text reject hidden characters",
            "An invisible character alters the configured identity used for turns",
            (
                "for (const value of [env.XMTP_SELF_NAME, env.XMTP_PARTICIPANTS]) {",
                "if (value !== undefined && HIDDEN_IDENTIFIER_RE.test(value)) throw new Error(\"invalid_member_identity\");",
            ),
            gap=300,
        ),
        SourceCase(
            "runtime-env-origin-validation",
            "The resolved Hub environment origin is validated before exposure in runtime config",
            "A primary or fallback environment value supplies an invalid Hub origin",
            (
                "const hubBaseUrl = env.HUB_BASE_URL || env.MAPR_HUB_URL || undefined;",
                "if (hubBaseUrl !== undefined && !validHubBindingOrigin(hubBaseUrl)) throw new Error(\"invalid_hub_base_url\");",
            ),
            gap=300,
        ),
        SourceCase(
            "runtime-env-token-validation",
            "The resolved Hub environment token is validated before exposure in runtime config",
            "A primary or fallback environment token bypasses validation",
            (
                "const hubToken = env.HUB_TOKEN || env.MAPR_AGENT_TOKEN || undefined;",
                "if (hubToken !== undefined && !validHubBindingToken(hubToken)) throw new Error(\"invalid_hub_token\");",
            ),
            gap=300,
        ),
        SourceCase(
            "runtime-binding-room-validation",
            "Binding validates its room ID before building the request",
            "A malformed room identifier reaches the binding request",
            (
                "if (!validHubRoomId(hubRoomId)) throw new Error(\"invalid_hub_room_id\");",
            ),
        ),
        SourceCase(
            "runtime-binding-group-validation",
            "Binding validates the group ID before sending it to the Hub",
            "An invalid group identifier reaches the Hub request",
            (
                "if (!XMTP_GROUP_ID_RE.test(groupId)) throw new Error(\"invalid_xmtp_group_id\");",
            ),
        ),
        SourceCase(
            "runtime-binding-credentials",
            "Binding validates its token and origin before choosing the fetch implementation",
            "The binding sends credentials before validating token and origin",
            (
                "if (!validHubBindingToken(hubToken)) throw new Error(\"invalid_hub_token\");\n"
                "  if (!validHubBindingOrigin(hubBaseUrl)) throw new Error(\"invalid_hub_base_url\");",
                "const fetchImpl = options.fetchImpl ?? fetch;",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/runtime/lease.ts": (
        SourceCase(
            "lease-shutdown-before-fetch",
            "A guarded fetch checks lifetime cancellation when the runtime is stopping",
            "A scoped operation starts a fetch during shutdown",
            (
                "const guardedFetch: typeof fetch = (input, init) => {\n"
                "    if (stopping) lifetime.signal.throwIfAborted();",
            ),
        ),
        SourceCase(
            "lease-request-signal",
            "Guarded fetch preserves a Request signal when init leaves it unspecified",
            "Cancellation carried by the Request is dropped",
            (
                "if (init?.signal === undefined && input instanceof Request) init = { ...init, signal: input.signal };",
            ),
        ),
        SourceCase(
            "lease-combined-signal",
            "Guarded fetch combines scoped operation and caller cancellation",
            "A caller or seat abort has no effect on the outgoing request",
            (
                "signal.throwIfAborted();\n"
                "    return fetch(input, { ...init, signal: init?.signal ? AbortSignal.any([signal, init.signal]) : signal });",
            ),
        ),
        SourceCase(
            "lease-shutdown-signal-priority",
            "Shutdown overrides the exposed operation signal",
            "A stale operation signal appears usable after shutdown starts",
            (
                "operationSignal: () => stopping ? lifetime.signal : operationSignal(),",
            ),
        ),
        SourceCase(
            "lease-shutdown-aborts-lifetime",
            "Beginning shutdown immediately aborts the lifetime signal",
            "Stopping is set but lifetime consumers remain active",
            (
                "markStopping: () => {\n"
                "      stopping = true;\n"
                "      lifetime.abort();",
            ),
        ),
    ),
    "workers/xmtp-member/src/runtime/roomEvents.ts": (
        SourceCase(
            "room-events-load-current-state",
            "Inbound text starts from the current loop state",
            "A stale loop state is used for a new live turn",
            (
                "await onInboundText({\n"
                "        state: deps.loopState(),",
            ),
        ),
        SourceCase(
            "room-events-save-before-publish",
            "The persisted next loop state becomes the in-memory state only after saving succeeds",
            "A failed save still advances runtime loop state",
            (
                "saveState: async (nextState: LocalLoopState) => {\n"
                "          await saveLoopState(deps.statePath, nextState);\n"
                "          deps.setLoopState(nextState);",
            ),
        ),
        SourceCase(
            "room-events-check-signal-at-send",
            "A live reply checks the operation signal immediately before sending",
            "A canceled operation sends a reply",
            (
                "deps.operationSignal().throwIfAborted();\n"
                "          await ctx.conversation.sendText(body);",
            ),
        ),
        SourceCase(
            "room-events-inbound-envelope-fence",
            "Envelope-prefixed text is excluded before normal inbound processing",
            "Envelope text enters the ordinary model input path",
            (
                "if (text.startsWith(ENVELOPE_PREFIX)) return;",
                "await onInboundText({",
            ),
            gap=300,
        ),
    ),
    "workers/xmtp-member/src/roomHistorySync.ts": (
        SourceCase(
            "history-poison-future-bound",
            "A poison timestamp over the skew budget cannot advance the cursor",
            "Malformed future data moves the paging watermark forward",
            (
                "if (candidate !== null && Number(candidate / 1_000_000n) - nowMs > MAX_HISTORY_CLOCK_SKEW_MS) return pageMaxNs;",
            ),
        ),
        SourceCase(
            "history-poison-preserve-no-candidate",
            "A poison record without a candidate preserves the current watermark",
            "An unparseable timestamp clears the page cursor",
            (
                "if (candidate === null) return pageMaxNs;",
            ),
        ),
        SourceCase(
            "history-poison-preserve-max",
            "A poison timestamp candidate cannot lower the current page maximum",
            "A lower poison candidate rewinds the page cursor",
            (
                "return pageMaxNs === null || candidate >= pageMaxNs ? candidate : pageMaxNs;",
            ),
        ),
        SourceCase(
            "history-poison-dedupe",
            "A poison item is marked as seen before its cursor decision",
            "A malformed item is processed again in a later page",
            (
                "seenIds.add(item.id);\n"
                "  const advanced = poisonCursorNs(item, pageMaxNs, nowMs);",
            ),
        ),
        SourceCase(
            "history-poison-preserve-id",
            "An unchanged poison watermark keeps its current cursor ID",
            "A rejected poison record replaces the cursor ID",
            (
                "return { pageMaxNs: advanced, pageMaxId: advanced === pageMaxNs ? pageMaxId : item.id };",
            ),
        ),
        SourceCase(
            "history-page-limit",
            "History sync validates the per-page fetch limit",
            "An unsafe history page size reaches the SDK",
            (
                "if (!Number.isSafeInteger(pageLimit) || pageLimit < 1 || pageLimit > 500) throw new Error(\"invalid_history_page_limit\");",
            ),
        ),
        SourceCase(
            "history-max-pages",
            "History sync validates the page budget",
            "A malformed or unbounded page count drives the fetch loop",
            (
                "if (!Number.isSafeInteger(maxPages) || maxPages < 1 || maxPages > 100) throw new Error(\"invalid_history_max_pages\");",
            ),
        ),
        SourceCase(
            "history-resume-cursor-id",
            "A resume starts with the persisted cursor message in the dedupe set",
            "The cursor item is restored a second time",
            (
                "const seenIds = new Set<string>(prior ? [prior.messageId] : []);",
            ),
        ),
        SourceCase(
            "history-request-watermark",
            "History fetches forward with the current time watermark and page cap",
            "Paging requests ignore the lower timestamp or limit",
            (
                "const batch = await deps.conversation.messages({ limit:fetchLimit, direction:0, sentAfterNs:afterNs });",
            ),
        ),
        SourceCase(
            "history-reject-oversized-response",
            "History rejects batches larger than the requested cap before processing records",
            "An oversized SDK response bypasses the page budget",
            (
                "if(batch.length>fetchLimit)throw new Error(\"invalid_history_batch_size\");\n"
                "    if(!batch.length)break;scanned+=batch.length;",
            ),
        ),
        SourceCase(
            "history-propagate-unrelated-errors",
            "History skips only recognized malformed timestamp errors",
            "An unrelated history failure is hidden as a poison timestamp",
            (
                "catch(e){if(!isPoisonTs(e))throw e;",
            ),
        ),
        SourceCase(
            "history-page-order",
            "History checks each valid timestamp against page ordering before recording the maximum",
            "A disordered page drives cursor selection unchecked",
            (
                "prevIn=checkHistoryPageOrder(prevIn,ns);\n"
                "      if (pageMaxNs === null || ns >= pageMaxNs) {",
            ),
        ),
        SourceCase(
            "history-reject-before-watermark",
            "A history entry older than the requested watermark cannot be restored",
            "A stale SDK entry reenters the inbox",
            (
                "if (afterNs !== undefined && ns < afterNs) continue;",
                "pageRestored.push(",
            ),
            gap=400,
        ),
        SourceCase(
            "history-nonconversation-items",
            "History filters self messages, nontext content, and envelopes before extracting text",
            "A self or protocol message is restored as conversation text",
            (
                "if (item.senderInboxId === deps.selfInboxId || typeof item.content !== \"string\" || deps.isEnvelope(item.content)) continue;\n"
                "      const extracted = roomTextForProcessing(item.content);",
            ),
        ),
        SourceCase(
            "history-cancel-before-inbox-restore",
            "History checks cancellation before persisting messages and their cursor",
            "A canceled history operation advances durable inbox state",
            (
                "throwIfHistorySyncAborted(deps.signal);\n"
                "      await deps.inbox.restore(pageRestored, { syncCursor: { sentAtNs: String(pageMaxNs), messageId: pageMaxId } });",
            ),
        ),
        SourceCase(
            "history-tie-budget",
            "Tied history timestamps can grow the request only up to the tie cap",
            "A timestamp tie triggers unbounded pagination growth",
            (
                "if (fetchLimit >= MAX_HISTORY_TIE_FETCH_LIMIT) throw new Error(\"history_timestamp_tie_overflow\");\n"
                "      fetchLimit = Math.min(MAX_HISTORY_TIE_FETCH_LIMIT, Math.max(fetchLimit + 1, fetchLimit * 2));",
            ),
        ),
        SourceCase(
            "history-watermark-monotone",
            "The next SDK lower bound never moves before the previous lower bound",
            "A stale page rewinds the resume watermark",
            (
                "const previousAfterNs = afterNs ?? 0n;\n"
                "    afterNs = (pageMaxNs ?? 0n) - 1n;\n"
                "    if (afterNs < previousAfterNs) afterNs = previousAfterNs;",
            ),
        ),
    ),
    "workers/xmtp-member/src/roomInbox.ts": (
        SourceCase(
            "inbox-retention-cutoff",
            "Only messages at or after the cutoff with finite timestamps remain",
            "An invalid or expired inbox record is retained",
            (
                "const sentAt = Date.parse(item.message.source.sentAt);\n"
                "      return Number.isFinite(sentAt) && sentAt >= cutoff;",
            ),
        ),
        SourceCase(
            "inbox-retention-two-limits",
            "Retained messages fit both message retention and dedupe budgets",
            "A retained message cannot be represented in the dedupe budget",
            (
                "const messageLimit = Math.min(this.retentionMessages, this.dedupeLimit);\n"
                "    while (this.messages.length > messageLimit) this.messages.shift();",
            ),
        ),
        SourceCase(
            "inbox-retention-base-cursor",
            "The base cursor follows the oldest retained message or the next insertion cursor",
            "A trimmed cursor still points into evicted history",
            (
                "while (this.messages.length > messageLimit) this.messages.shift();\n"
                "    this.baseCursor = this.messages[0]?.seq ?? this.nextCursor;",
            ),
        ),
        SourceCase(
            "inbox-retention-preserve-dedupe",
            "Dedupe pruning retains the identifiers of currently retained messages",
            "A retained message loses its dedupe identity and can be added again",
            (
                "const retainedIds = new Set(this.messages.map(({ id }) => id));\n"
                "      for (const id of this.ids.keys()) {\n"
                "        if (!retainedIds.has(id)) this.ids.delete(id);",
            ),
        ),
        SourceCase(
            "inbox-retention-stop-at-budget",
            "Dedupe pruning stops once the configured budget is satisfied",
            "Extra dedupe identifiers are removed after the budget is met",
            (
                "if (this.ids.size <= this.dedupeLimit) break;",
            ),
        ),
        SourceCase(
            "inbox-retention-change-persisted",
            "A change to message or ID retention marks state for rewriting",
            "Dedupe-only pruning is lost after restart",
            (
                "const changed = this.messages.length !== beforeMessages || this.ids.size !== beforeIds;\n"
                "    if (changed) this.retentionPruned = true;",
            ),
        ),
    ),
    "workers/xmtp-member/src/roomText.ts": (
        SourceCase(
            "attachment-id-exact",
            "Inline attachment IDs reject hidden characters",
            "Hidden text participates in attachment identity",
            (
                "if (HIDDEN_IDENTIFIER_RE.test(attachment.id)) return false;",
            ),
        ),
        SourceCase(
            "attachment-size-bound",
            "Inline attachment byte counts are bounded safe integers",
            "A malformed length participates in attachment decoding",
            (
                "if (typeof attachment.byteSize !== \"number\" || !Number.isSafeInteger(attachment.byteSize) ||\n"
                "      attachment.byteSize < 0 || attachment.byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) return false;",
            ),
        ),
        SourceCase(
            "attachment-timestamp-strict",
            "A supplied inline attachment timestamp must pass strict parsing",
            "A malformed attachment timestamp reaches processing",
            (
                "if (attachment.createdAt !== undefined &&\n"
                "      (typeof attachment.createdAt !== \"string\" || strictIsoTimestampMs(attachment.createdAt) === null)) return false;",
            ),
        ),
    ),
    "workers/xmtp-member/src/senderPolicy.ts": (
        SourceCase(
            "sender-roster-monotonic-eviction",
            "Sender authorization evicts a roster at its monotonic deadline",
            "A wall-clock rollback keeps an expired roster eligible",
            (
                "if (entry && performance.now() >= (this.rosterExpiry.get(entry.members) ?? 0)) {\n"
                "      this.cache.delete(key);\n"
                "      entry = undefined;",
            ),
        ),
        SourceCase(
            "sender-force-refresh-skips-cache",
            "Forced refresh cannot accept a cached sender or use stale fallback",
            "Revocation revalidation accepts an old roster",
            (
                "if (!opts.forceRefresh && staleSnapshot?.members.has(sender)) return true;",
                "const fresh = await this.refresh(key, group, !opts.forceRefresh && staleSnapshot !== undefined);",
            ),
            gap=300,
        ),
        SourceCase(
            "sender-stale-epoch-check",
            "A failed refresh considers stale data only while its epoch remains current",
            "Invalidating a group still leaves its failed refresh eligible to restore stale data",
            (
                "if (staleOk && stale && this.epoch(key) === gen) {",
            ),
        ),
        SourceCase(
            "sender-stale-restore-required",
            "A failed refresh returns stale members only when restoration succeeds",
            "An expired or superseded stale roster still authorizes a sender",
            (
                "const restored = this.restoreStaleOnFailure(key, stale, version);\n"
                "        if (restored) return members;\n"
                "      }\n"
                "      return new Set<string>();",
            ),
        ),
        SourceCase(
            "sender-fresh-cache-version",
            "Only the current refresh may cache a nonempty roster",
            "A superseded refresh installs an old roster",
            (
                "if (this.refreshVersions.get(key) === version && members.size > 0) {",
            ),
        ),
        SourceCase(
            "sender-fresh-deadline",
            "A freshly cached roster gets a monotonic TTL",
            "A fresh cache entry has no monotonic expiry",
            (
                "this.cache.set(key, { at: Date.now(), members });\n"
                "        this.rosterExpiry.set(members, performance.now() + this.ttlMs);",
            ),
        ),
        SourceCase(
            "sender-fresh-return-version",
            "Fresh refresh results require the same epoch and refresh version to reach the caller",
            "A refresh superseded by another operation still authorizes using its own results",
            (
                "if (this.epoch(key) === gen) {",
                "if (this.refreshVersions.get(key) === version) return members;",
            ),
            gap=650,
        ),
        SourceCase(
            "sender-stale-wall-deadline",
            "Stale restoration still requires a live wall-clock snapshot",
            "An expired wall-clock roster enters stale grace",
            (
                "if (Date.now() - stale.at >= this.ttlMs) return;",
            ),
        ),
        SourceCase(
            "sender-stale-version",
            "Stale restoration rejects a superseded refresh version",
            "A stale recovery installs an obsolete refresh result",
            (
                "if (this.refreshVersions.get(key) !== version) return;",
            ),
        ),
        SourceCase(
            "sender-stale-monotonic-deadline",
            "Stale restoration requires a live monotonic deadline",
            "A transient refresh failure revives a monotonic-expired roster",
            (
                "const monotonicNow = performance.now();\n"
                "    if (monotonicNow >= expiry) return;",
            ),
        ),
        SourceCase(
            "sender-stale-grace-capped",
            "Stale grace expires within half a TTL and never beyond the original monotonic deadline",
            "Repeated refresh errors extend cached roster authority",
            (
                "this.rosterExpiry.set(stale.members, Math.min(expiry, monotonicNow + this.ttlMs / 2));",
            ),
        ),
        SourceCase(
            "sender-revocation-recheck",
            "Sender authorization rechecks the group's epoch after asynchronous revocation removal",
            "An invalidation during revocation removal still produces an allow decision",
            (
                "await deps.revoked.remove(sender, conversationId);\n"
                "    if (deps.groupMembers.epoch(conversationId) !== epochBefore) return false;",
            ),
        ),
    ),
    "workers/xmtp-member/src/turnPolicy.ts": (
        SourceCase(
            "turn-hidden-mention-boundary",
            "Hidden identifier characters are replaced before mention detection while whitespace delimiters remain",
            "Hidden characters alter matching at a mention boundary",
            (
                "const text = input.text.replace(new RegExp(HIDDEN_IDENTIFIER_RE, \"gu\"), (char) => /[\\t\\r\\n]/.test(char) ? char : \"_\");",
                "isSelfDirectlyMentioned(text, trimmedSelf, participants, peerNames)",
            ),
            gap=300,
        ),
        SourceCase(
            "turn-safe-index-required",
            "Round-robin replies require a nonnegative safe integer index",
            "Invalid turn state falls back to the first configured participant",
            (
                "if (participants.length > 0 && Number.isSafeInteger(turnIndex) && turnIndex >= 0) {",
            ),
        ),
    ),
    "workers/xmtp-member/src/policy.ts": (
        SourceCase(
            "policy-canonical-actor",
            "Policy allow entries use canonical lowercase hexadecimal addresses",
            "A malformed allow key survives policy normalization",
            (
                "const actor = address.toLowerCase();\n"
                "      if (!/^0x[0-9a-f]{40}$/.test(actor)) continue;",
            ),
        ),
        SourceCase(
            "policy-ambiguous-actor",
            "Repeated canonical actors lose their grant",
            "A duplicate mixed-case entry changes the effective grant",
            (
                "if (seen.has(actor)) {\n"
                "        delete allow[actor];\n"
                "        continue;\n"
                "      }\n"
                "      seen.add(actor);",
            ),
        ),
        SourceCase(
            "policy-scope-shape",
            "Policy allow scopes are normalized from string elements only",
            "A nonstring element becomes a normalized grant",
            (
                "if (Array.isArray(scopes)) {",
                ".filter((s): s is string => typeof s === \"string\")\n"
                "          .map((s) => normalizeScope(s));",
            ),
            gap=300,
        ),
        SourceCase(
            "policy-known-scope-required",
            "Unknown scopes are denied before scope-specific exceptions apply",
            "An unrecognized scope passes constraint validation",
            (
                "if (!known) return denied;\n"
                "  if (scope === \"task.run\") {",
            ),
        ),
        SourceCase(
            "policy-exact-range-cap",
            "Constraint evaluation denies unsafe or out-of-range policy day caps",
            "A malformed policy cap weakens range authorization",
            (
                "if (!Number.isSafeInteger(policy.max_range_days) || policy.max_range_days < 1 || policy.max_range_days > 31) return denied;",
            ),
        ),
        SourceCase(
            "policy-inclusive-range-cap",
            "Scope ranges count both endpoints against the configured cap",
            "A request reads one more day than the approved range",
            (
                "const days = (to - from) / DAY_MS + 1;\n"
                "  if (days > policy.max_range_days) return denied;",
            ),
        ),
    ),
    "workers/xmtp-member/src/secureFile.ts": (
        SourceCase(
            "secure-file-fatal-utf8",
            "Bounded state reads decode UTF-8 in fatal mode",
            "Invalid state bytes silently become replacement characters",
            (
                "const decoder = new TextDecoder(\"utf-8\", { fatal: true, ignoreBOM: true });",
            ),
        ),
        SourceCase(
            "secure-file-partial-opt-in",
            "Recovery is limited to opt-in reads of an unterminated record",
            "A corrupt completed record is silently recovered",
            (
                "if (recoverPartialLine && bytes.at(-1) !== 0x0a) {",
            ),
        ),
        SourceCase(
            "secure-file-partial-prefix",
            "Recovery strictly decodes the complete-line prefix and marks the removed tail",
            "Bad bytes in completed records are hidden or the tail is lost without a rewrite marker",
            (
                "return decoder.decode(bytes.subarray(0, bytes.lastIndexOf(0x0a) + 1)) + \"\\ufffd\";",
            ),
        ),
        SourceCase(
            "secure-file-corruption-error",
            "UTF-8 errors outside successful tail recovery fail the read",
            "A corrupt state file returns usable text",
            (
                "throw new Error(`${label} has invalid UTF-8; refusing to load`);",
            ),
        ),
        SourceCase(
            "secure-file-nofollow-read",
            "State reads open the file with no-follow semantics",
            "A state filename symlink is opened for reading",
            (
                "handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW);",
            ),
        ),
        SourceCase(
            "secure-file-parent-link",
            "The immediate state parent is checked for symlink status before reading",
            "A state file is read through a symlinked parent directory",
            (
                "if ((await lstat(path.dirname(file))).isSymbolicLink()) throw new Error(\"state directory is a symlink\");\n"
                "    const st = await handle.stat();",
            ),
        ),
        SourceCase(
            "secure-file-regular-open-inode",
            "Secure state reads check that the opened inode is a regular file",
            "A nonregular file reaches state reading",
            (
                "const st = await handle.stat();\n"
                "    if (!st.isFile()) throw new Error(`${label} is not a regular file; refusing to load`);",
            ),
        ),
        SourceCase(
            "secure-file-private-mode",
            "Private state reads reject group or world permission bits",
            "A state file with broader access qualifies as private",
            (
                "if (options.requirePrivate && (st.mode & 0o077)) throw new Error(",
            ),
        ),
        SourceCase(
            "secure-file-bounded-growth",
            "The bounded reread rejects size overrun or inconsistent nonempty snapshots",
            "A growing or truncated file returns unverified bytes",
            (
                "if (grownTotal > maxBytes || (st.size > 0 && grownTotal > st.size) || grownTotal < st.size) throw new Error(",
            ),
        ),
        SourceCase(
            "secure-file-grown-fatal-decode",
            "A bounded reread uses the same UTF-8 decoder and recovery option",
            "The reread branch bypasses UTF-8 validation",
            (
                "return decodeStateFileUtf8(grown.subarray(0, grownTotal), label, options.recoverPartialLine);",
            ),
        ),
        SourceCase(
            "secure-file-initial-fatal-decode",
            "A bounded initial read uses the configured UTF-8 recovery mode",
            "The initial buffer bypasses strict decoding",
            (
                "return decodeStateFileUtf8(bytes.subarray(0, bytesRead), label, options.recoverPartialLine);",
            ),
        ),
    ),
    "workers/xmtp-member/src/boundedJsonl.ts": (
        SourceCase(
            "jsonl-tail-recovery-opt-in",
            "Bounded JSONL explicitly enables incomplete final line recovery",
            "A torn final record prevents loading valid completed JSONL records",
            (
                "return readStateFileNoFollowWithLimit(file, label, DEFAULT_STATE_FILE_MAX_BYTES, { recoverPartialLine: true });",
            ),
        ),
    ),
    "workers/xmtp-member/src/inviteRegistration.ts": (
        SourceCase(
            "invite-call-valid-origin",
            "A Hub invite request validates the origin before sending it",
            "A non-origin base is used to send an invite request",
            (
                "if (!isHttpOrigin(base)) return { status: 0, body: null };",
                "res = await fetchImpl(",
            ),
            gap=300,
        ),
        SourceCase(
            "invite-input-length-and-text",
            "Invite input length and hidden characters are checked before trimming",
            "Oversized or invisible URL text reaches invite parsing",
            (
                "if (raw.length > 2048 || HIDDEN_IDENTIFIER_RE.test(raw)) throw new Error(\"invalid_invite_url\");\n"
                "  const s = raw.trim();",
            ),
        ),
        SourceCase(
            "invite-url-authority",
            "Invite URLs require a valid authority and no fragment",
            "The invite URL admits an invalid authority or fragment",
            (
                "if (!authority || !isHttpOrigin(authority) || url.hash) throw new Error(\"invalid_invite_url\");",
            ),
        ),
        SourceCase(
            "invite-url-single-token",
            "Invite URLs reject multiple token parameters across both aliases",
            "Conflicting invite token parameters are silently prioritized",
            (
                "const tokens = [...url.searchParams.getAll(\"invite\"), ...url.searchParams.getAll(\"token\")];",
                "if (tokens.length > 1 || (tokens.length === 1 && !INVITE_TOKEN_RE.test(tokens[0]))) {",
            ),
            gap=300,
        ),
        SourceCase(
            "invite-challenge-size-and-grammar",
            "A registration challenge has bounded length and strict token and nonce syntax",
            "Ambiguous challenge fields reach registration signing",
            (
                "if (message.length > 512 || !INVITE_TOKEN_RE.test(expected.token) || !/^[A-Za-z0-9_-]{1,128}$/.test(expected.nonce)) return false;",
            ),
        ),
        SourceCase(
            "invite-challenge-strict-expiry",
            "Registration challenge expiry must be a valid strict ISO timestamp",
            "A timestamp with a valid-looking shape but invalid date is accepted",
            (
                "if (strictIsoTimestampMs(expiry) === null) return false;",
            ),
        ),
    ),
    "workers/xmtp-member/src/pairingCredentials.ts": (
        SourceCase(
            "pairing-reject-invalid-encoding",
            "Pairing environment reads reject UTF-8 replacement characters before returning contents",
            "Invalid decoded credential text is passed to the environment parser",
            (
                "if (contents.includes(\"\\ufffd\")) throw new Error(\"invalid_pairing_file_encoding\");\n"
                "    return { contents };",
            ),
        ),
        SourceCase(
            "pairing-rotation-ascii",
            "A replacement pairing token must be bounded printable ASCII",
            "A nonprintable or oversized credential is written to the pairing file",
            (
                "if (!isPrintableAsciiText(nextToken, 4096)) throw new Error(\"invalid_pairing_token_rotation\");",
            ),
        ),
        SourceCase(
            "pairing-rotation-token-syntax",
            "Rotation rejects characters that would alter environment-file quoting or comments",
            "A replacement token changes the interpretation of its environment value",
            (
                "if (/['\"`#]/.test(nextToken)) throw new Error(\"invalid_pairing_token_rotation\");",
            ),
        ),
        SourceCase(
            "pairing-rotation-seat-ownership",
            "Token rotation requires the stored seat to match the requested seat",
            "Rotation replaces credentials belonging to a different seat",
            (
                "if (values.get(\"MAPR_SEAT_ID\") !== seatId) return \"not_applicable\";",
            ),
        ),
        SourceCase(
            "pairing-rotation-current-token",
            "Token rotation requires the expected previous token unless already rotated",
            "A stale writer replaces the current credential",
            (
                "if (currentTokens.length > 0 && currentTokens.every((value) => value === nextToken)) return \"already_rotated\";\n"
                "    if (!currentTokens.includes(previousToken)) return \"not_applicable\";",
            ),
        ),
    ),
    "workers/xmtp-member/src/modelComplete.ts": (
        SourceCase(
            "completion-key-before-fetch",
            "Model completion validates the bearer token before constructing a request",
            "A malformed key is used to construct the model authorization header",
            (
                "if (!isPrintableAsciiText(input.apiKey, 4096)) throw new Error(\"invalid_model_api_key\");",
                "const fetchFn = input.fetchImpl ?? fetch;",
            ),
            gap=300,
        ),
        SourceCase(
            "completion-url-transport",
            "Model completion accepts only the shared HTTPS or loopback HTTP policy",
            "A model bearer is sent using an unapproved transport",
            (
                "if (!isAllowedHttpsOrLoopbackHttpUrl(input.url)) {\n"
                "    throw new Error(\"model url must be https or loopback http\");",
            ),
        ),
        SourceCase(
            "completion-no-redirect",
            "Completion requests fail on redirects",
            "A model request follows a redirect away from its validated URL",
            (
                "const res = await fetchFn(input.url, {\n"
                "    redirect: \"error\",",
            ),
        ),
        SourceCase(
            "completion-response-bounded",
            "Model completion parses the response through the bounded reader",
            "An unbounded response is parsed as model output",
            (
                "data = await readJsonResponseBounded(res);",
            ),
        ),
        SourceCase(
            "completion-text-boundary",
            "Model completion verifies response text type before truncating its bytes",
            "Nontext content is treated as model output",
            (
                "if (!data || typeof data.text !== \"string\") {",
                "return truncateUtf8Bytes(data.text);",
            ),
            gap=300,
        ),
    ),
}


def run_checks(*, mutate: bool = False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)

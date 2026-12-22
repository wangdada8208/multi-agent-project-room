"""Wave 168B backend chat delivery, WebSocket permission, and JSON/text boundaries."""

from model67util import SourceCase, run_source_cases

MODEL = "wave171a-backend168b-chat-delivery-ws-boundary"

SOURCE_CASES = {
    "backend/app/chat/delivery_service.py": (
        SourceCase(
            "validate-agent-unique-identity",
            "Delivery validation accepts only one canonical agent identity for the target slug",
            "An ambiguous or foreign agent identity can receive the task",
            (
                "unambiguous = len(matches) == 1 and matches[0].id == agent_id",
            ),
        ),
        SourceCase(
            "validate-owner-binding-permission",
            "An agent owner binding requires an active human owner or member in the task room",
            "A stale or foreign owner binding authorizes delivery",
            (
                'valid_binding = not agent or not agent.owner_user_id or (bound_owner and bound_owner.user_type == "human"',
                'and bound_owner.is_active and binding_permission and binding_permission.role in {"owner", "member"})',
            ),
            gap=300,
        ),
        SourceCase(
            "validate-source-human-room",
            "The source message must belong to the task room and come from a human sender",
            "A foreign-room or nonhuman source message authorizes delivery",
            (
                'and source and source.room_id == task.room_id and source.sender_type == "human"',
            ),
        ),
        SourceCase(
            "validate-active-hub-permission",
            "Delivery requires source-owner permission in an active hub room",
            "A revoked permission or encrypted/inactive room still receives plaintext delivery",
            (
                'and owner and owner.user_type == "human" and permission and permission.role in {"owner", "member"}',
                'and room and room.is_active and room.transport == "hub")',
            ),
            gap=300,
        ),
        SourceCase(
            "batch-single-room-lock-query",
            "Room validation uses one ordered locked room query on PostgreSQL",
            "A second unlocked room read or unordered lock can validate stale delivery rooms",
            (
                "stmt = select(Room).where(Room.id.in_(room_ids)).execution_options(populate_existing=True)",
                "stmt = stmt.order_by(Room.id).with_for_update()",
                "rows = (await db.execute(stmt)).scalars().all()",
            ),
            gap=500,
        ),
        SourceCase(
            "batch-denied-task-omitted",
            "Batch validation omits denied tasks instead of failing open",
            "A denied task remains in the validated delivery map",
            (
                "except DeliveryDenied:",
                "continue",
                "return validated",
            ),
            gap=500,
        ),
        SourceCase(
            "validate-task-denies-missing-batch-row",
            "Single-task validation fails when batch validation omitted the task",
            "A task missing from the validated map is treated as authorized",
            (
                "if task.id not in validated:",
                "raise DeliveryDenied()",
            ),
            gap=100,
        ),
        SourceCase(
            "create-binds-canonical-task-room",
            "Created deliveries bind target_room to the canonical task room",
            "A caller-controlled room becomes the delivery target",
            (
                "agent_user_id=agent_id, target_room=task.room_id",
            ),
        ),
        SourceCase(
            "offer-rejects-mismatched-task-room",
            "Offering stops before status or CAS work when delivery and task rooms differ",
            "A mismatched delivery room can dispatch the task body",
            (
                "if delivery.target_room != task.room_id:",
                "return None",
                "if task.status not in ACTIVE_STATUSES:",
            ),
            gap=300,
        ),
        SourceCase(
            "offer-cas-pending-attempt",
            "Offer dispatch is a conditional write pinned to the pending delivery and attempt",
            "A stale offer can overwrite a newer delivery attempt",
            (
                'Delivery.delivery_id == delivery.delivery_id, Delivery.state == "pending",',
                "Delivery.attempt == delivery.attempt,",
                ").values(attempt=Delivery.attempt + 1, delivered_at=stamp, updated_at=stamp))",
            ),
            gap=300,
        ),
        SourceCase(
            "offer-signals-room-in-transaction",
            "A successful offer signals its room inside the database transaction before returning the frame",
            "Room listeners can miss the committed task offer",
            (
                'await signal_in_transaction(db, "room", task.room_id)',
                'return {"v": 1, "type": "agent_task", "task_id": task.id,',
            ),
            gap=500,
        ),
        SourceCase(
            "authorize-exact-delivery-attempt-room",
            "Delivery authorization requires exact task, target room, and integer attempt equality",
            "A loosely typed or cross-room control frame mutates a delivery",
            (
                'delivery.task_id == raw.get("task_id")',
                'delivery.target_room == raw.get("target_room")',
                'type(raw.get("attempt")) is int and delivery.attempt == raw["attempt"]',
            ),
            gap=300,
        ),
        SourceCase(
            "authorize-rereads-task-room",
            "Authorization rereads the task and rejects a delivery whose target room differs",
            "A task moved or rebound after delivery creation still accepts controls",
            (
                "if task is None or task.room_id != delivery.target_room:",
                "raise DeliveryDenied()",
            ),
            gap=100,
        ),
        SourceCase(
            "finish-cas-owner-lease-attempt",
            "Finishing a delivery is a CAS pinned to owner, live lease, and attempt",
            "A stale executor can complete a delivery after losing its lease",
            (
                "Delivery.lease_owner == connection_id, Delivery.lease_until > stamp,",
                'Delivery.attempt == raw["attempt"],',
                ').values(state="completed", updated_at=stamp))',
            ),
            gap=300,
        ),
    ),
    "backend/app/chat/delivery_sweeper.py": (
        SourceCase(
            "sweeper-positive-timings",
            "The delivery sweeper requires positive interval and pass timeout values",
            "A zero or negative sweeper timing creates an unbounded loop",
            (
                "if interval <= 0 or pass_timeout <= 0:",
                'raise ValueError("Positive sweeper timings required")',
            ),
            gap=100,
        ),
        SourceCase(
            "sweeper-batch-limit-exact-int",
            "Each sweep rejects noninteger or out-of-range batch limits",
            "An unbounded lease sweep scans arbitrary numbers of rows",
            (
                "if type(limit) is not int or not 1 <= limit <= BATCH_SIZE:",
                'raise ValueError("Invalid sweep batch limit")',
            ),
            gap=100,
        ),
        SourceCase(
            "sweeper-expired-lease-joined-active-task",
            "Expired lease selection joins active tasks and orders the bounded batch deterministically",
            "Inactive tasks or unbounded unordered rows drive lease fencing",
            (
                'Delivery.state == "acked", Delivery.lease_until <= stamp,',
                "A2ATask.status.in_(ACTIVE_STATUSES),",
                ").order_by(Delivery.lease_until, Delivery.task_id).limit(limit)",
            ),
            gap=300,
        ),
        SourceCase(
            "sweeper-item-error-isolated",
            "One failed delivery is isolated and the rest of the bounded batch continues",
            "One corrupt row prevents all later lease fencing",
            (
                "except Exception as exc:",
                "if first_error is None:",
                "continue",
            ),
            gap=500,
        ),
        SourceCase(
            "sweeper-broadcast-after-commit-agent-channel",
            "Lease expiry notification goes to the agent channel only after the fencing transaction commits",
            "An uncommitted or misrouted lease notice reaches a runner",
            (
                'if agent and agent.user_type == "agent":',
                'channel = "_agent_" + slug(agent.username)',
                "await db.commit()",
                "await connection_manager.broadcast(channel, frame)",
            ),
            gap=1200,
        ),
    ),
    "backend/app/chat/room_synchronizer.py": (
        SourceCase(
            "sync-constructor-bounds",
            "Room synchronization rejects out-of-range intervals, batches, TTLs, and connection batches",
            "A malformed synchronizer configuration creates unbounded scans or presence leases",
            (
                "if not 0 < interval <= 10 or not 1 <= batch <= 100 or ttl < 2 or not 1 <= connection_batch <= 32:",
                'raise ValueError("Invalid room synchronization bounds")',
            ),
            gap=100,
        ),
        SourceCase(
            "sync-excludes-agent-channels",
            "Room presence synchronization excludes private agent channels",
            "Agent control channels enter room presence fanout",
            (
                'live = [(ws, entry) for ws, entry in list(self.manager.online.items()) if not entry[0].startswith("_agent_")]',
            ),
        ),
        SourceCase(
            "sync-expired-presence-delete-keeps-expiry-predicate",
            "Expired presence deletion keeps the lease-expiry predicate in the DELETE",
            "A concurrently renewed presence lease is deleted as stale",
            (
                "await db.execute(delete(Presence).where(Presence.connection_id.in_(stale), Presence.lease_until <= stamp))",
            ),
        ),
        SourceCase(
            "sync-replay-read-requires-hub-transport",
            "Replay reads join the room and require hub transport inside the database query",
            "A room transport change after authorization leaks encrypted history into hub replay",
            (
                "select(Message).join(Message.room).where(Message.room_id == room_id,",
                'Room.transport == "hub",',
            ),
            gap=300,
        ),
        SourceCase(
            "sync-cursor-advances-after-checked-send",
            "A socket replay cursor advances only after a checked send succeeds",
            "A failed send still advances the durable client cursor",
            (
                "if not await self.manager.send_checked(ws, frame):",
                "break",
                'state["cursor"] = frame["message"]["room_seq"]',
            ),
            gap=500,
        ),
        SourceCase(
            "sync-presence-renewal-pins-connection-room-user",
            "Presence renewal is conditional on the same connection, hub, room, user, and live lease",
            "A stale or foreign connection renews room presence",
            (
                "Presence.connection_id == cid, Presence.hub_id == self.hub_id,",
                "Presence.room_id == room_id, Presence.user_id == user_id,",
                "Presence.lease_until > stamp",
            ),
            gap=300,
        ),
    ),
    "backend/app/chat/routes.py": (
        SourceCase(
            "route-missing-room-generic-denial",
            "Message history uses the generic permission denial for an unresolved room",
            "A missing room is distinguished from a forbidden room",
            (
                "if room is None:",
                'raise PermissionDenied("No access to this room")',
            ),
            gap=100,
        ),
        SourceCase(
            "route-viewer-before-inactive-transport",
            "History checks viewer permission before inactive-room and transport branches",
            "Inactive or encrypted room facts leak before authorization",
            (
                'await require_role(room.id, current_user, db, min_role="viewer")',
                "if not room.is_active:",
                'if room.transport == "xmtp":',
            ),
            gap=300,
        ),
        SourceCase(
            "route-xmtp-empty-cursor-shape",
            "XMTP rooms return an empty stable history shape rather than hub plaintext",
            "Encrypted room plaintext enters the hub history response",
            (
                'return {"messages": [], "next_cursor": after_seq or 0, "has_more": False,',
            ),
        ),
        SourceCase(
            "route-after-aware-utc-overflow-400",
            "Legacy after timestamps must be timezone-aware and safely convertible to UTC",
            "A naive or overflowing timestamp becomes incorrect history or a server error",
            (
                "if parsed.tzinfo is None:",
                "parsed.astimezone(timezone.utc)",
                "except (ValueError, OverflowError):",
                'raise HTTPException(status_code=400, detail="Invalid after timestamp") from None',
            ),
            gap=400,
        ),
        SourceCase(
            "route-canonical-integer-query",
            "Page, limit, and after_seq must be canonical single integer query values",
            "A repeated or noncanonical pagination parameter changes history semantics",
            (
                'for key, value in (("page", page), ("limit", limit), ("after_seq", after_seq)):',
                "canonical_integer_query_value(request.query_params.getlist(key), value)",
                'raise HTTPException(status_code=422, detail=f"Invalid {key}")',
            ),
            gap=300,
        ),
        SourceCase(
            "route-cursor-read-joined-hub-transport",
            "Cursor history joins the room and requires hub transport inside the read",
            "A post-authorization transport change leaks encrypted messages through the cursor path",
            (
                "if after_seq > room.message_seq:",
                "select(Message).join(Message.room).where(",
                'Message.room_id == room.id, Room.transport == "hub",',
            ),
            gap=500,
        ),
    ),
    "backend/app/chat/service.py": (
        SourceCase(
            "service-save-rejects-xmtp-before-content",
            "Message persistence rejects XMTP rooms before any plaintext content validation or storage",
            "Encrypted room plaintext can be stored on the hub",
            (
                'if room is not None and room.transport == "xmtp":',
                "raise PlaintextStorageForbidden(room_id)",
                "if not message_text_is_clean(content):",
            ),
            gap=300,
        ),
        SourceCase(
            "service-idempotency-key-closed-alphabet",
            "Client message idempotency keys use the closed ASCII alphabet and length bound",
            "A control-bearing or overlong idempotency key reaches message storage",
            (
                're.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", client_message_id)',
            ),
        ),
        SourceCase(
            "service-postgres-lock-before-replay-read",
            "PostgreSQL idempotency takes the room lock before reading for a prior client key",
            "Concurrent retries both pass the replay existence check",
            (
                "await db.execute(select(Room.id).where(Room.id == room_id).with_for_update())",
                "previous = (await db.execute(select(Message).where(Message.room_id == room_id,",
            ),
            gap=500,
        ),
        SourceCase(
            "service-history-read-requires-hub-room",
            "The service history query requires hub room transport inside the database read",
            "A transport change after authorization returns encrypted plaintext from hub history",
            (
                'Message.room.has(Room.transport == "hub"),',
                "Message.created_at >= retention_cutoff(),",
            ),
            gap=300,
        ),
    ),
    "backend/app/chat/task_reconciler.py": (
        SourceCase(
            "reconcile-scan-lock-serializes",
            "Task reconciliation scans are serialized by the scan lock",
            "Concurrent scans interleave cursor and repair state",
            (
                "async with self.scan_lock:",
                "return await self._scan()",
            ),
            gap=100,
        ),
        SourceCase(
            "reconcile-live-registry-prunes-state",
            "Cursors, bounds, and sent entries are pruned to sockets currently in the live registry",
            "Stale socket state authorizes or repeats delivery after reregistration",
            (
                "self.cursors = {ws: cursor for ws, cursor in self.cursors.items() if ws in live_sockets}",
                "self.bounds = {ws: bound for ws, bound in self.bounds.items() if ws in live_sockets}",
            ),
            gap=300,
        ),
        SourceCase(
            "reconcile-agent-scope-includes-owned-completion",
            "Agent scan scope includes live control states and completed rows only for the same lease owner",
            "Another connection's completed delivery is replayed as control state",
            (
                'Delivery.state.in_(("pending", "canceled", "uncertain")),',
                '(Delivery.state == "completed") & (Delivery.lease_owner == connection_id)))',
            ),
            gap=300,
        ),
        SourceCase(
            "reconcile-skips-mismatched-task-room",
            "Reconciliation skips rows whose delivery target differs from the canonical task room",
            "A mismatched delivery can emit an agent control frame",
            (
                "if task and row.target_room != task.room_id:",
                "continue",
                'base = {"v": 1, "task_id": row.task_id, "delivery_id": row.delivery_id,',
            ),
            gap=300,
        ),
        SourceCase(
            "reconcile-validation-before-body-frame",
            "Only batch-validated tasks can emit source content in reconciliation frames",
            "An unvalidated task leaks source content to a socket",
            (
                "validated = validated_tasks.get(task.id) if task else None",
                "if validated is None:",
                "continue",
                '"content": source.content, "sender_id": source.sender_id,',
            ),
            gap=900,
        ),
        SourceCase(
            "reconcile-repair-rechecks-lease-before-offer",
            "Offer repair rereads state and attempt and skips rows with a live lease before offering",
            "Every wake or replay creates a duplicate live offer",
            (
                'if (row.state != "pending" or row.attempt != expected_attempt or',
                "(row.delivered_at and ds.aware(row.delivered_at) + timedelta(seconds=ds.LEASE_SECONDS) > ds.now())):",
                "frame = await ds.offer(db, row)",
            ),
            gap=500,
        ),
    ),
    "backend/app/chat/ws_handler.py": (
        SourceCase(
            "ws-raw-json-depth-forbidden-nonfinite-before-parse",
            "Raw websocket bytes pass depth, forbidden escape, and nonfinite JSON checks before parsing",
            "Alternate-encoded or nonfinite JSON bypasses the frame boundary",
            (
                "json_depth_exceeded(body, MAX_FRAME_JSON_DEPTH) or json_text_has_forbidden_escape(body)",
                "or json_text_has_nonfinite_number(body)):",
                'raise FrameRejected("invalid_frame")',
                "return json.loads(body)",
            ),
            gap=500,
        ),
        SourceCase(
            "ws-unicode-encode-error-invalid-frame",
            "A string that cannot be encoded for byte measurement is rejected as an invalid frame",
            "A lone surrogate reaches JSON parsing or fanout",
            (
                "except UnicodeEncodeError:",
                'raise FrameRejected("invalid_frame") from None',
            ),
            gap=100,
        ),
        SourceCase(
            "ws-oversize-distinct-after-boundary-checks",
            "Oversize frames keep a distinct frame_too_large rejection after boundary checks",
            "An oversized frame is parsed or reported as ordinary invalid JSON",
            (
                "if size > MAX_FRAME_BYTES:",
                'raise FrameRejected("frame_too_large")',
            ),
            gap=100,
        ),
        SourceCase(
            "ws-frame-type-nonempty-string",
            "Only nonempty string frame types enter dispatch",
            "An unhashable or empty frame type reaches control dispatch",
            (
                "return isinstance(msg_type, str) and bool(msg_type)",
            ),
        ),
        SourceCase(
            "ws-live-claims-revocation-before-dispatch",
            "Every inbound control and message frame rechecks live claims and actor state before dispatch",
            "A revoked session continues to write after connection setup",
            (
                "live_claims_now = live_claims(credential_context)",
                "valid_identity, role = await _load_live_actor_state(",
                "if not valid_identity:",
                "raise ValueError()",
            ),
            gap=700,
        ),
        SourceCase(
            "ws-batch-transport-and-claim-binding",
            "Batch outbound authorization requires the authenticated transport and exact claim/user binding",
            "A socket authorized for another transport or user receives outbound frames",
            (
                'if context["transport"] != authenticated_transport:',
                "claims = live_claims(context, validate_revocation=False)",
                'if claims.get("sub") != context.get("user_id") or claims.get("typ") != context.get("user_type"):',
            ),
            gap=600,
        ),
        SourceCase(
            "ws-batch-fresh-room-transport-permission",
            "Batch outbound authorization rereads room, users, and permissions and requires the authenticated transport",
            "A stale permission or transport snapshot authorizes outbound delivery",
            (
                "execution_options(populate_existing=True)",
                "if not (room and room.is_active and room.transport == authenticated_transport):",
                'result[ws] = roles.get(actor.id) in {"viewer", "member", "owner"}',
            ),
            gap=1000,
        ),
        SourceCase(
            "ws-agent-control-exact-channel-protocol",
            "Agent control frames require protocol version one, a live agent token, and the exact private channel",
            "A human socket or wrong agent channel mutates delivery state",
            (
                'if not is_agent_channel or not _protocol_version_is_exactly_one(raw.get("v", 1)):',
                'current_claims.get("sub") != authenticated_user_id or current_claims.get("typ") != "agent"',
                '"_agent_" + _agent_slug(current.username) != room_id',
            ),
            gap=900,
        ),
        SourceCase(
            "ws-agent-reply-requires-canonical-task-room-source",
            "Agent replies require the target room, source room, and source sender permission to match the task",
            "A cross-room or unauthorized task completion writes a reply",
            (
                "and task.room_id == target_room",
                "and source_message.room_id == task.room_id",
                'and source_permission.role in {"owner", "member"}',
            ),
            gap=600,
        ),
        SourceCase(
            "ws-human-cross-room-target-denied",
            "Human chat messages cannot name a target room different from the connected room",
            "A room socket writes plaintext into another room",
            (
                "if requested_target is not None and str(requested_target) != room_id:",
                '{"type": "error", "code": "cross_room_denied", "message": "Messages are limited to the connected room"}',
            ),
            gap=500,
        ),
    ),
    "backend/app/core/eip191.py": (
        SourceCase(
            "eip191-signature-format-before-recovery",
            "EIP-191 signature length and hex format are enforced before recovery",
            "Malformed signature text reaches signature recovery or is normalized silently",
            (
                'signature = signature if len(signature or "") == 132 else ""',
                'if not SIGNATURE_RE.match(signature or ""):',
                'raise HTTPException(status_code=422, detail="Invalid signature format")',
                "Account.recover_message",
            ),
            gap=500,
        ),
        SourceCase(
            "eip191-issue-action-resource-before-nonce",
            "Nonce issuance validates the action and canonical resource before normalizing the address or writing",
            "An unknown action or malformed resource receives a signed challenge",
            (
                "if action not in NONCE_ACTIONS:",
                "if not nonce_identifier_is_canonical(resource):",
                "normalized = normalize_address(address)",
            ),
            gap=300,
        ),
        SourceCase(
            "eip191-live-cap-inside-advisory-lock",
            "The live nonce cap is evaluated inside the PostgreSQL advisory transaction lock",
            "Concurrent issuance bypasses the per-address challenge cap",
            (
                "await db.execute(select(func.pg_advisory_xact_lock(lock_id)))",
                "XmtpAuthNonce.consumed_at.is_(None),",
                "if live and live >= MAX_LIVE_NONCES_PER_ADDRESS:",
            ),
            gap=1000,
        ),
        SourceCase(
            "eip191-proof-bound-to-stored-row",
            "The signed message is rebuilt only from the stored nonce row after action, resource, and address binding",
            "Client-supplied proof fields influence verification or cross challenge domains",
            (
                "row.action != action",
                "row.resource != resource",
                "row.address != normalized",
                "message = build_nonce_message(row.action, row.resource, row.address, row.nonce, row.expires_at)",
            ),
            gap=800,
        ),
    ),
    "backend/app/core/json_boundary.py": (
        SourceCase(
            "json-depth-lexical-string-aware",
            "JSON depth scanning tracks string state before counting object or array delimiters",
            "Braces inside strings corrupt the lexical depth boundary",
            (
                "if byte == 0x22:",
                "in_string = True",
                "elif byte in (0x5B, 0x7B):",
                "if depth > max_depth:",
            ),
            gap=500,
        ),
        SourceCase(
            "json-raw-nul-alternate-encoding",
            "Raw NUL bytes are forbidden before JSON parsing so alternate UTF encodings cannot bypass checks",
            "UTF-16 or UTF-32 frame bytes bypass the byte-oriented JSON boundary",
            (
                'if b"\\x00" in data:',
                "return True",
            ),
            gap=200,
        ),
        SourceCase(
            "json-surrogate-pair-must-be-adjacent",
            "A UTF-16 high surrogate is valid only with an immediately adjacent low surrogate escape",
            "An unpaired surrogate enters decoded JSON text",
            (
                "if 0xD800 <= value <= 0xDBFF:",
                "and escapes[index + 1][0] == pos + 6",
                "and 0xDC00 <= escapes[index + 1][1] <= 0xDFFF",
            ),
            gap=400,
        ),
        SourceCase(
            "json-nonfinite-outside-strings",
            "Nonfinite number detection strips string contents before scanning JSON constants and numeric overflow",
            "A string literal is rejected as a number or a real nonfinite number is missed",
            (
                "outside = _json_outside_strings(data)",
                "if _JSON_NONDECIMAL_CONSTANT_RE.search(outside):",
                "if not math.isfinite(float(token)):",
            ),
            gap=500,
        ),
    ),
    "backend/app/core/text.py": (
        SourceCase(
            "text-visible-ink-excludes-blank-invisible",
            "Visible ink excludes whitespace, visually blank glyphs, and invisible Unicode modifiers",
            "A blank glyph satisfies visibility while rendering as nothing",
            (
                "and not ch.isspace()",
                "and ch not in _VISUALLY_BLANK_CHARS",
                "and not is_invisible_unicode_modifier(ch)",
            ),
            gap=300,
        ),
        SourceCase(
            "text-normalize-preserves-meaningful-joiners",
            "Visible-name normalization preserves meaningful joiners while replacing invisible or blank characters",
            "Legitimate emoji or writing-system joiners are mangled by cleanup",
            (
                'ch if (ch.isprintable() or ch.isspace() or ch in _MEANINGFUL_JOINERS) else " "',
            ),
        ),
        SourceCase(
            "text-metadata-forbidden-categories",
            "Metadata rejects forbidden control, format, surrogate, and separator categories",
            "Unsafe Unicode metadata reaches storage or redistribution",
            (
                "if unicodedata.category(char) in _METADATA_TEXT_FORBIDDEN_CATEGORIES:",
                "return False",
            ),
            gap=200,
        ),
        SourceCase(
            "text-message-rejects-visually-blank",
            "Message bodies reject visually blank glyphs in addition to forbidden Unicode categories",
            "A visually blank codepoint is stored and broadcast as chat plaintext",
            (
                "if char in _VISUALLY_BLANK_CHARS:",
                "return False",
                "if unicodedata.category(char) in _MESSAGE_TEXT_FORBIDDEN_CATEGORIES:",
            ),
            gap=300,
        ),
    ),
    "backend/app/permissions/service.py": (
        SourceCase(
            "permission-single-boundary-query-fresh",
            "Room and permission state load in one fresh boundary query keyed to the user",
            "A cached permission row authorizes a stale role",
            (
                "select(Room, RoomPermission)",
                ".outerjoin(",
                "RoomPermission.user_id == user.id,",
                ".execution_options(populate_existing=True)",
            ),
            gap=600,
        ),
        SourceCase(
            "permission-failclosed-hierarchy",
            "Missing, unknown, inactive, or insufficient room roles fail closed through PermissionDenied",
            "A missing or stale role reaches a protected room operation",
            (
                "if permission is None or permission.role not in _ROLE_HIERARCHY or not room or not room.is_active:",
                'raise PermissionDenied("No access to this room")',
                "if _ROLE_HIERARCHY[permission.role] < _ROLE_HIERARCHY.get(min_role, 0):",
            ),
            gap=300,
        ),
    ),
    "backend/app/ws/connection_manager.py": (
        SourceCase(
            "cm-encode-rejects-nonfinite-no-substitute",
            "Outbound JSON rejects nonfinite numbers and uses exact compact UTF-8 encoding without replacement",
            "A substitute or lossy JSON encoding hides invalid outbound data",
            (
                "if json_tree_has_nonfinite_number(payload):",
                'raise ValueError("non-finite JSON number")',
                'return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)',
            ),
            gap=300,
        ),
        SourceCase(
            "cm-auth-wrapper-requires-same-registration",
            "Authorization compares the live registration before and after the asynchronous check",
            "An old registration remains authorized after socket reregistration",
            (
                "before = self.online.get(websocket)",
                "if self.online.get(websocket) is not before:",
                "return before is not None and self.online.get(websocket) == before",
            ),
            gap=300,
        ),
        SourceCase(
            "cm-send-encode-before-live-authorization",
            "Checked send encodes once, then verifies the same live registration and authorization immediately before send",
            "A stale socket registration receives an outbound frame",
            (
                "encoded = self._encode_once(payload)",
                "if self.online.get(websocket) is not entry:",
                "check = self._authorization_checks.get(websocket)",
                "await websocket.send_text(encoded)",
            ),
            gap=700,
        ),
        SourceCase(
            "cm-send-fallback-json-only-without-send-text",
            "Only legacy sockets without send_text use send_json; real sockets receive the preencoded exact text",
            "A real socket silently receives a substitute JSON encoding",
            (
                'if not hasattr(websocket, "send_text"):',
                "await websocket.send_json(payload)",
                "await websocket.send_text(encoded)",
            ),
            gap=300,
        ),
        SourceCase(
            "cm-broadcast-uses-live-registry-snapshot",
            "Broadcast authorization and delivery compare every recipient with its live registry snapshot",
            "A missing or reregistered recipient remains in an outbound fanout",
            (
                "targets = list(self._connections.get(room_id, set()).copy())",
                "entries = {websocket: self.online.get(websocket) for websocket in targets}",
                "if self.online.get(websocket) is not entries[websocket]:",
            ),
            gap=1600,
        ),
        SourceCase(
            "cm-broadcast-gone-socket-permission-error",
            "Broadcast treats a socket missing from the live room registry as a permission failure",
            "A socket outside the live registry still receives room fanout",
            (
                "if self._gone(room_id, websocket):",
                "raise PermissionError()",
            ),
            gap=300,
        ),
        SourceCase(
            "cm-encoded-fanout-cache-bounded",
            "The encoded fanout cache evicts oldest entries at its fixed bound",
            "Fanout encoding memory grows without bound",
            (
                "while len(self._encoded_fanout_frames) > _FANOUT_CACHE_LIMIT:",
                "self._encoded_fanout_frames.popitem(last=False)",
            ),
            gap=200,
        ),
    ),
}


def run_checks(*, mutate: bool = False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)

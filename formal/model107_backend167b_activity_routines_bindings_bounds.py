"""Wave 167B activity, routine, agent registration, and binding boundaries."""

from model67util import SourceCase, run_source_cases

MODEL = "wave170a-backend167b-activity-routines-bindings-boundary"

SOURCE_CASES = {
    "backend/app/activity/routes.py": (
        SourceCase(
            "feed-canonical-limit",
            "Activity feed requires a canonical limit before querying",
            "An ambiguous limit reaches the activity read",
            (
                "if not canonical_integer_query_value(request.query_params.getlist(\"limit\"), limit):\n"
                "        raise HTTPException(status_code=422, detail=\"Invalid pagination\")",
            ),
        ),
        SourceCase(
            "feed-single-time-parameter",
            "Activity feed rejects repeated since or until keys",
            "A duplicate bound is silently ignored",
            (
                "if any(len(request.query_params.getlist(name)) > 1 for name in (\"since\", \"until\")):\n"
                "        raise HTTPException(status_code=422, detail=\"Ambiguous time window\")",
            ),
        ),
        SourceCase(
            "feed-utc-normalization",
            "Activity feed normalizes both bounds before comparing them",
            "Time window comparison uses unnormalized timestamps",
            (
                "since, until = as_utc(since), as_utc(until)",
                "if since is not None and until is not None and since > until:",
            ),
            gap=300,
        ),
        SourceCase(
            "feed-invalid-time-translation",
            "Invalid and overflowing UTC conversions yield a client error",
            "Invalid conversion escapes as a server error",
            (
                "except (ValueError, OverflowError):\n"
                "        raise HTTPException(status_code=422, detail=\"Invalid time window\") from None",
            ),
        ),
        SourceCase(
            "feed-reversed-time",
            "Activity feed rejects a reversed normalized time window",
            "A reversed window is submitted to the query",
            (
                "if since is not None and until is not None and since > until:\n"
                "        raise HTTPException(status_code=422, detail=\"Invalid time window\")",
            ),
        ),
        SourceCase(
            "feed-filter-validation",
            "Activity metadata filters are validated before the merged read",
            "Unchecked metadata reaches the merged query",
            (
                "reject_unicode_control_text(_filter_value, field=_filter_name)",
                "return await service.merged_activity_feed(",
            ),
            gap=300,
        ),
    ),
    "backend/app/activity/schemas.py": (
        SourceCase(
            "activity-filter-categories",
            "Activity identifiers reject controls, surrogates, and separators",
            "A disallowed Unicode category reaches activity storage",
            (
                "any(unicodedata.category(char) in {\"Cc\", \"Cf\", \"Cs\", \"Zl\", \"Zp\"} for char in value)",
                "raise ValueError(f\"{field} must not contain Unicode control characters\")",
            ),
            gap=300,
        ),
        SourceCase(
            "activity-filter-blank-glyphs",
            "Activity identifiers reject visually blank glyphs",
            "A blank glyph survives metadata validation",
            (
                "or has_visually_blank_chars(value)",
                "raise ValueError(f\"{field} must not contain Unicode control characters\")",
            ),
            gap=300,
        ),
    ),
    "backend/app/activity/workstream.py": (
        SourceCase(
            "mirror-reconcile-seat",
            "Mirror reconciliation validates Redis records against the mirrored seat",
            "Reconciliation can replace a mirror with a different seat's record",
            (
                "elif current == mirrored and written in (0, 2):\n"
                "            remote = _parse_stored(await client.get(key), mirrored.seat_id)",
            ),
        ),
        SourceCase(
            "mirror-reconcile-live",
            "A reconciled remote mirror must still be live",
            "An expired remote record returns to the local mirror",
            (
                "if remote is not None and _is_live(remote, now_ns):\n"
                "                _fallback[key] = replace(remote, dirty=False)",
            ),
        ),
        SourceCase(
            "batch-seat-association",
            "The batch read validates each Redis value against its own requested seat",
            "Positional decoding ignores the requested seat",
            (
                "for seat_id, key, raw in zip(unique_ids, keys, values):\n"
                "                parsed = _parse_stored(raw, seat_id)",
            ),
        ),
        SourceCase(
            "batch-admits-validated-rows",
            "Only validated Redis rows enter the authoritative batch map",
            "Invalid Redis rows enter the batch result",
            (
                "if parsed is not None:\n"
                "                    remote_by_key[key] = parsed",
            ),
        ),
        SourceCase(
            "heartbeat-duplicate-read-seat",
            "A duplicate Redis outcome uses the writing seat to validate the replacement",
            "A duplicate result takes its replacement from a different seat",
            (
                "if status == 2:\n"
                "        remote = _parse_stored(await client.get(key), seat_id)",
            ),
        ),
        SourceCase(
            "heartbeat-stale-read-seat",
            "A stale write validates the remote seat before restoring a live fallback",
            "A stale outcome refreshes the fallback with a foreign record",
            (
                "return False\n"
                "\n"
                "    remote = _parse_stored(await client.get(key), seat_id)\n"
                "    if remote is not None and _is_live(remote, now_ns):",
            ),
        ),
        SourceCase(
            "heartbeat-stale-clears-fallback",
            "Stale writes discard the fallback if there is no valid live remote record",
            "A rejected local ordering stays visible in the fallback",
            (
                "else:\n"
                "        _fallback.pop(key, None)\n"
                "    raise StaleHeartbeatError(\"heartbeat ordering regresses this seat lane\")",
            ),
        ),
    ),
    "backend/app/activity/workstream_codec.py": (
        SourceCase(
            "stored-timestamp-integer",
            "Stored timestamps are strict positive signed 64-bit integers",
            "Coerced or overflowing timestamps enter the workstream mirror",
            (
                "updated_at: int = Field(strict=True, gt=0, le=2**63 - 1)",
            ),
        ),
        SourceCase(
            "stored-collapse-count",
            "Stored collapsed heartbeat counts are strict positive integers",
            "A coerced or zero heartbeat count is loaded",
            (
                "collapsed_heartbeats: int = Field(strict=True, ge=1)",
            ),
        ),
        SourceCase(
            "stored-epoch-bound",
            "A supplied stored epoch respects the shared ordering integer bounds",
            "A coerced or out-of-range epoch controls stale-write checks",
            (
                "epoch: int | None = Field(default=None, strict=True, gt=0, le=work_state_store.MAX_ORDERING_INTEGER)",
            ),
        ),
        SourceCase(
            "stored-seq-bound",
            "A supplied stored sequence respects the shared ordering integer bounds",
            "A coerced or out-of-range sequence controls stale-write checks",
            (
                "seq: int | None = Field(default=None, strict=True, gt=0, le=work_state_store.MAX_ORDERING_INTEGER)",
            ),
        ),
        SourceCase(
            "stored-ordering-pair",
            "The stored epoch and sequence are present or absent together",
            "One half of an ordering tuple is accepted",
            (
                "if (self.epoch is None) != (self.seq is None):\n"
                "            raise ValueError(\"epoch and seq must be supplied together\")",
            ),
        ),
        SourceCase(
            "stored-text-validation",
            "All three stored status text fields use the short metadata validator",
            "An unchecked stored status field is emitted",
            (
                "@field_validator(\"current_action\", \"next_step\", \"blocker_hint\")",
                "return _clean_short_text(value, max_length=120, field_name=info.field_name)",
            ),
            gap=300,
        ),
        SourceCase(
            "stored-finite-json",
            "Stored records reject nonfinite JSON before decoding",
            "A nonfinite stored number reaches record decoding",
            (
                "if not isinstance(raw, str) or json_text_has_nonfinite_number(raw):\n"
                "            return None\n"
                "        data = json.loads(raw)",
            ),
        ),
        SourceCase(
            "stored-seat-identity",
            "A decoded Redis object has to identify the requested seat",
            "Data stored under the wrong seat key is accepted",
            (
                "if not isinstance(data, dict) or data.get(\"seat_id\") != seat_id:\n"
                "            return None",
            ),
        ),
        SourceCase(
            "stored-schema-validation",
            "Stored records pass wire schema validation before conversion",
            "Unvalidated wire data becomes a metadata record",
            (
                "return _record_from_wire(_StoredWire.model_validate(data))",
            ),
        ),
    ),
    "backend/app/activity/workstream_models.py": (
        SourceCase(
            "heartbeat-raw-text-guard",
            "Workstream text rejects invisible metadata before normalizing it",
            "Normalization hides an invalid character before validation",
            (
                "if not metadata_text_is_clean(value, allow_newline=True) or has_visually_blank_chars(value):",
                "cleaned = normalize_visible_name(value)",
            ),
            gap=300,
        ),
        SourceCase(
            "heartbeat-normalized-visible",
            "Present workstream text must normalize to visible content",
            "A blank status is accepted",
            (
                "cleaned = normalize_visible_name(value)\n"
                "    if cleaned is None:\n"
                "        raise ValueError(f\"{field_name} must contain visible text\")",
            ),
        ),
    ),
    "backend/app/activity/service.py": (
        SourceCase(
            "feed-viewer-before-projection",
            "Activity feed checks viewer rights before choosing a projection",
            "Room activity SQL is constructed without a read authorization check",
            (
                "room, permission = await get_room_access(room_id, user, db)\n"
                "    ensure_room_role(room, permission, min_role=\"viewer\")\n"
                "    plaintext_room = room.transport != \"xmtp\"",
            ),
        ),
        SourceCase(
            "feed-encrypted-title-projection",
            "Approval titles are added to the feed query only for plaintext rooms",
            "The feed query projects an encrypted-room approval title",
            (
                "plaintext_room = room.transport != \"xmtp\"",
                "if plaintext_room:\n"
                "            approval_expressions[\"title\"] = Approval.title",
            ),
            gap=5700,
        ),
    ),
    "backend/app/routines/schemas.py": (
        SourceCase(
            "routine-joiner-exception",
            "Routine text preserves meaningful joiners and allows line breaks only when requested",
            "The text guard rejects supported joiners or admits unrequested line breaks",
            (
                "if char in _JOINERS or (allow_newline and char in \"\\t\\n"
                "\\r\"):\n"
                "            continue",
            ),
        ),
        SourceCase(
            "routine-control-categories",
            "Routine metadata rejects forbidden Unicode categories",
            "Forbidden control text reaches routine storage",
            (
                "if unicodedata.category(char) in _FORBIDDEN_CATEGORIES:\n"
                "            return True",
            ),
        ),
        SourceCase(
            "routine-blank-glyphs",
            "Routine metadata checks for blank glyphs after the category scan",
            "Blank glyphs pass the routine text boundary",
            (
                "if unicodedata.category(char) in _FORBIDDEN_CATEGORIES:\n"
                "            return True\n"
                "    return has_visually_blank_chars(value)",
            ),
        ),
    ),
    "backend/app/routines/routes.py": (
        SourceCase(
            "routine-state-viewer",
            "Routine state requires a room viewer permission",
            "Routine definitions are read without a viewer check",
            (
                "permission = await require_role(room_id, current_user, db, min_role=\"viewer\")",
            ),
        ),
        SourceCase(
            "routine-state-reuses-room",
            "Routine state reuses the room loaded by the access check",
            "A redundant room lookup is issued after authorization",
            (
                "permission = await require_role(room_id, current_user, db, min_role=\"viewer\")\n"
                "    room = getattr(permission, \"_access_room\", None)",
            ),
        ),
        SourceCase(
            "routine-state-active-room",
            "Routine state fails closed for inactive or missing authorized rooms",
            "An inactive or missing room proceeds to routine state queries",
            (
                "if room is None or not room.is_active:\n"
                "        raise HTTPException(status_code=404",
            ),
        ),
    ),
    "backend/app/routines/engine.py": (
        SourceCase(
            "routine-seat-same-room-permission",
            "The correlated seat membership query checks the seat's room",
            "A grant from another room qualifies the seat",
            (
                "RoomPermission.room_id == AgentSeat.room_id,",
                ").correlate(AgentSeat).exists()",
            ),
            gap=300,
        ),
        SourceCase(
            "routine-seat-same-user-permission",
            "The correlated seat membership query checks the seat's agent",
            "Another user's grant qualifies the seat",
            (
                "RoomPermission.user_id == AgentSeat.agent_user_id,",
                ").correlate(AgentSeat).exists()",
            ),
            gap=300,
        ),
        SourceCase(
            "routine-seat-membership-roles",
            "The correlated membership predicate requires owner or member",
            "A viewer grant qualifies the agent for dispatch",
            (
                "RoomPermission.role.in_((\"owner\", \"member\")),\n"
                "    ).correlate(AgentSeat).exists()",
            ),
        ),
        SourceCase(
            "routine-seat-inline-membership",
            "The seat lookup selects its membership flag in the same joined query",
            "Dispatch eligibility requires a separate permission lookup",
            (
                "select(AgentSeat, User)\n"
                "        .outerjoin(User, User.id == AgentSeat.agent_user_id)\n"
                "        .add_columns(agent_member_exists)",
            ),
        ),
        SourceCase(
            "routine-seat-live-room-scope",
            "Seat selection is scoped by room and excludes removed seats",
            "An out-of-room or removed seat reaches dispatch resolution",
            (
                ".add_columns(agent_member_exists)\n"
                "        .where(\n"
                "            AgentSeat.room_id == room_id,\n"
                "            AgentSeat.removed_at.is_(None),",
            ),
        ),
        SourceCase(
            "routine-seat-fresh-state",
            "Seat resolution refreshes the joined ORM rows before using them",
            "Dispatch eligibility uses a cached seat or agent row",
            (
                ".add_columns(agent_member_exists)",
                ").execution_options(populate_existing=True)",
            ),
            gap=300,
        ),
        SourceCase(
            "routine-seat-exact-reference",
            "A resolved seat must exactly match the requested ID, agent key, or user ID",
            "A row without an exact reference enters seat selection",
            (
                "(seat, agent, is_room_member) for seat, agent, is_room_member in rows\n"
                "        if seat_ref in (seat.id, seat.agent_key, seat.agent_user_id)",
            ),
        ),
        SourceCase(
            "routine-seat-unique-reference",
            "Seat resolution requires exactly one match",
            "A reference collision picks an arbitrary seat",
            (
                "if len(matches) != 1:\n"
                "        return None, None\n"
                "    seat, agent, is_room_member = matches[0]",
            ),
        ),
        SourceCase(
            "routine-seat-live-membership",
            "Paused seats and agents without current membership cannot dispatch",
            "An unavailable seat reaches routine task creation",
            (
                "if seat.paused_at is not None or not is_room_member:\n"
                "        return None, None",
            ),
        ),
        SourceCase(
            "routine-monitor-approval-room",
            "Monitor approvals are counted in the requested room",
            "Approvals from another room trigger the monitor",
            (
                "pending_approvals_query = select(func.count()).select_from(Approval).where(\n"
                "        Approval.room_id == room_id,",
            ),
        ),
        SourceCase(
            "routine-monitor-approval-time",
            "Monitor approval counts exclude future entries and entries decided by the snapshot",
            "A future or resolved approval contributes to a historical snapshot",
            (
                "Approval.created_at <= at,\n"
                "        (Approval.decided_at.is_(None)) | (Approval.decided_at > at),",
            ),
        ),
        SourceCase(
            "routine-monitor-redemption-room",
            "Monitor redemptions are joined to invites for the requested room",
            "Redemptions from a different room contribute to the monitor",
            (
                "pending_applications_query = select(func.count()).select_from(RoomInviteRedemption).join(\n"
                "        RoomInvite, RoomInvite.token == RoomInviteRedemption.token,\n"
                "    ).where(\n"
                "        RoomInvite.room_id == room_id,",
            ),
        ),
        SourceCase(
            "routine-monitor-redemption-time",
            "Monitor redemptions count only entries created and undecided at the snapshot",
            "A future or decided redemption contributes to the monitor",
            (
                "RoomInviteRedemption.created_at <= at,\n"
                "        (RoomInviteRedemption.decided_at.is_(None)) | (RoomInviteRedemption.decided_at > at),",
            ),
        ),
        SourceCase(
            "routine-monitor-redemption-expiry",
            "Expired redemptions are excluded at the snapshot timestamp",
            "An expired redemption triggers a monitor run",
            (
                "(RoomInviteRedemption.expires_at.is_(None)) | (RoomInviteRedemption.expires_at > at),",
            ),
        ),
        SourceCase(
            "routine-monitor-activity-scope",
            "Monitor activity is room-scoped and excludes future events and routine runs",
            "The monitor counts foreign or self-generated activity",
            (
                "activity_count_query = select(func.count()).select_from(ActivityEvent).where(\n"
                "        ActivityEvent.room_id == room_id,\n"
                "        ActivityEvent.created_at <= at,\n"
                "        ActivityEvent.kind != \"routine_run\",",
            ),
        ),
        SourceCase(
            "routine-monitor-one-statement",
            "All three counts are returned by one SQL statement",
            "Separate round trips sample different database snapshots",
            (
                "row = (await db.execute(select(\n"
                "        pending_approvals_query,\n"
                "        pending_applications_query,\n"
                "        activity_count_query,\n"
                "    ))).one()",
            ),
        ),
        SourceCase(
            "routine-monitor-count-projection",
            "Monitor counts are exposed as integers under their matching fields",
            "Positional count values are swapped or returned without defaults",
            (
                "\"pending_approvals\": int(row[0] or 0),\n"
                "        \"pending_applications\": int(row[1] or 0),\n"
                "        \"activity_count\": int(row[2] or 0),",
            ),
        ),
        SourceCase(
            "routine-dispatch-agent-type",
            "Dispatch requires a resolved seat and an active agent user",
            "An inactive or human user receives an agent routine",
            (
                "if seat is None or agent is None or agent.user_type != \"agent\" or not getattr(agent, \"is_active\", True):",
            ),
        ),
        SourceCase(
            "routine-xmtp-empty-task-query",
            "XMTP routine tasks persist an empty Hub query",
            "A routine prompt enters the Hub task query for XMTP",
            (
                "async with db.begin_nested():\n"
                "            if room.transport == \"xmtp\":",
                "db, query=\"\", target_agent=agent.username, source_agent=\"hub\",",
            ),
            gap=550,
        ),
        SourceCase(
            "routine-xmtp-no-hub-message",
            "The Hub source message is written on the non-XMTP branch only",
            "XMTP routine dispatch stores a Hub source message",
            (
                "room_id=room.id, metadata=metadata,\n"
                "                )\n"
                "                task_id = task.id\n"
                "            else:\n"
                "                source = Message(",
            ),
        ),
    ),
    "backend/app/agent/routes.py": (
        SourceCase(
            "agent-route-capability-service-check",
            "The registration request delegates to the shared capability validator",
            "Route-level capability validation diverges from service validation",
            (
                "return agent_service.validate_capability_entries(value)",
            ),
        ),
        SourceCase(
            "agent-list-canonical-limit",
            "The list route rejects a noncanonical limit value",
            "A coerced or repeated limit controls agent pagination",
            (
                "not canonical_integer_query_value(request.query_params.getlist(\"limit\"), limit)",
                "raise HTTPException(status_code=422, detail=\"Invalid pagination\")",
            ),
            gap=300,
        ),
        SourceCase(
            "agent-list-canonical-offset",
            "The list route rejects a noncanonical offset value",
            "A coerced or repeated offset controls agent pagination",
            (
                "or not canonical_integer_query_value(request.query_params.getlist(\"offset\"), offset)\n"
                "    ):\n"
                "        raise HTTPException(status_code=422, detail=\"Invalid pagination\")",
            ),
        ),
        SourceCase(
            "agent-list-pagination-order",
            "Agent pagination validates both arguments before fetching a bounded lookahead row",
            "Agent listing queries before validating pagination",
            (
                "_check_pagination(request, limit, offset)\n"
                "    agents = await agent_service.list_agents(db, limit=limit + 1, offset=offset)",
            ),
        ),
    ),
    "backend/app/agent/service.py": (
        SourceCase(
            "agent-metadata-exact-whitespace",
            "Machine metadata must retain its exact form after trimming",
            "Padded metadata is stored as a distinct value",
            (
                "isinstance(value, str)\n"
                "        and value == value.strip()",
            ),
        ),
        SourceCase(
            "agent-metadata-visible",
            "Machine metadata requires visible ink",
            "Invisible text satisfies the metadata predicate",
            (
                "and has_visible_text(value)",
            ),
        ),
        SourceCase(
            "agent-metadata-unicode",
            "Machine metadata rejects control text and invisible metadata characters",
            "Invisible modifier text survives the shared validator",
            (
                "and metadata_text_is_clean(value)\n"
                "        and not has_invisible_metadata_chars(value)",
            ),
        ),
        SourceCase(
            "skill-recurses-mapping",
            "Skill validation covers both mapping keys and nested values",
            "A nested or unclean key escapes skill validation",
            (
                "not _metadata_text_is_exact(key) or _json_tree_has_unclean_metadata_text(item)\n"
                "            for key, item in value.items()",
            ),
        ),
        SourceCase(
            "skill-recurses-list",
            "Skill validation recurses through list elements",
            "A nested list introduces unchecked metadata",
            (
                "if isinstance(value, list):\n"
                "        return any(_json_tree_has_unclean_metadata_text(item) for item in value)",
            ),
        ),
        SourceCase(
            "capability-item-shape",
            "Capability entries must be short strings with exact visible metadata",
            "A malformed entry reaches agent-card storage",
            (
                "if not isinstance(capability, str) or len(capability) > 128 or not _metadata_text_is_exact(capability):",
            ),
        ),
        SourceCase(
            "skill-finite-serialization",
            "Skill serialization rejects nonfinite JSON numbers",
            "A nonfinite number reaches skill serialization",
            (
                "if json_tree_has_nonfinite_number(skill):\n"
                "            raise ValueError(\"skills entries must contain only finite JSON numbers\")",
            ),
        ),
        SourceCase(
            "skill-byte-budget",
            "Skill size is checked in encoded UTF-8 bytes",
            "Multibyte text bypasses a character-count budget",
            (
                "encoded_bytes = encoded.encode(\"utf-8\")",
                "if len(encoded_bytes) > 1024:",
            ),
            gap=300,
        ),
        SourceCase(
            "skill-encoded-tree-validation",
            "Skills are dictionaries and their serialized metadata is recursively checked",
            "Serialized skill metadata bypasses recursive text validation",
            (
                "if not isinstance(skill, dict) or _json_tree_has_unclean_metadata_text(json.loads(encoded)):",
            ),
        ),
        SourceCase(
            "agent-service-validates-before-query",
            "Registration validates supplied capabilities and skills before issuing the card query",
            "A direct caller sends unchecked entries into registration",
            (
                "capabilities = validate_capability_entries(capabilities) if capabilities is not None else None\n"
                "    skills = validate_skill_entries(skills) if skills is not None else None\n"
                "    result = await db.execute(",
            ),
        ),
    ),
    "backend/app/api/agent_bindings.py": (
        SourceCase(
            "binding-target-exact-text",
            "Binding target IDs and names reject blank, padded, or invisible text",
            "An inexact target enters invitation lookup",
            (
                "if value is not None and (not value or value != value.strip() or has_invisible_metadata_chars(value)):\n"
                "            raise ValueError(\"Target must be exact visible text\")",
            ),
        ),
        SourceCase(
            "binding-one-target-field",
            "A binding invite can designate only one target field",
            "Conflicting target identifiers are accepted",
            (
                "if self.target_agent_user_id is not None and self.target_agent_username is not None:\n"
                "            raise ValueError(\"Specify one target\")",
            ),
        ),
        SourceCase(
            "binding-issuer-human",
            "Invitation issuance requires a human issuer on either database path",
            "An agent creates an owner binding invitation",
            (
                "owner = user if postgres else await _human(db, user)\n"
                "    if owner.user_type != \"human\":\n"
                "        raise HTTPException(403, \"Human account required\")",
            ),
        ),
        SourceCase(
            "binding-postgres-row-lock",
            "PostgreSQL locks only the exact human issuer before issuance counting",
            "Issuance count runs without a lock on the current human issuer",
            (
                "lock_statement = select(User.id).where(User.id == owner.id, User.user_type == \"human\").with_for_update()",
                "count = await db.scalar(",
            ),
            gap=500,
        ),
        SourceCase(
            "binding-missing-locked-issuer",
            "A missing PostgreSQL issuer row rejects issuance",
            "A deleted or changed issuer continues to issue invitations",
            (
                "if (await db.execute(lock_statement)).scalar_one_or_none() is None:\n"
                "            raise HTTPException(403, \"Owner unavailable\")",
            ),
        ),
        SourceCase(
            "binding-issuer-window",
            "The issuance count is scoped to the issuer and ten-minute window",
            "The issuance budget uses unrelated or stale rows",
            (
                "AgentBindingInvite.issuer_user_id == owner.id,\n"
                "        AgentBindingInvite.created_at > now - timedelta(minutes=10)))",
            ),
        ),
        SourceCase(
            "binding-target-agent",
            "A specified binding target must resolve to an agent",
            "An invitation binds to a non-agent account",
            (
                "if target is None or target.user_type != \"agent\":\n"
                "            await db.rollback()",
            ),
        ),
        SourceCase(
            "binding-reuses-name-query",
            "A username-target invitation reuses the original match result",
            "The name path performs a redundant target username query",
            (
                "matches = await find_username_matches(db, payload.target_agent_username)",
                "if matches is None:\n"
                "            matches = await find_username_matches(db, target.username)",
            ),
            gap=300,
        ),
        SourceCase(
            "binding-target-canonical-identity",
            "Canonical matching must return one row matching the exact target ID",
            "An ambiguous or mismatched canonical username is bound",
            (
                "if len(matches) != 1 or matches[0].id != target.id:\n"
                "            await db.rollback()",
            ),
        ),
        SourceCase(
            "binding-invite-digest-at-rest",
            "Invitation rows store a salted digest in the token hash field",
            "The plaintext invitation credential is written to the token hash field",
            (
                "invite = AgentBindingInvite(id=invite_id, token_hash=_digest(code, salt), token_salt=salt,",
            ),
        ),
        SourceCase(
            "binding-invite-no-store",
            "Issuance marks responses containing a code as non-cacheable",
            "A response containing a binding code can be cached",
            (
                "response.headers[\"Cache-Control\"] = \"no-store\"\n"
                "    return {\"id\": invite_id, \"code\": code, \"expires_at\": expires.isoformat()}",
            ),
        ),
    ),
    "backend/app/api/templates.py": (
        SourceCase(
            "template-note-text",
            "House rule notes reject invalid metadata while allowing supported line breaks",
            "Forbidden control text reaches template notes",
            (
                "if not metadata_text_is_clean(note, allow_newline=True):",
            ),
        ),
        SourceCase(
            "template-note-visible",
            "House rule notes require visible content without blank glyphs",
            "A blank house rule note is stored",
            (
                "if not note.strip() or has_visually_blank_chars(note):\n"
                "            raise HTTPException(status_code=422, detail=\"house_rules note is invalid\")",
            ),
        ),
        SourceCase(
            "template-advisory-scopes",
            "House rule scope decisions are restricted to advisory decisions",
            "Template metadata is allowed to grant authority",
            (
                "_HOUSE_RULE_DECISIONS = (\"ask\", \"cannot\")",
                "if decision not in _HOUSE_RULE_DECISIONS:",
            ),
            gap=8000,
        ),
        SourceCase(
            "template-correction-title",
            "Correction titles reject blank glyphs after other metadata checks",
            "A visually blank title passes correction validation",
            (
                "or not metadata_text_is_clean(title)\n"
                "                or has_visually_blank_chars(title)",
            ),
        ),
        SourceCase(
            "template-correction-text",
            "Correction rule text rejects blank glyphs while accepting supported line breaks",
            "Blank glyphs reach stored correction rules",
            (
                "or not metadata_text_is_clean(rule_text, allow_newline=True)\n"
                "                or has_visually_blank_chars(rule_text)",
            ),
        ),
        SourceCase(
            "template-correction-author",
            "Correction author IDs are exact clean visible references",
            "Padded or invisible author metadata reaches the correction",
            (
                "author_id != author_id.strip()\n"
                "                or not metadata_text_is_clean(author_id)\n"
                "                or has_visually_blank_chars(author_id)",
            ),
        ),
        SourceCase(
            "template-correction-reference",
            "Optional correction references reject padded or invisible values",
            "A malformed source approval or document reference reaches storage",
            (
                "for optional in (\"source_approval_id\", \"doc_id\"):",
                "opt != opt.strip()\n"
                "                    or not metadata_text_is_clean(opt)\n"
                "                    or has_visually_blank_chars(opt)",
            ),
            gap=300,
        ),
        SourceCase(
            "template-correction-timestamp",
            "Correction timestamp strings are parsed and passed to the client timestamp validator",
            "A malformed or invalid correction timestamp reaches storage",
            (
                "validate_client_timestamp(\n"
                "                        datetime.fromisoformat(created.replace(\"Z\", \"+00:00\")),\n"
                "                        field=\"correction created_at\",",
            ),
        ),
        SourceCase(
            "template-correction-timestamp-error",
            "Invalid or overflowing correction timestamps become a 422 response",
            "A timestamp conversion failure escapes as a server error",
            (
                "except (OverflowError, ValueError):\n"
                "                    raise HTTPException(status_code=422, detail=\"correction created_at is invalid\") from None",
            ),
        ),
        SourceCase(
            "template-room-name",
            "Room creation from a template validates the raw name as clean visible metadata",
            "A room is created with hidden name characters erased by normalization",
            (
                "cleaned = normalize_visible_name(value)\n"
                "        if cleaned is None or not metadata_text_is_clean(value) or has_visually_blank_chars(value):",
            ),
        ),
    ),
}


def run_checks(*, mutate: bool = False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)

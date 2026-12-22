"""Wave 166B username, signature nonce, and owner invite read boundaries."""

from model67util import SourceCase, run_source_cases

MODEL = 'wave169a-backend166b-auth-nonce-invite-queue-boundary'

SOURCE_CASES = {
    'backend/app/auth/routes.py': (
        SourceCase(
            'username-invisible-input',
            'Registration rejects an invisible character in the raw username',
            'The raw invisible character reaches account storage',
            (
                'def _validate_storable_username(value: str) -> str:\n'
                '    canonical = normalize_unicode_casefold(value)\n'
                '    if has_invisible_identity_chars(value) or has_invisible_identity_chars(canonical):\n'
                '        raise ValueError("username must not contain invisible characters")',
            ),
        ),
        SourceCase(
            'username-invisible-canonical',
            'Registration rejects a username whose casefolded form contains invisible characters',
            'Canonical invisible characters reach the account key',
            (
                'def _validate_storable_username(value: str) -> str:\n'
                '    canonical = normalize_unicode_casefold(value)\n'
                '    if has_invisible_identity_chars(value) or has_invisible_identity_chars(canonical):\n'
                '        raise ValueError("username must not contain invisible characters")',
            ),
        ),
        SourceCase(
            'username-punctuation-only',
            'A raw username must contain a letter or digit',
            'A punctuation-only username passes storage validation',
            (
                '    if not any(ch.isalnum() for ch in value):\n'
                '        raise ValueError("username must contain at least one letter or digit")',
            ),
        ),
        SourceCase(
            'username-visible-alnum-after-casefold',
            'At least one canonical alphanumeric character must have visible ink',
            'A blank alphanumeric glyph satisfies the username check',
            (
                '    if not any(ch.isalnum() and char_has_visible_ink(ch) for ch in canonical):',
                '        raise ValueError("username must contain at least one letter or digit")',
            ),
            gap=250,
        ),
        SourceCase(
            'username-key-expansion',
            'Both normalized keys must fit the 64-character storage limit',
            'Casefold or comparison expansion creates an oversized storage key',
            (
                '_NAME_KEY_MAX_LENGTH = 64',
                '    for key in (normalize_unicode_casefold(value), comparison_identity(value)):\n'
                '        if len(key) > _NAME_KEY_MAX_LENGTH:\n'
                '            raise ValueError(\n'
                '                "username normalizes to a comparison key longer than "\n'
                '                f"{_NAME_KEY_MAX_LENGTH} characters; please choose a shorter name"\n'
                '            )',
            ),
            gap=850,
        ),
        SourceCase(
            'password-registration-username-grammar',
            'Password registration bounds username length and rejects whitespace outside the name grammar',
            'A whitespace-only username passes request validation',
            (
                'class RegisterRequest(BaseModel):\n'
                '    username: str = Field(min_length=3, max_length=64, pattern=r"^[\\w.-]+$")',
            ),
        ),
        SourceCase(
            'password-registration-username-guard',
            'Password registration invokes the shared storable-username check',
            'Password registration bypasses storage validation',
            (
                '    @field_validator("username")\n'
                '    @classmethod\n'
                '    def _reject_unstorable_normalized_length(cls, value: str) -> str:\n'
                '        return _validate_storable_username(value)',
            ),
        ),
        SourceCase(
            'password-registration-display-name-guard',
            'Password registration rejects a display name with no normalized visible text',
            'A blank display name is accepted',
            (
                '    @field_validator("display_name")\n'
                '    @classmethod\n'
                '    def _clean_display_name(cls, value: str) -> str:\n'
                '        cleaned = normalize_visible_name(value)\n'
                '        if cleaned is None:\n'
                '            raise ValueError("显示名不能为空白或不可见字符")\n'
                '        return cleaned',
            ),
        ),
        SourceCase(
            'email-registration-username-guard',
            'Email registration validates a supplied username with the same storage rules',
            'Email registration accepts a provided unvalidated name',
            (
                'class EmailRegisterRequest(BaseModel):',
                '    username: Optional[str] = Field(default=None, min_length=3, max_length=64, pattern=r"^[\\w.-]+$")',
                '    @field_validator("username")\n'
                '    @classmethod\n'
                '    def _reject_unstorable_normalized_length(cls, value: Optional[str]) -> Optional[str]:\n'
                '        if value is None:\n'
                '            return None\n'
                '        return _validate_storable_username(value)',
            ),
            gap=250,
        ),
        SourceCase(
            'email-registration-optional-username',
            'An omitted email-registration username stays absent',
            'An omitted name is passed to the mandatory username validator',
            (
                '    def _reject_unstorable_normalized_length(cls, value: Optional[str]) -> Optional[str]:\n'
                '        if value is None:\n'
                '            return None\n'
                '        return _validate_storable_username(value)',
            ),
        ),
    ),
    'backend/app/core/text.py': (
        SourceCase(
            'blank-glyph-not-visible-ink',
            'Explicitly blank Unicode glyphs do not satisfy the visible-ink predicate',
            'A blank glyph is counted as visible ink',
            (
                '_VISUALLY_BLANK_CHARS = {"\\u115f", "\\u1160", "\\u2800", "\\u3164", "\\uffa0"}',
                'def char_has_visible_ink(ch: str) -> bool:\n'
                '    return (\n'
                '        ch.isprintable()\n'
                '        and not ch.isspace()\n'
                '        and ch not in _VISUALLY_BLANK_CHARS\n'
                '        and not is_invisible_unicode_modifier(ch)\n'
                '    )',
            ),
            gap=300,
        ),
        SourceCase(
            'blank-glyph-not-storable-identity',
            'Explicitly blank glyphs are rejected even in otherwise visible usernames',
            'A mixed username retains a blank identity glyph',
            (
                'def has_invisible_identity_chars(value: str) -> bool:',
                '    return any(\n'
                '        (not ch.isprintable() and not ch.isspace())\n'
                '        or ch in _VISUALLY_BLANK_CHARS\n'
                '        or (unicodedata.category(ch) in ("Cf", "Cc") and ch not in _MEANINGFUL_JOINERS)\n'
                '        for ch in value',
            ),
            gap=500,
        ),
    ),
    'backend/app/api/invites_basic.py': (
        SourceCase(
            'owner-invite-one-query',
            'The invite list loads permission, room and invites with one execute',
            'The invite list performs a separate authorization query',
            (
                'async def list_room_invites(\n'
                '    room_id: str,\n'
                '    db: AsyncSession = Depends(get_db),\n'
                '    current_user: User = Depends(get_current_user),\n'
                ') -> dict:\n'
                '    """List all invite tokens for a room. Owner only."""\n'
                '    stmt = (\n'
                '        select(RoomInvite, RoomPermission, Room)\n'
                '        .select_from(RoomPermission)\n'
                '        .join(Room, Room.id == RoomPermission.room_id)\n'
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)\n'
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )\n'
                '        .order_by(RoomInvite.created_at.desc())\n'
                '    )\n'
                '    rows = (await db.execute(stmt)).all()\n'
                '    if not rows:\n'
                '        raise PermissionDenied("No access to this room")\n'
                '    _, permission, room = rows[0]\n'
                '    ensure_room_role(room, permission, min_role="owner")\n'
                '    invites = [invite for invite, _, _ in rows if invite is not None]\n'
                '    return {"invites": [RoomInviteView.model_validate(invite).model_dump() for invite in invites]}',
            ),
        ),
        SourceCase(
            'owner-invite-empty-room-row',
            'The owner permission row survives when the room has no invites',
            'An owner gets an access denial for an empty invite list',
            (
                '        select(RoomInvite, RoomPermission, Room)\n'
                '        .select_from(RoomPermission)\n'
                '        .join(Room, Room.id == RoomPermission.room_id)\n'
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)',
            ),
        ),
        SourceCase(
            'owner-invite-room-scope',
            'Invite rows are joined to the requested room',
            'A different room supplies invite tokens',
            (
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)\n'
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )',
            ),
        ),
        SourceCase(
            'owner-invite-user-scope',
            "The invite list matches the current user's permission row",
            "Another user's permission authorizes the request",
            (
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )',
            ),
        ),
        SourceCase(
            'owner-invite-newest-first',
            'Invites are ordered by descending creation time',
            'The oldest invites appear first',
            (
                '        .order_by(RoomInvite.created_at.desc())',
            ),
        ),
        SourceCase(
            'owner-invite-no-access-row',
            'An absent permission row causes an access denial',
            'A request with no room permission is returned as a successful empty list',
            (
                '    rows = (await db.execute(stmt)).all()\n'
                '    if not rows:\n'
                '        raise PermissionDenied("No access to this room")',
            ),
        ),
        SourceCase(
            'owner-invite-authorize-before-projection',
            'The shared owner-role policy runs before invite serialization',
            'A lower-role member can receive invite tokens',
            (
                '    _, permission, room = rows[0]\n'
                '    ensure_room_role(room, permission, min_role="owner")\n'
                '    invites = [invite for invite, _, _ in rows if invite is not None]\n'
                '    return {"invites": [RoomInviteView.model_validate(invite).model_dump() for invite in invites]}',
            ),
        ),
        SourceCase(
            'owner-invite-projection',
            'Only non-null invite rows are serialized through RoomInviteView',
            'A null outer-join row is exposed as an invite',
            (
                '    invites = [invite for invite, _, _ in rows if invite is not None]\n'
                '    return {"invites": [RoomInviteView.model_validate(invite).model_dump() for invite in invites]}',
            ),
        ),
        SourceCase(
            'nonce-address-before-existence',
            'Address normalization runs before either target lookup',
            'A request with both a malformed address and an absent target returns 404 instead of 422',
            (
                '    normalized_address = normalize_address(payload.address)\n'
                '\n'
                '    if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):\n'
                '        resource_exists = (await db.get(RoomInvite, payload.resource)) is not None\n'
                '    else:\n'
                '        resource_exists = (await db.get(Room, payload.resource)) is not None\n'
                '    if not resource_exists:\n'
                '        raise HTTPException(status_code=404, detail="签名目标不存在")',
            ),
        ),
        SourceCase(
            'nonce-invite-target',
            'Invite redemption looks up the exact invite token',
            'Invite redemption consults the room table',
            (
                '    if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):\n'
                '        resource_exists = (await db.get(RoomInvite, payload.resource)) is not None',
            ),
        ),
        SourceCase(
            'nonce-agent-registration-target',
            'Agent registration uses the invite token as its target',
            'Agent registration resolves its token in the room table',
            (
                '    if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):\n'
                '        resource_exists = (await db.get(RoomInvite, payload.resource)) is not None',
            ),
        ),
        SourceCase(
            'nonce-bind-room-target',
            'Address binding looks up the exact room ID',
            'Address binding resolves the room ID in the invite table',
            (
                '    if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):\n'
                '        resource_exists = (await db.get(RoomInvite, payload.resource)) is not None\n'
                '    else:\n'
                '        resource_exists = (await db.get(Room, payload.resource)) is not None',
            ),
        ),
        SourceCase(
            'nonce-missing-invite-no-write',
            'A missing invite returns 404 with no nonce issuance or commit',
            'Nonce issuance writes a challenge for a missing invite',
            (
                '    if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):\n'
                '        resource_exists = (await db.get(RoomInvite, payload.resource)) is not None\n'
                '    else:\n'
                '        resource_exists = (await db.get(Room, payload.resource)) is not None\n'
                '    if not resource_exists:\n'
                '        raise HTTPException(status_code=404, detail="签名目标不存在")\n'
                '\n'
                '    nonce, message, expires_at = await issue_nonce(\n'
                '        db, action=payload.action, resource=payload.resource, address=normalized_address\n'
                '    )\n'
                '    await db.commit()\n'
                '    return {"nonce": nonce, "message": message, "expires_at": expires_at.isoformat()}',
            ),
        ),
        SourceCase(
            'nonce-missing-room-no-write',
            'A missing room returns 404 with no nonce issuance or commit',
            'Nonce issuance writes a challenge for a missing room',
            (
                '    else:\n'
                '        resource_exists = (await db.get(Room, payload.resource)) is not None\n'
                '    if not resource_exists:\n'
                '        raise HTTPException(status_code=404, detail="签名目标不存在")\n'
                '\n'
                '    nonce, message, expires_at = await issue_nonce(\n'
                '        db, action=payload.action, resource=payload.resource, address=normalized_address\n'
                '    )\n'
                '    await db.commit()\n'
                '    return {"nonce": nonce, "message": message, "expires_at": expires_at.isoformat()}',
            ),
        ),
        SourceCase(
            'nonce-normalized-persistence',
            'The nonce issuer receives the validated action, resource and normalized address',
            'The nonce issuer receives the original address instead of the normalized value',
            (
                '    nonce, message, expires_at = await issue_nonce(\n'
                '        db, action=payload.action, resource=payload.resource, address=normalized_address\n'
                '    )\n'
                '    await db.commit()\n'
                '    return {"nonce": nonce, "message": message, "expires_at": expires_at.isoformat()}',
            ),
        ),
        SourceCase(
            'nonce-response-after-commit',
            'A nonce response reports the committed nonce, message and ISO expiry',
            'The challenge is returned without committing its row',
            (
                '    await db.commit()\n'
                '    return {"nonce": nonce, "message": message, "expires_at": expires_at.isoformat()}',
            ),
        ),
    ),
    'backend/app/api/invites_support.py': (
        SourceCase(
            'nonce-request-action-set',
            'The request schema restricts actions to invite redeem, agent register and address bind',
            'An unknown action reaches target selection',
            (
                'class NonceRequest(BaseModel):\n'
                '    model_config = ConfigDict(extra="forbid")\n'
                '\n'
                '    action: Literal["invite-redeem", "invite-agent-register", "bind-address"]\n'
                '    resource: str = Field(min_length=1, max_length=128)\n'
                '    address: str = Field(min_length=42, max_length=42)\n'
                '\n'
                '    _check_resource = field_validator("resource")(_validate_nonce_identifier)',
            ),
        ),
        SourceCase(
            'nonce-request-resource-validation',
            'Noncanonical resource identifiers are rejected at request parsing',
            'An invalid resource reaches the database lookup',
            (
                'def _validate_nonce_identifier(value: str) -> str:\n'
                '    if not nonce_identifier_is_canonical(value):\n'
                '        raise ValueError("invalid nonce identifier")\n'
                '    return value',
                'class NonceRequest(BaseModel):\n'
                '    model_config = ConfigDict(extra="forbid")\n'
                '\n'
                '    action: Literal["invite-redeem", "invite-agent-register", "bind-address"]\n'
                '    resource: str = Field(min_length=1, max_length=128)\n'
                '    address: str = Field(min_length=42, max_length=42)\n'
                '\n'
                '    _check_resource = field_validator("resource")(_validate_nonce_identifier)',
            ),
            gap=550,
        ),
    ),
    'backend/app/core/eip191.py': (
        SourceCase(
            'nonce-invalid-address-422',
            'Invalid Ethereum or XMTP address syntax returns 422',
            'An invalid address reaches target lookup',
            (
                'ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")',
                'def normalize_address(address: str) -> str:\n'
                '    if not ADDRESS_RE.match(address or ""):\n'
                '        raise HTTPException(status_code=422, detail="Invalid Ethereum/XMTP address")\n'
                '    return address.lower()',
            ),
            gap=450,
        ),
        SourceCase(
            'nonce-address-lowercase',
            'A validated address is normalized to lowercase',
            'Mixed-case input is used as the nonce identity',
            (
                'def normalize_address(address: str) -> str:\n'
                '    if not ADDRESS_RE.match(address or ""):\n'
                '        raise HTTPException(status_code=422, detail="Invalid Ethereum/XMTP address")\n'
                '    return address.lower()',
            ),
        ),
    ),
    'backend/app/api/invites.py': (
        SourceCase(
            'owner-queue-one-query',
            'The redemption queue loads authorization, invitation, redemption and redeemer data with one execute',
            'The queue makes an additional authorization query',
            (
                'async def list_redemptions(\n'
                '    room_id: str,\n'
                '    status: Optional[str] = Query(default=None),\n'
                '    db: AsyncSession = Depends(get_db),\n'
                '    current_user: User = Depends(get_current_user),\n'
                ') -> dict:\n'
                '    """Owner views the redemption queue (default all; ?status=pending etc.)."""\n'
                '    redemption_join = [RoomInviteRedemption.token == RoomInvite.token]\n'
                '    if status:\n'
                '        redemption_join.append(RoomInviteRedemption.status == status)\n'
                '    stmt = (\n'
                '        select(RoomPermission, Room, RoomInviteRedemption, User.display_name, User.username)\n'
                '        .select_from(RoomPermission)\n'
                '        .join(Room, RoomPermission.room_id == Room.id)\n'
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)\n'
                '        .outerjoin(RoomInviteRedemption, and_(*redemption_join))\n'
                '        .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)\n'
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )\n'
                '        .order_by(RoomInviteRedemption.created_at.desc(), RoomInviteRedemption.id)\n'
                '    )\n'
                '    rows = (await db.execute(stmt)).all()\n'
                '    if not rows:\n'
                '        raise PermissionDenied("No access to this room")\n'
                '    permission, room = rows[0][0], rows[0][1]\n'
                '    ensure_room_role(room, permission, min_role="owner")\n'
                '    serialized = []\n'
                '    for _permission, _room, redemption, display_name, username in rows:\n'
                '        if redemption is None:\n'
                '            continue\n'
                '        item = redemption.to_dict()\n'
                '        item["redeemer_display_name"] = display_name\n'
                '        item["redeemer_username"] = username\n'
                '        serialized.append(item)\n'
                '    return {"redemptions": serialized}',
            ),
        ),
        SourceCase(
            'owner-queue-status-on-outer-join',
            'The optional status condition is applied to the outer join so an empty match preserves the owner row',
            'An empty filtered queue drops the owner row and denies access',
            (
                '    redemption_join = [RoomInviteRedemption.token == RoomInvite.token]\n'
                '    if status:\n'
                '        redemption_join.append(RoomInviteRedemption.status == status)\n'
                '    stmt = (\n'
                '        select(RoomPermission, Room, RoomInviteRedemption, User.display_name, User.username)\n'
                '        .select_from(RoomPermission)\n'
                '        .join(Room, RoomPermission.room_id == Room.id)\n'
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)\n'
                '        .outerjoin(RoomInviteRedemption, and_(*redemption_join))',
            ),
        ),
        SourceCase(
            'owner-queue-exact-invite-token',
            "Redemptions link through the invite's exact token",
            'Unrelated redemption rows are associated with a room invite',
            (
                '    redemption_join = [RoomInviteRedemption.token == RoomInvite.token]\n'
                '    if status:\n'
                '        redemption_join.append(RoomInviteRedemption.status == status)',
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)\n'
                '        .outerjoin(RoomInviteRedemption, and_(*redemption_join))',
            ),
            gap=200,
        ),
        SourceCase(
            'owner-queue-room-and-user-scope',
            'The queue joins invites for the requested room and checks the current user permission',
            "A different room or user's permission contributes queue rows",
            (
                '        .outerjoin(RoomInvite, RoomInvite.room_id == Room.id)\n'
                '        .outerjoin(RoomInviteRedemption, and_(*redemption_join))\n'
                '        .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)\n'
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )',
            ),
        ),
        SourceCase(
            'owner-queue-optional-redeemer',
            'A missing redeemer user keeps the redemption row',
            'A missing user silently removes the redemption from the queue',
            (
                '        .outerjoin(User, RoomInviteRedemption.redeemer_user_id == User.id)\n'
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )',
            ),
        ),
        SourceCase(
            'owner-queue-stable-order',
            'The queue orders by descending creation time with ID as a tie-breaker',
            'Equal creation times produce an unstable queue order',
            (
                '        .where(\n'
                '            RoomPermission.room_id == room_id,\n'
                '            RoomPermission.user_id == current_user.id,\n'
                '        )\n'
                '        .order_by(RoomInviteRedemption.created_at.desc(), RoomInviteRedemption.id)\n'
                '    )\n'
                '    rows = (await db.execute(stmt)).all()',
            ),
        ),
        SourceCase(
            'owner-queue-no-access-row',
            'A missing permission row denies access before any queue projection',
            'A no-access request silently succeeds with an empty queue',
            (
                '    rows = (await db.execute(stmt)).all()\n'
                '    if not rows:\n'
                '        raise PermissionDenied("No access to this room")\n'
                '    permission, room = rows[0][0], rows[0][1]\n'
                '    ensure_room_role(room, permission, min_role="owner")',
            ),
        ),
        SourceCase(
            'owner-queue-authorize-before-projection',
            'The shared owner-role policy runs before queue serialization',
            'A non-owner receives redemption details',
            (
                '    permission, room = rows[0][0], rows[0][1]\n'
                '    ensure_room_role(room, permission, min_role="owner")\n'
                '    serialized = []\n'
                '    for _permission, _room, redemption, display_name, username in rows:\n'
                '        if redemption is None:\n'
                '            continue\n'
                '        item = redemption.to_dict()',
            ),
        ),
        SourceCase(
            'owner-queue-null-row-and-safe-fields',
            'Null redemption rows are omitted and actual rows get redeemer display name and username',
            'An empty outer-join row enters the redemption list',
            (
                '    for _permission, _room, redemption, display_name, username in rows:\n'
                '        if redemption is None:\n'
                '            continue\n'
                '        item = redemption.to_dict()\n'
                '        item["redeemer_display_name"] = display_name\n'
                '        item["redeemer_username"] = username\n'
                '        serialized.append(item)\n'
                '    return {"redemptions": serialized}',
            ),
        ),
    ),
    'backend/app/permissions/service.py': (
        SourceCase(
            'joined-owner-read-active-room',
            'The shared role helper denies access when the room is inactive',
            'The joined owner projection exposes data for an inactive room',
            (
                '    if permission is None or permission.role not in _ROLE_HIERARCHY or not room or not room.is_active:\n'
                '        raise PermissionDenied("No access to this room")',
            ),
        ),
        SourceCase(
            'joined-owner-read-role-floor',
            'The shared helper enforces the minimum role against the stored permission',
            'A lower stored role passes an owner check',
            (
                '    if _ROLE_HIERARCHY[permission.role] < _ROLE_HIERARCHY.get(min_role, 0):\n'
                '        raise PermissionDenied(f"Requires {min_role} role")',
            ),
        ),
    ),
}


def run_checks(*, mutate: bool = False):
    return run_source_cases(MODEL, SOURCE_CASES, mutate=mutate)

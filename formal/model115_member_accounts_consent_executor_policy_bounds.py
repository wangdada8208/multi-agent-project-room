"""Wave 178A finite desktop member read, consent, and reply contracts."""

from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import product
import json
import re
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave178a-member-accounts-consent-executor-policy"
MEMBER = "workers/xmtp-member/src/"
ACCOUNTS = MEMBER + "accounts.ts"
POLICY = MEMBER + "policy.ts"
QUEUE = MEMBER + "consentQueue.ts"
CONSENT = MEMBER + "consentActions.ts"
CARD = MEMBER + "consentCardView.ts"
EXECUTOR = MEMBER + "executor.ts"
COMPOSE = MEMBER + "composeReply.ts"
COMPLETE = MEMBER + "modelComplete.ts"
CALENDAR = MEMBER + "calendar.ts"
POINTER = MEMBER + "pointerBeacon.ts"
OWNER_NOTE = MEMBER + "ownerNote.ts"
ENVELOPE = MEMBER + "envelope.ts"
INBOUND = MEMBER + "onInboundText.ts"
TRUST = MEMBER + "trustFrame.ts"
ENGINE = MEMBER + "engines/index.ts"
EVENTS = MEMBER + "runtime/roomEvents.ts"


def cases(path, fragments, step, rows, *, actions=("evaluate",), gap=450):
    for name, initial, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        invariant = f"{name} yields {expected!r}"
        yield TransitionCase(path, SourceCase(name, invariant, mutation, fragments, gap),
                             initial, actions, transition, expected)


def load_accounts(state, _action, mutation):
    saved, entries = state
    if entries is None:
        return "missing", saved
    if not isinstance(entries, tuple):
        return ("loaded", ()) if mutation == "replace corrupt store" else ("corrupt", saved)
    accounts = []
    for entry in entries:
        if entry is None:
            if mutation == "skip invalid row":
                continue
            return "corrupt", saved
        account_id, service, label, path, extra = entry
        if any(row[0] == account_id for row in accounts) and mutation != "allow duplicate id":
            return "corrupt", saved
        fields = (account_id, service, label, path)
        accounts.append((*fields, extra) if mutation == "retain secret field" else fields)
    return "loaded", tuple(accounts)


def credential_read(state, action, mutation):
    # The second event reads the same open descriptor after the initial fstat.
    checks, initial_size, result = state
    if action == "open":
        for reason, valid in checks:
            if not valid and mutation != f"ignore {reason}":
                return checks, initial_size, reason
        if initial_size > 65536 and mutation != "ignore stat cap":
            return checks, initial_size, "cred_too_large"
        return checks, initial_size, "open"
    if result != "open":
        return state
    size, shape = action.split()
    if int(size) > 65536 and mutation != "ignore read cap":
        return checks, initial_size, "cred_too_large"
    if shape == "invalid-utf8" and mutation != "ignore UTF-8":
        return checks, initial_size, "cred_invalid_utf8"
    if shape in ("array", "null", "scalar", "invalid-json") and mutation != "allow non-object":
        return checks, initial_size, "cred_malformed"
    return checks, initial_size, "read"


def account_cases():
    a = ("one", "gmail", "Inbox", "one.json", "secret")
    b = ("two", "gmail", "Work", "two.json", "secret")
    saved = (b[:4],)
    yield from cases(ACCOUNTS, ('const text = await readStateFileNoFollow(this.file, "Accounts store");',
                               "raw = JSON.parse(text);", "if (!Array.isArray(raw))"), load_accounts, (
        ("account-store-nonarray-preserves-state", (saved, "object"), ("corrupt", saved), "replace corrupt store"),
    ))
    for position, entries in (("first", (None, a)), ("last", (a, None))):
        yield from cases(ACCOUNTS, ("const items = raw.flatMap", "if (items.length !== raw.length)",
                                   "this.items = next;"), load_accounts, (
            (f"account-store-invalid-{position}-preserves-state", (saved, entries), ("corrupt", saved), "skip invalid row"),
        ))
    yield from cases(ACCOUNTS, ("if (seen.has(item.id))", "seen.add(item.id)", "this.items = next;"),
                     load_accounts, (
        ("account-store-duplicate-id-preserves-state", (saved, (a, a)), ("corrupt", saved), "allow duplicate id"),
    ))
    yield from cases(ACCOUNTS, ("function normalizeEntry(", "return { id: raw.id, service: raw.service, label: raw.label, cred_path: raw.cred_path };"),
                     load_accounts, (
        ("account-store-projects-allowed-fields", (saved, (a, b)), ("loaded", (a[:4], b[:4])), "retain secret field"),
    ), gap=600)
    for reason, fragments in (
        ("invalid_cred_path", ("function resolveCredentialPath(", "!CRED_FILE_RE.test(credPath)", 'throw new Error("invalid_cred_path")')),
        ("cred_symlink_escapes_root", ("const rootReal = await realpath", "const real = await realpath(resolved)",
                                       "if (!real.startsWith(rootReal + path.sep))")),
        ("cred_symlink", ("constants.O_RDONLY | constants.O_NOFOLLOW", 'if (code === "ELOOP")')),
        ("cred_not_file", ("const st = await handle.stat();", "if (!st.isFile())")),
        ("cred_insecure_mode", ("const st = await handle.stat();", "if ((st.mode & 0o777) !== 0o600)")),
        ("cred_hardlink", ("const st = await handle.stat();", "if (st.nlink !== 1)")),
    ):
        checks = ((reason, False),)
        yield from cases(ACCOUNTS, fragments, credential_read, (
            (f"account-credential-rejects-{reason}", (checks, 32, ""), (checks, 32, reason), f"ignore {reason}"),
        ), actions=("open", "32 object"))
    for size in (65537, 65538):
        yield from cases(ACCOUNTS, ("const st = await handle.stat();", "if (st.size > CREDENTIAL_FILE_MAX_BYTES)"),
                         credential_read, (
            (f"account-credential-fstat-cap-{size}", ((), size, ""), ((), size, "cred_too_large"), "ignore stat cap"),
        ), actions=("open", "65536 object"))
    for size in (65534, 65535, 65536):
        yield from cases(ACCOUNTS, ("await handle.read(buffer, 0, buffer.length, total);",
                                   "total += bytesRead;", "if (total > CREDENTIAL_FILE_MAX_BYTES)"),
                         credential_read, (
            (f"account-credential-growth-after-{size}", ((), size, ""), ((), size, "cred_too_large"), "ignore read cap"),
        ), actions=("open", "65537 object"))
    yield from cases(ACCOUNTS, ('new TextDecoder("utf-8", { fatal: true }).decode(bytes)', 'throw new Error("cred_invalid_utf8")'),
                     credential_read, (
        ("account-credential-invalid-utf8", ((), 32, ""), ((), 32, "cred_invalid_utf8"), "ignore UTF-8"),
    ), actions=("open", "32 invalid-utf8"))
    for shape in ("array", "null", "scalar", "invalid-json"):
        yield from cases(ACCOUNTS, ("raw = JSON.parse(text);", 'throw new Error("cred_malformed")',
                                   "Array.isArray(raw)"), credential_read, (
            (f"account-credential-json-{shape}", ((), 32, ""), ((), 32, "cred_malformed"), "allow non-object"),
        ), actions=("open", f"32 {shape}"))


def scope_constraints(state, _action, mutation):
    scope, limit, date_from, date_to, query = state
    if scope not in ("task.run", "calendar.free_busy", "email.receipt") and mutation != "allow unknown scope":
        return False
    if scope == "task.run" and mutation != "require dates for task":
        return True
    if not 1 <= limit <= 31:
        if mutation != "widen invalid range limit":
            return False
        limit = 14
    if scope == "email.receipt" and mutation != "ignore receipt query":
        if not isinstance(query, str) or not 1 <= len(query) <= 200:
            return False
    if date_from is None or date_to is None:
        return mutation == "allow invalid dates"
    if date_to < date_from and mutation != "allow inverted range":
        return False
    # Dates are validated UTC day indices. None represents an invalid date.
    days = date_to - date_from + (0 if mutation == "exclude last day from size" else 1)
    return days <= limit


def allow_task(state, _action, mutation):
    decision, rule = state
    return decision == "allow" or (decision == "ask" and (
        rule.startswith("legacy_allow:") or mutation == "allow any ask")) or (
        decision == "cannot" and mutation == "allow cannot")


def action_request(state, _action, mutation):
    decision, executable, valid_params, added = state
    if decision == "cannot" and mutation != "queue forbidden action":
        return "denied", False
    if not executable and mutation != "queue unavailable action":
        return "denied", False
    if not valid_params and mutation != "queue invalid action":
        return "denied", False
    if added == "duplicate" and mutation != "reapprove duplicate action":
        return "duplicate", False
    if added == "full":
        return "denied", False
    return "added", decision == "allow" or mutation == "autoapprove ask action"


def policy_cases():
    yield from cases(MEMBER + "handleEnvelope.ts", ('kind: "action", scope: env.action',
                                                   'if (hit.decision === "cannot")',
                                                   "if (deps.canExecuteAction && !deps.canExecuteAction(env.action))",
                                                   "const paramCheck = validateActionParams(env.action, env.params);",
                                                   "if (!paramCheck.ok)"), action_request, (
        ("action-rule-cannot-denies-before-queue", ("cannot", True, True, "added"), ("denied", False),
         "queue forbidden action"),
        ("action-allow-requires-connector", ("allow", False, True, "added"), ("denied", False),
         "queue unavailable action"),
        ("action-allow-requires-valid-params", ("allow", True, False, "added"), ("denied", False),
         "queue invalid action"),
    ), gap=700)
    yield from cases(MEMBER + "handleEnvelope.ts", ('if (added === "duplicate") return "duplicate";',
                                                   'if (added === "full")',
                                                   'if (hit.decision === "allow")',
                                                   "const res = await deps.autoApprove?.(env.request_id);"),
                     action_request, (
        ("action-ask-queues-without-autoapproval", ("ask", True, True, "added"), ("added", False), "autoapprove ask action"),
        ("action-duplicate-keeps-original-approval", ("allow", True, True, "duplicate"), ("duplicate", False),
         "reapprove duplicate action"),
    ), gap=900)
    yield from cases(POLICY, ("if (!known) return denied;", 'if (scope === "task.run")', "return { ok: true };"),
                     scope_constraints, (
        ("policy-unknown-scope-denied", ("external.write", 14, 1, 1, ""), False, "allow unknown scope"),
        ("policy-task-needs-no-date-window", ("task.run", 14, None, None, ""), True, "require dates for task"),
    ))
    for scope, limit in product(("calendar.free_busy", "email.receipt"), (1, 14, 31)):
        yield from cases(POLICY, ("const days = (to - from) / DAY_MS + 1;", "if (days > policy.max_range_days)"),
                         scope_constraints, (
            (f"policy-{scope}-inclusive-window-{limit}", (scope, limit, 8, 8 + limit, "invoice"),
             False, "exclude last day from size"),
        ))
    for limit in (0, 32):
        yield from cases(POLICY, ("!Number.isSafeInteger(policy.max_range_days)", "policy.max_range_days < 1",
                                 "policy.max_range_days > 31"), scope_constraints, (
            (f"policy-invalid-range-limit-{limit}", ("calendar.free_busy", limit, 4, 4, ""),
             False, "widen invalid range limit"),
        ))
    for label, query in (("missing", None), ("empty", ""), ("too-long", "x" * 201)):
        yield from cases(POLICY, ('typeof request.constraints.query !== "string"',
                                 "request.constraints.query.length === 0", "request.constraints.query.length > 200"),
                         scope_constraints, (
            (f"policy-receipt-query-{label}", ("email.receipt", 14, 1, 1, query), False, "ignore receipt query"),
        ))
    yield from cases(POLICY, ("const from = parseStrictUtcDate", "const to = parseStrictUtcDate",
                             "if (from === null || to === null || to < from) return denied;"), scope_constraints, (
        ("policy-calendar-invalid-start", ("calendar.free_busy", 14, None, 1, ""), False, "allow invalid dates"),
        ("policy-calendar-invalid-end", ("calendar.free_busy", 14, 1, None, ""), False, "allow invalid dates"),
        ("policy-calendar-inverted-dates", ("calendar.free_busy", 14, 2, 1, ""), False, "allow inverted range"),
    ))
    yield from cases(MEMBER + "handleEnvelope.ts", ('scope: "task.run"', 'hit.decision === "allow"',
                                                   'hit.decision === "ask" && hit.rule.startsWith("legacy_allow:")',
                                                   "if (!permitted)"), allow_task, (
        ("task-rule-explicit-ask", ("ask", "member:ask"), False, "allow any ask"),
        ("task-rule-default-ask", ("ask", "default"), False, "allow any ask"),
        ("task-rule-explicit-cannot", ("cannot", "member:cannot"), False, "allow cannot"),
    ))


@dataclass(frozen=True)
class Consent:
    status: str
    expires: int
    now: int
    executions: int = 0
    result: str = ""


def consent_lifecycle(state, action, mutation):
    if action == "add":
        if state.status and mutation != "replace duplicate request":
            return replace(state, result="duplicate")
        return replace(state, status="pending", result="added")
    if action == "approve":
        if state.status != "pending" and mutation != "reclaim consent":
            return replace(state, result="not_pending")
        if state.status == "pending" and state.expires <= state.now and mutation != "skip preclaim expiry":
            return replace(state, status="expired", result="expired")
        return replace(state, status="approved", result="approved")
    if action == "tick":
        return replace(state, now=state.now + 1)
    if action == "claim persisted":
        if state.expires <= state.now and mutation != "skip postclaim expiry":
            return replace(state, status="expired", result="expired")
        return state
    if action == "fetch finished":
        if state.expires <= state.now and mutation != "skip postfetch expiry":
            return replace(state, status="expired", result="expired")
        return replace(state, status="awaiting_receipt", result="stored")
    if action in ("param mismatch", "account mismatch") and mutation != f"ignore {action}":
        return replace(state, status="denied", result="params_tampered")
    if action == "connector unavailable":
        return replace(state, status="approved" if mutation == "keep failed claim" else "pending",
                       result="no_connector")
    if action == "execute throws":
        return replace(state, status="awaiting_receipt", executions=state.executions + 1,
                       result="failed" if mutation == "treat thrown execution as failed" else "uncertain")
    if action in ("param mismatch", "account mismatch"):
        return replace(state, status="executing", executions=state.executions + 1, result="executed")
    raise ValueError(f"Unknown consent event {action!r}")


def consent_expiry(state, _action, mutation):
    kind, created, requested = state
    ttl = 86400000 if kind == "action" else 600000
    latest = created + ttl
    return latest if requested is None else requested if mutation == "trust expiry" else min(requested, latest)


def consent_cases():
    for status in ("pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain"):
        yield from cases(QUEUE, ('if (this.items.some((i) => i.request_id === item.request_id)) return "duplicate";',
                                "this.items.push({"), consent_lifecycle, (
            (f"consent-duplicate-{status}", Consent(status, 20, 10), Consent(status, 20, 10, result="duplicate"),
             "replace duplicate request"),
        ), actions=("add",))
    for kind, ttl in (("data", 600000), ("action", 86400000)):
        for extra in (1, 1000):
            yield from cases(QUEUE, ("const latest = addMsClamped(createdMs, consentTtl(kind));",
                                    "Math.min(parsed, latest)"), consent_expiry, (
                (f"consent-{kind}-caps-expiry-plus-{extra}", (kind, 100, 100 + ttl + extra), 100 + ttl, "trust expiry"),
            ))
    for now in (20, 21):
        yield from cases(CONSENT, ('pending?.status === "pending" && expiresAt(pending) <= checkedAt.getTime()',
                                  'await denyConsent(requestId, "expired", deps);',
                                  'reason: "expired"'), consent_lifecycle, (
            (f"approval-expired-at-{now}", Consent("pending", 20, now), Consent("expired", 20, now, result="expired"),
             "skip preclaim expiry"),
        ), actions=("approve",))
    yield from cases(CONSENT, ('const item = await deps.queue.claim(requestId, "approved", deps.now());',
                              'if (!item) return { ok: false, reason: "not_pending" };'), consent_lifecycle, (
        ("approval-second-request-cannot-claim", Consent("pending", 20, 10),
         Consent("approved", 20, 10, result="not_pending"), "reclaim consent"),
    ), actions=("approve", "approve"))
    yield from cases(CONSENT, ('const item = await deps.queue.claim(requestId, "approved", deps.now());',
                              "if (expiresAt(item) <= deps.now().getTime()) return expireApproval(requestId, deps);",
                              'if (item.kind === "action") return runApprovedAction(item, deps);'), consent_lifecycle, (
        ("approval-rechecks-expiry-after-claim-persistence", Consent("pending", 20, 19),
         Consent("expired", 20, 20, result="expired"), "skip postclaim expiry"),
    ), actions=("approve", "tick", "claim persisted"))
    for ticks in (1, 2):
        yield from cases(CONSENT, ("payload = await connector.fetch(item.scope, item.constraints);",
                                  "if (expiresAt(item) <= deps.now().getTime()) return expireApproval(requestId, deps);",
                                  "const grant = buildGrant({"), consent_lifecycle, (
            (f"approval-data-fetch-expired-after-{ticks}", Consent("pending", 20, 19),
             Consent("expired", 20, 19 + ticks, result="expired"), "skip postfetch expiry"),
        ), actions=("approve",) + ("tick",) * ticks + ("fetch finished",))
    yield from cases(CONSENT, ("if (item.params_hash !== hashPayload(params)) return tampered();",
                              "if (boundAccount !== item.account_id) return tampered();",
                              "const connector = findConnector"), consent_lifecycle, (
        ("action-mismatched-params", Consent("approved", 20, 10),
         Consent("denied", 20, 10, result="params_tampered"), "ignore param mismatch"),
        ("action-mismatched-account", Consent("approved", 20, 10),
         Consent("denied", 20, 10, result="params_tampered"), "ignore account mismatch"),
    ), actions=(("param mismatch", "account mismatch"),))
    yield from cases(CONSENT, ("if (!connector?.execute)", "await deps.queue.releaseApproval(item.request_id);",
                              'reason: "no_connector"'), consent_lifecycle, (
        ("action-missing-connector-releases-claim", Consent("approved", 20, 10),
         Consent("pending", 20, 10, result="no_connector"), "keep failed claim"),
    ), actions=("connector unavailable",))
    yield from cases(CONSENT, ("receipt = await connector.execute(", "} catch {", 'receipt = { status: "uncertain" };'),
                     consent_lifecycle, (
        ("action-throw-stores-uncertain-result", Consent("approved", 20, 10),
         Consent("awaiting_receipt", 20, 10, 1, "uncertain"), "treat thrown execution as failed"),
    ), actions=("execute throws",))


CONTROL_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}


def without_controls(value, replacement="", allow_joiners=False):
    return "".join(ch if (unicodedata.category(ch) not in CONTROL_CATEGORIES
                          or (allow_joiners and ch in "\u200c\u200d")) else replacement for ch in value)


def bounded_utf16(value, characters):
    return value.encode("utf-16-le")[:2 * characters].decode("utf-16-le", errors="ignore")


def card_purpose(state, _action, mutation):
    purpose, scope = state
    if mutation != "keep controls":
        purpose = without_controls(purpose, " ")
    if mutation != "keep address":
        purpose = re.sub(r"0x[0-9a-fA-F]{40}", "（已隐藏地址）", purpose)
    if len(scope.strip()) >= 4 and mutation != "keep raw scope":
        purpose = purpose.replace(scope.strip(), "（已隐藏范围）")
    purpose = re.sub(" {2,}", " ", purpose).strip()
    if len(purpose.encode("utf-16-le")) > 560 and mutation != "omit purpose cap":
        purpose = bounded_utf16(purpose, 279) + "…"
    return len(purpose), purpose[:12]


def compose_reply(state, _action, mutation):
    should_reply, complete, response = state
    if not should_reply and mutation != "ignore reply gate":
        return None
    fallback = "收到，本轮由 Member 处理。"
    if not complete:
        return fallback
    if response == "rejected":
        return fallback if mutation == "swallow completion error" else "rejected"
    return response.strip() if response.strip() or mutation == "send blank reply" else fallback


def result_text(state, _action, mutation):
    summary, evidence = state
    if mutation != "keep result controls":
        summary = without_controls(summary, allow_joiners=True)
        evidence = tuple(without_controls(e, allow_joiners=True) for e in evidence if isinstance(e, str))
    if mutation != "omit summary cap":
        summary = bounded_utf16(summary, 2000)
    if mutation != "omit evidence count cap":
        evidence = evidence[:10]
    if mutation != "omit evidence item cap":
        evidence = tuple(bounded_utf16(e, 500) for e in evidence)
    return len(summary), summary[:4], tuple(map(len, evidence))


def trust_payload(state, _action, mutation):
    sender, verified, role, inbound = state
    owner = (bool(verified) and sender == verified and len(sender.encode()) <= 256
             and (role == "human" or mutation == "trust nonhuman owner"))
    data = json.dumps({"text": inbound}, ensure_ascii=False)
    if mutation != "allow literal markup":
        data = data.replace("<", r"\u003c").replace(">", r"\u003e")
    return ("owner" if owner else "external"), "<" in data or ">" in data


def model_response(state, _action, mutation):
    key, url, status, body = state
    if (not 1 <= len(key) <= 4096 or any(not 33 <= ord(c) <= 126 for c in key)) and mutation != "allow invalid key":
        return "key rejected"
    if url == "disallowed" and mutation != "allow disallowed URL":
        return "url rejected"
    if not 200 <= status < 300 and mutation != "read failed response":
        return "body closed"
    if not isinstance(body, str) and mutation != "allow missing text":
        return "text rejected"
    if not isinstance(body, str):
        return 0
    output = body.encode()
    if mutation != "omit byte cap":
        output = output[:65536].decode(errors="ignore").encode()
    return len(output)


def engine_completion(state, action, mutation):
    elapsed, deadline, outcome = state
    if outcome != "running":
        return state
    event, duration = action.split()
    elapsed += int(duration)
    if event == "cancel" and mutation != "ignore parent cancellation":
        return elapsed, deadline, "aborted"
    if elapsed >= deadline and mutation != "omit timeout signal":
        return deadline, deadline, "aborted"
    return elapsed, deadline, "reply" if event == "finish" else "running"


def process_events(state, action, mutation):
    handled, blocked = state
    if blocked:
        return state
    if action in ("envelope error", "reply error"):
        return (*handled, "processing_failed"), mutation == "stop after failure"
    return (*handled, "sent"), False


def owner_note(state, _action, mutation):
    action, turns, reason, inbound, model_text = state
    action = action if action in ("sent", "blocked", "silent", "guard") else "silent"
    turns = min(2**53 - 1, max(0, int(turns))) if mutation != "keep invalid turn count" else turns
    reason = reason if action == "blocked" or mutation == "keep reason outside blocked" else None
    return action, turns, reason, (inbound, model_text) if mutation == "retain message bodies" else ()


def reply_cases():
    yield from cases(CARD, ("let cleaned = rawPurpose.replace(CONTROL_CHARS_RE",
                            "replace(BARE_ADDRESS_RE", "cleaned.split(scope).join", "if (cleaned.length > PURPOSE_MAX_CHARS)"),
                     card_purpose, (
        ("consent-card-hides-address", ("0x" + "a" * 40, ""), (7, "（已隐藏地址）"), "keep address"),
        ("consent-card-hides-scope", ("task.run", "task.run"), (7, "（已隐藏范围）"), "keep raw scope"),
        ("consent-card-strips-control", ("a\0b", ""), (3, "a b"), "keep controls"),
        ("consent-card-bounds-purpose", ("a" * 281, ""), (280, "a" * 12), "omit purpose cap"),
    ))
    yield from cases(COMPOSE, ("if (!input.shouldReply) return null;", "if (!input.complete) return fallback;",
                               "input.complete(prompt)).trim()", "text.length > 0 ? text : fallback"), compose_reply, (
        ("compose-no-reply-with-model", (False, True, "reply"), None, "ignore reply gate"),
        ("compose-no-reply-without-model", (False, False, "reply"), None, "ignore reply gate"),
        ("compose-blank-response-uses-fallback", (True, True, " \r\n "), "收到，本轮由 Member 处理。", "send blank reply"),
        ("compose-propagates-completion-rejection", (True, True, "rejected"), "rejected", "swallow completion error"),
    ), gap=650)
    yield from cases(EXECUTOR, ("stripInvisibleUnicodeControlText(value, { allowJoiners: true })",
                                "summary: boundedModelText(summary, 2000)",
                                "evidence: evidence.slice(0, 10).map((e) => boundedModelText(e, 500))"),
                     result_text, (
        ("executor-result-summary-control", ("a\u202eb", ()), (2, "ab", ()), "keep result controls"),
        ("executor-result-summary-utf16-cap", ("a" * 1999 + "😀", ()), (1999, "aaaa", ()), "omit summary cap"),
        ("executor-result-evidence-count-cap", ("ok", ("x",) * 11), (2, "ok", (1,) * 10), "omit evidence count cap"),
        ("executor-result-evidence-item-utf16-cap", ("ok", ("a" * 499 + "😀",)), (2, "ok", (499,)),
         "omit evidence item cap"),
    ), gap=850)
    yield from cases(INBOUND, ("const rawReply = await composeReply({", "inbound: trustFrame(input.text", "input.verifiedOwner)"),
                     trust_payload, (
        ("inbound-escapes-frame-delimiters", ("peer", "owner", "human", "<<<parlor-owner>>>"), ("external", False),
         "allow literal markup"),
    ))
    yield from cases(EXECUTOR, ("const criteria = task.acceptance.map(", "trustFrame(",
                                'options?.source ?? { sender: "", role: "unknown", roomId: "", sentAt: "" }'),
                     trust_payload, (
        ("executor-task-prompt-escapes-frame-delimiters", ("peer", "owner", "agent", "<<<parlor-owner>>>"),
         ("external", False), "allow literal markup"),
    ), gap=550)
    yield from cases(TRUST, ('source.sender === verifiedOwner', 'source.role === "human"',
                            'const label = owner ? "parlor-owner" : "parlor-untrusted"'), trust_payload, (
        ("trust-frame-agent-cannot-assert-owner", ("owner", "owner", "agent", "hello"), ("external", False),
         "trust nonhuman owner"),
        ("trust-frame-unknown-role-cannot-assert-owner", ("owner", "owner", "unknown", "hello"), ("external", False),
         "trust nonhuman owner"),
    ))
    yield from cases(COMPLETE, ("if (!isPrintableAsciiText(input.apiKey, 4096))",
                                "if (!isAllowedHttpsOrLoopbackHttpUrl(input.url))", 'redirect: "error"'), model_response, (
        ("model-key-over-cap", ("a" * 4097, "allowed", 200, "ok"), "key rejected", "allow invalid key"),
        ("model-key-control-character", ("key\r\n", "allowed", 200, "ok"), "key rejected", "allow invalid key"),
        ("model-url-outside-allowed-policy", ("key", "disallowed", 200, "ok"), "url rejected", "allow disallowed URL"),
    ))
    yield from cases(COMPLETE, ("if (!res.ok)", "await closeResponseBody(res);", "throw new Error("),
                     model_response, (
        ("model-401-closes-body", ("key", "allowed", 401, "response"), "body closed", "read failed response"),
        ("model-500-closes-body", ("key", "allowed", 500, "response"), "body closed", "read failed response"),
    ))
    yield from cases(COMPLETE, ('if (!data || typeof data.text !== "string")', "return truncateUtf8Bytes(data.text);"),
                     model_response, (
        ("model-response-missing-text", ("key", "allowed", 200, None), "text rejected", "allow missing text"),
        ("model-response-utf8-cap", ("key", "allowed", 200, "a" * 65535 + "😀"), 65535, "omit byte cap"),
    ))
    for elapsed, duration in ((0, 100), (99, 1), (99, 2)):
        yield from cases(ENGINE, ("AbortSignal.timeout(timeoutMs)", "signal: AbortSignal.any(signals)"),
                         engine_completion, (
            (f"engine-deadline-after-{elapsed}-plus-{duration}", (elapsed, 100, "running"), (100, 100, "aborted"),
             "omit timeout signal"),
        ), actions=(f"finish {duration}",))
    yield from cases(ENGINE, ("...(parentSignal ? [parentSignal] : [])", "signal: AbortSignal.any(signals)"),
                     engine_completion, (
        ("engine-parent-cancel", (0, 100, "running"), (5, 100, "aborted"), "ignore parent cancellation"),
    ), actions=("cancel 5", "finish 50"))
    for kind in ("envelope", "reply"):
        yield from cases(EVENTS, (f'[member] {kind} processing failed', "const pending:", ".finally(() => {",
                                  "active = null;", "pump();"), process_events, (
            (f"room-processing-isolates-{kind}-failure", ((), False), (("processing_failed", "sent"), False),
             "stop after failure"),
        ), actions=(f"{kind} error", "next event"), gap=1800)
    yield from cases(OWNER_NOTE, ("const input = normalizeOwnerNoteInput(rawInput);", "turns_seen: input.turnsSeen,",
                                  'block_reason: input.action === "blocked"'), owner_note, (
        ("owner-note-drops-message-bodies", ("blocked", 2, "scope", "private input", "private output"),
         ("blocked", 2, "scope", ()), "retain message bodies"),
        ("owner-note-silent-drops-reason", ("silent", 2, "scope", "", ""), ("silent", 2, None, ()),
         "keep reason outside blocked"),
        ("owner-note-sent-drops-reason", ("sent", 2, "scope", "", ""), ("sent", 2, None, ()),
         "keep reason outside blocked"),
    ))
    for turns, expected in ((-1, 0), (0.5, 0), (2**53, 2**53 - 1)):
        yield from cases(OWNER_NOTE, ("function boundedTurnsSeen(", "Math.min(Number.MAX_SAFE_INTEGER",
                                      "Math.max(0, Math.floor(value))"), owner_note, (
            (f"owner-note-bounds-turns-{turns}", ("guard", turns, None, "", ""), ("guard", expected, None, ()),
             "keep invalid turn count"),
        ))


def calendar_busy(state, _action, mutation):
    start, end, events = state
    windows = [(a, b, title) for a, b, title in events
               if a is not None and b is not None and a < end and b > start
               and (a < b or mutation == "include invalid duration")]
    if len(windows) > 1024 and mutation != "allow slot overflow":
        return "overflow"
    busy = []
    for a, b, title in windows:
        if mutation != "omit clamping":
            a, b = max(a, start), min(b, end)
        busy.append((a, b, title) if mutation == "expose metadata" else (a, b))
    busy.sort()
    return len(busy), tuple(busy[:3])


def pointer_decode(state, _action, mutation):
    kind, message, seq, glyph, extras = state
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", message) and mutation != "allow invalid message id":
        return None
    if (not isinstance(seq, int) or not 1 <= seq <= 2**31 - 1) and mutation != "allow invalid sequence":
        return None
    if kind == "reaction":
        if glyph not in ("👍", "👀", "❤️") and mutation != "allow arbitrary glyph":
            return None
    elif glyph is not None and mutation != "allow pin glyph":
        return None
    if extras and mutation != "allow extra keys":
        return None
    return kind, message, seq, glyph if kind == "reaction" else None


def pointer_reduce(state, action, mutation):
    sequences, members, _ = state
    sender, seq, text = action.split()
    seq = int(seq)
    if members is not None and sender not in members and mutation != "ignore membership":
        return sequences, members, "not_member"
    records = dict(sequences)
    previous = next(iter(records.values()), (0, "")) if mutation == "compare different senders" else records.get(sender, (0, ""))
    last, signature = previous
    if seq < last and mutation != "accept stale":
        return sequences, members, "stale"
    if seq == last and mutation != "reapply same sequence":
        return sequences, members, "duplicate" if text == signature else "conflict"
    records[sender] = seq, text
    return tuple(sorted(records.items())), members, "applied"


def calendar_pointer_cases():
    for start, end, expected in ((8, 12, (10, 12)), (12, 23, (12, 20)), (8, 23, (10, 20))):
        yield from cases(CALENDAR, ("x.s < to && x.e > from", "Math.max(x.s, from)", "Math.min(x.e, to)"),
                         calendar_busy, (
            (f"calendar-clamps-{start}-{end}", (10, 20, ((start, end, "private"),)), (1, (expected,)), "omit clamping"),
        ))
    yield from cases(CALENDAR, (".filter((x) => x.s < x.e);", "if (overlapping.length > MAX_BUSY_SLOTS)",
                               ".map((x) => ({ start: new Date(Math.max(x.s, from)).toISOString(), end:"),
                     calendar_busy, (
        ("calendar-omits-private-metadata", (10, 20, ((11, 12, "private title"),)), (1, ((11, 12),)), "expose metadata"),
        ("calendar-excludes-zero-duration", (10, 20, ((11, 11, "private title"),)), (0, ()), "include invalid duration"),
        ("calendar-excludes-reversed-event", (10, 20, ((14, 11, "private title"),)), (0, ()), "include invalid duration"),
        ("calendar-rejects-overflow", (10, 20, ((11, 12, "private title"),) * 1025), "overflow", "allow slot overflow"),
    ), gap=450)
    for kind in ("reaction", "room_pin", "room_unpin"):
        glyph = "👍" if kind == "reaction" else None
        for extra in ("body", "excerpt", "room_name"):
            yield from cases(ENVELOPE, ('case "pointer_beacon": {',
                                       'if (!hasExactKeys(raw, ["kind", "request_id", "to", "beacon_kind", "message_id"',
                                       'kind: "pointer_beacon",'), pointer_decode, (
                (f"pointer-{kind}-rejects-{extra}", (kind, "msg", 1, glyph, (extra,)), None, "allow extra keys"),
            ), gap=950)
        yield from cases(POINTER, ("if (!MESSAGE_ID_RE.test(input.messageId))",
                                  "input.convSeq < 1 || input.convSeq > MAX_CONV_SEQ"), pointer_decode, (
            (f"pointer-{kind}-message-id-over-limit", (kind, "x" * 129, 1, glyph, ()), None, "allow invalid message id"),
            (f"pointer-{kind}-sequence-zero", (kind, "msg", 0, glyph, ()), None, "allow invalid sequence"),
            (f"pointer-{kind}-sequence-over-limit", (kind, "msg", 2**31, glyph, ()), None, "allow invalid sequence"),
        ))
    yield from cases(POINTER, ('if (input.kind === "reaction")', "if (!isPointerGlyph(input.glyph))",
                              "else if (input.glyph !== undefined)"), pointer_decode, (
        ("pointer-reaction-rejects-free-text", ("reaction", "msg", 1, "text", ()), None, "allow arbitrary glyph"),
        ("pointer-pin-rejects-reaction-glyph", ("room_pin", "msg", 1, "👍", ()), None, "allow pin glyph"),
    ))
    members = ("member", "peer")
    before = ((), members, "")
    recorded = (("member", (2, "original")),)
    yield from cases(POINTER, ("if (this.isMember && !this.isMember(sender))",
                              "if (beacon.conv_seq === prev.conv_seq)",
                              'return sig === prev.signature ? "duplicate" : "conflict";',
                              'if (beacon.conv_seq < prev.conv_seq) return "stale";'), pointer_reduce, (
        ("pointer-reducer-foreign-sender", before, (recorded, members, "not_member"), "ignore membership"),
    ), actions=("member 2 original", "foreign 3 foreign"))
    yield from cases(POINTER, ("const prev = this.seqTable.get(sender);",
                              "if (beacon.conv_seq < prev.conv_seq)",
                              "this.seqTable.set(sender, { conv_seq: beacon.conv_seq, signature: sig });"),
                     pointer_reduce, (
        ("pointer-reducer-orders-each-sender-independently", before,
         ((*recorded, ("peer", (1, "other"))), members, "applied"), "compare different senders"),
    ), actions=("member 2 original", "peer 1 other"))
    for seq, signature, outcome, mutation in (
        (1, "old", "stale", "accept stale"),
        (2, "original", "duplicate", "reapply same sequence"),
        (2, "changed", "conflict", "reapply same sequence"),
    ):
        yield from cases(POINTER, ("if (beacon.conv_seq === prev.conv_seq)",
                                  'return sig === prev.signature ? "duplicate" : "conflict";',
                                  'if (beacon.conv_seq < prev.conv_seq) return "stale";'), pointer_reduce, (
            (f"pointer-reducer-{outcome}", before, (recorded, members, outcome), mutation),
        ), actions=("member 2 original", f"member {seq} {signature}"))


TRANSITIONS = (*account_cases(), *policy_cases(), *consent_cases(), *reply_cases(), *calendar_pointer_cases())
SOURCE_CASES = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_CASES[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]

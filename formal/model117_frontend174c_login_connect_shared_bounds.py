"""Wave 180A bounded models of public entry, auth, sharing, and connect flows."""

from collections import defaultdict
import re
from typing import NamedTuple
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave180a-frontend174c-login-connect-shared"
LOGIN = "frontend/src/pages/LoginPage.tsx"
DEMO = "frontend/src/pages/ConnectDemoPage.tsx"
CONNECT = "frontend/src/components/ConnectButton.tsx"
SHARE = "frontend/src/pages/SharedRoomPage.tsx"
SHARE_API = "frontend/src/lib/api/shared.ts"
LANDING = "frontend/src/pages/LandingPage.tsx"
APP = "frontend/src/App.tsx"
WASM_CHECK = "frontend/scripts/check-landing-wasm-graph.mjs"


def cases(path, family, step, fragments, rows, *, gap=450):
    for name, initial, actions, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", mutation, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


class Otp(NamedTuple):
    slots: tuple[str, ...]
    focus: int


def otp(state, event, mutation):
    action, raw = event.split(":", 1)
    index = state.focus
    if action == "ime" and mutation != "handle composing key":
        return state
    if action in ("ime", "backspace"):
        if index == 0 and mutation == "wrap left edge":
            return Otp(state.slots, 5)
        if index and (not state.slots[index] or mutation == "clear previous from filled slot"):
            if mutation == "keep previous digit":
                return Otp(state.slots, index - 1)
            index -= 1
            raw = ""
        else:
            return state
    if action in ("left", "right"):
        direction = -1 if action == "left" else 1
        target = index + direction
        return Otp(state.slots, target % 6 if mutation else max(0, min(5, target)))
    if action == "paste" and not raw and mutation != "apply empty paste":
        return state
    normalized = raw if mutation == "skip NFKC" else unicodedata.normalize("NFKC", raw)
    digits = normalized if mutation == "keep nondigits" else re.sub(r"[^0-9]", "", normalized)
    if raw and not digits and mutation != "erase slot on nondigits":
        return state
    start = 0 if len(digits) >= 6 and mutation != "start full paste at focus" else index
    replacement = tuple(digits if mutation == "skip truncation" else digits[:6 - start])
    next_slots = state.slots[:start] + (replacement or ("",)) + state.slots[start + (len(replacement) or 1):]
    target = start + len(replacement)
    if mutation != "skip focus clamp":
        target = min(5, target)
    return Otp(next_slots, target if replacement else index)


def otp_cases():
    blank = ("",) * 6
    full = tuple("654321")
    partial = ("6", "5", "", "", "", "")
    update = (
        'const digits = otpDigits(raw);', 'if (raw && !digits) return;',
        'const start = digits.length >= OTP_LENGTH ? 0 : index;',
        'const replacement = digits.slice(0, OTP_LENGTH - start);',
        'next.splice(start, replacement.length || 1, ...(replacement || [""]));',
    )
    yield from cases(LOGIN, "otp-edit", otp, update, (
        ("nondigits-ignore", Otp(full, 2), ("paste:abc",), Otp(full, 2), "erase slot on nondigits"),
        ("partial-paste-keeps-prefix", Otp(partial, 2), ("paste:1-2",), Otp(("6", "5", "1", "2", "", ""), 4), "keep nondigits"),
        ("short-paste-keeps-suffix", Otp(full, 1), ("paste:9 x",), Otp(tuple("694321"), 2), "keep nondigits"),
        ("complete-code-from-middle", Otp(blank, 3), ("paste:123456",), Otp(tuple("123456"), 5), "start full paste at focus"),
        ("complete-code-at-last", Otp(blank, 5), ("paste:123456",), Otp(tuple("123456"), 5), "start full paste at focus"),
        ("autofill-from-middle", Otp(blank, 2), ("input:123456",), Otp(tuple("123456"), 5), "start full paste at focus"),
        ("long-code-truncates", Otp(blank, 4), ("paste:123456789",), Otp(tuple("123456"), 5), "skip truncation"),
        ("short-overflow-at-last", Otp(full, 5), ("paste:98",), Otp(tuple("654329"), 5), "skip truncation"),
        ("short-overflow-at-penultimate", Otp(full, 4), ("paste:987",), Otp(tuple("654398"), 5), "skip truncation"),
        ("strip-separators-before-full-code", Otp(full, 4), ("paste:1-2-3-4-5-6",), Otp(tuple("123456"), 5), "keep nondigits"),
        ("enter-several-then-move", Otp(blank, 0), ("input:1", "input:2", "paste:3-4"), Otp(("1", "2", "3", "4", "", ""), 4), "keep nondigits"),
    ))
    yield from cases(LOGIN, "otp-normalize", otp, (r'return raw.normalize("NFKC").replace(/\D/g, "");',), (
        ("fullwidth", Otp(blank, 3), ("paste:１２３４５６",), Otp(tuple("123456"), 5), "skip NFKC"),
        ("compatibility-digits", Otp(blank, 0), ("input:①²",), Otp(("1", "2", "", "", "", ""), 2), "skip NFKC"),
        ("non-ascii-remaining-digits", Otp(full, 1), ("paste:١2",), Otp(tuple("624321"), 2), "keep nondigits"),
    ))
    yield from cases(LOGIN, "otp-key", otp, (
        'if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;',
        'if (event.key === "Backspace" && !value[index] && index > 0) {',
        'updateAt(index - 1, "");', 'focusAt(index - 1);',
    ), (
        ("empty-cell-backspace-clears-predecessor", Otp(partial, 2), ("backspace:",), Otp(("6", "", "", "", "", ""), 1), "keep previous digit"),
        ("two-backspaces-walk-left", Otp(partial, 2), ("backspace:", "backspace:"), Otp(blank, 0), "keep previous digit"),
        ("filled-cell-keeps-predecessor", Otp(full, 2), ("backspace:",), Otp(full, 2), "clear previous from filled slot"),
        ("first-cell-never-wraps", Otp(blank, 0), ("backspace:",), Otp(blank, 0), "wrap left edge"),
        ("composing-key-keeps-code-and-focus", Otp(partial, 2), ("ime:",), Otp(partial, 2), "handle composing key"),
    ))
    yield from cases(LOGIN, "otp-focus", otp, (
        'const clamped = Math.max(0, Math.min(OTP_LENGTH - 1, index));',
        'refs.current[clamped]?.focus();',
    ), (
        ("input-at-end-stays-last", Otp(full, 5), ("input:9",), Otp(tuple("654329"), 5), "skip focus clamp"),
        ("complete-paste-clamps", Otp(blank, 0), ("paste:123456",), Otp(tuple("123456"), 5), "skip focus clamp"),
    ))
    yield from cases(LOGIN, "otp-paste", otp, (
        'const pasted = event.clipboardData.getData("text");', 'if (pasted) updateAt(index, pasted);',
    ), (
        ("empty-clipboard-is-noop", Otp(full, 2), ("paste:",), Otp(full, 2), "apply empty paste"),
    ))


def next_path(raw, _action, mutation):
    if not raw:
        return "/" if mutation else "/home"
    trimmed = raw if mutation == "use untrimmed path" else raw.strip()
    if (
        (trimmed.startswith("/") or mutation == "allow non-root path")
        and (not trimmed.startswith("//") or mutation == "allow protocol-relative path")
        and (not trimmed.startswith("/login") or mutation == "allow login prefix")
    ):
        return trimmed
    return "/" if mutation == "wrong fallback" else "/home"


def redirect_cases():
    yield from cases(LOGIN, "next-path", next_path, (
        'if (!raw) return "/home";', 'const trimmed = raw.trim();',
        'if (trimmed.startsWith("/") && !trimmed.startsWith("//") && !trimmed.startsWith("/login")) {',
        'return trimmed;', 'return "/home";',
    ), (
        ("missing", None, ("resolve",), "/home", "wrong fallback"),
        ("empty", "", ("resolve",), "/home", "wrong fallback"),
        ("whitespace-only", "  ", ("resolve",), "/home", "allow non-root path"),
        ("absolute-url", "https://example.invalid", ("resolve",), "/home", "allow non-root path"),
        ("relative-without-slash", "rooms/r", ("resolve",), "/home", "allow non-root path"),
        ("network-path", "//example.invalid", ("resolve",), "/home", "allow protocol-relative path"),
        ("trimmed-network-path", " //example.invalid ", ("resolve",), "/home", "allow protocol-relative path"),
        ("same-login-route", "/login", ("resolve",), "/home", "allow login prefix"),
        ("login-with-query", "/login?next=/rooms/r", ("resolve",), "/home", "allow login prefix"),
        ("login-prefix", "/login-help", ("resolve",), "/home", "allow login prefix"),
        ("invite-keeps-query-and-hash", " /rooms/r?invite=k#part ", ("resolve",), "/rooms/r?invite=k#part", "use untrimmed path"),
        ("root-link", " / ", ("resolve",), "/", "use untrimmed path"),
        ("other-root-relative-page", " /settings ", ("resolve",), "/settings", "use untrimmed path"),
    ))


class AuthForm(NamedTuple):
    method: str
    identifier: str = ""
    email: str = ""
    code: str = ""
    password: str = ""
    display_name: str = ""
    submitting: bool = False


def submit(form, _action, mutation):
    if form.submitting and mutation != "skip busy guard":
        return "ignored"
    identifier = form.identifier.strip()
    email = form.email.strip()
    register = form.method.startswith("register-")
    email_code = form.method.endswith("-email")
    if form.method == "register-user" and mutation != "skip username validation":
        if not identifier or re.fullmatch(r"[\w.-]{3,64}", identifier, flags=re.ASCII) is None:
            return "identifier"
    if form.method == "login-password" and not identifier and mutation != "skip identifier validation":
        return "identifier"
    if email_code:
        if "@" not in email and mutation != "skip email validation":
            return "email"
        if len(form.code) != 6 and mutation != "skip code validation":
            return "code"
    if register or not email_code:
        if not form.password and mutation != "skip password validation":
            return "password"
        utf16_length = len(form.password.encode("utf-16-le")) // 2
        if register and utf16_length < (9 if mutation == "raise password floor" else 8):
            return "password"
    if email_code:
        fields = (form.email if mutation == "keep email padding" else email, form.code)
        if register:
            fields += (form.password, form.display_name.strip() or None)
    else:
        fields = (form.identifier if mutation == "keep identifier padding" else identifier, form.password)
        if register:
            fields += (form.display_name.strip() or identifier, "agent" if mutation == "register as agent" else "human")
    return form.method, fields


def submit_cases():
    def rows(entries):
        for name, form, expected, mutation in entries:
            yield name, form, ("submit",), expected, mutation

    yield from cases(LOGIN, "form-validation", submit, (
        'if (mode === "register" && registerMethod === "username") {',
        'if (!trimmedEmail) nextErrors.email', 'if (code.some((digit) => !digit)) nextErrors.code',
        'const usesPassword = mode === "register" || (mode === "login" && loginMethod === "password");',
        'password.length < 8', 'const order: AuthField[] = ["identifier", "email", "code", "password"];',
    ), rows((
        ("login-code-empty-email-first", AuthForm("login-email"), "email", "skip email validation"),
        ("register-code-empty-email-first", AuthForm("register-email"), "email", "skip email validation"),
        ("login-code-malformed-email", AuthForm("login-email", email="plain"), "email", "skip email validation"),
        ("register-code-malformed-email", AuthForm("register-email", email="plain"), "email", "skip email validation"),
        ("login-code-incomplete", AuthForm("login-email", email="a@b", code="12345"), "code", "skip code validation"),
        ("register-code-incomplete-before-password", AuthForm("register-email", email="a@b", code="12345"), "code", "skip code validation"),
        ("password-login-identifier-first", AuthForm("login-password"), "identifier", "skip identifier validation"),
        ("password-login-empty-password", AuthForm("login-password", identifier="name"), "password", "skip password validation"),
        ("username-registration-empty", AuthForm("register-user"), "identifier", "skip username validation"),
        ("username-registration-too-short", AuthForm("register-user", identifier="ab"), "identifier", "skip username validation"),
        ("username-registration-too-long", AuthForm("register-user", identifier="a" * 65), "identifier", "skip username validation"),
        ("username-registration-non-ascii", AuthForm("register-user", identifier="汉字名"), "identifier", "skip username validation"),
        ("username-registration-interior-space", AuthForm("register-user", identifier="a b"), "identifier", "skip username validation"),
        ("username-registration-exact-password-floor", AuthForm("register-user", identifier="ab-", password="12345678"), ("register-user", ("ab-", "12345678", "ab-", "human")), "raise password floor"),
        ("email-registration-exact-password-floor", AuthForm("register-email", email="a@b", code="123456", password="12345678"), ("register-email", ("a@b", "123456", "12345678", None)), "raise password floor"),
        ("email-registration-floor-in-utf16-units", AuthForm("register-email", email="a@b", code="123456", password="😀" * 4), ("register-email", ("a@b", "123456", "😀" * 4, None)), "raise password floor"),
    )), gap=600)
    yield from cases(LOGIN, "form-dispatch", submit, (
        'async function handleSubmit(event: FormEvent)', 'if (submitting) return;', 'setSubmitting(true);',
        'payload = await registerWithEmail({', 'payload = await register({', 'user_type: "human",',
        'payload = await loginWithEmailCode({', 'payload = await login({',
    ), rows((
        ("busy-login-password", AuthForm("login-password", "person", password="p", submitting=True), "ignored", "skip busy guard"),
        ("busy-login-code", AuthForm("login-email", email="a@b", code="123456", submitting=True), "ignored", "skip busy guard"),
        ("busy-register-username", AuthForm("register-user", "person", password="password", submitting=True), "ignored", "skip busy guard"),
        ("busy-register-code", AuthForm("register-email", email="a@b", code="123456", password="password", submitting=True), "ignored", "skip busy guard"),
        ("password-login-trims-identifier", AuthForm("login-password", " name ", password=" p "), ("login-password", ("name", " p ")), "keep identifier padding"),
        ("email-login-joins-code", AuthForm("login-email", email=" a@b ", code="012345"), ("login-email", ("a@b", "012345")), "keep email padding"),
        ("email-register-blank-display-name", AuthForm("register-email", email=" a@b ", code="012345", password="password", display_name=" "), ("register-email", ("a@b", "012345", "password", None)), "keep email padding"),
        ("username-register-explicit-display-name", AuthForm("register-user", " name ", password="password", display_name=" Public "), ("register-user", ("name", "password", "Public", "human")), "register as agent"),
        ("username-register-display-fallback", AuthForm("register-user", " name ", password="password", display_name=" "), ("register-user", ("name", "password", "name", "human")), "keep identifier padding"),
    )), gap=750)


class SubmitLifecycle(NamedTuple):
    submitting: bool = False
    calls: int = 0
    session: bool = False
    target: str = ""


def submit_lifecycle(state, action, mutation):
    if action in ("click", "enter"):
        if state.submitting and mutation != "allow reentry after render":
            return state
        return state._replace(submitting=True, calls=state.calls + 1)
    pending = mutation == "skip finally reset"
    if action == "reject":
        return state._replace(submitting=pending)
    target = "/rooms/r?invite=k" if mutation != "forget invite target" else "/home"
    return state._replace(submitting=pending, session=True, target=target)


def submit_lifecycle_cases():
    yield from cases(LOGIN, "form-lifecycle", submit_lifecycle, (
        'async function handleSubmit(event: FormEvent)', 'if (submitting) return;',
        'setSubmitting(true);', 'setSession(payload.user, payload.access_token);',
        'navigate(nextPath, { replace: true });', 'finally {', 'setSubmitting(false);',
    ), (
        ("busy-render-ignores-click-or-enter", SubmitLifecycle(),
         (("click", "enter"), ("click", "enter")), SubmitLifecycle(True, 1),
         "allow reentry after render"),
        ("rejection-allows-either-retry", SubmitLifecycle(),
         (("click", "enter"), "reject", ("click", "enter")), SubmitLifecycle(True, 2),
         "skip finally reset"),
        ("successful-form-resets-busy", SubmitLifecycle(),
         (("click", "enter"), "resolve"), SubmitLifecycle(False, 1, True, "/rooms/r?invite=k"),
         "skip finally reset"),
        ("successful-retry-returns-to-invite", SubmitLifecycle(),
         ("enter", "reject", "click", "resolve"), SubmitLifecycle(False, 2, True, "/rooms/r?invite=k"),
         "forget invite target"),
    ), gap=1400)


class AuthUi(NamedTuple):
    mode: str
    login: str = "email_code"
    register: str = "email"
    code: str = "123456"
    error: str = "error"
    notice: str = "notice"
    field_error: str = "email"
    autofocus: bool = False


def auth_ui(state, action, mutation):
    if action == "disable-email-provider":
        if mutation == "keep unavailable method":
            return state
        return state._replace(login="password", register="username")
    result = state._replace(error="", notice="", field_error="")
    if mutation == "keep field error":
        result = result._replace(field_error=state.field_error)
    if mutation == "keep notice":
        result = result._replace(notice=state.notice)
    if mutation == "keep general error":
        result = result._replace(error=state.error)
    if action == "toggle-method":
        if mutation == "clear code on method change":
            result = result._replace(code="")
        if state.mode == "login":
            return result._replace(autofocus=True, login="password" if state.login == "email_code" else "email_code")
        return result._replace(autofocus=True, register="username" if state.register == "email" else "email")
    mode, focus = action.split(":")
    return result._replace(mode=mode, autofocus=focus == "focus",
                           code=state.code if mutation == "keep code on mode change" else "")


def auth_ui_cases():
    login = AuthUi("login")
    register = AuthUi("register")
    cleared = dict(error="", notice="", field_error="")
    yield from cases(LOGIN, "auth-mode", auth_ui, (
        'function resetMessages() {', 'setError("");', 'setNotice("");', 'setFieldErrors({});',
        'function switchMode(nextMode: AuthMode, focusForm: boolean) {',
        'setFocusFirstField(focusForm);', 'setMode(nextMode);', 'resetMessages();', 'setCode(emptyOtpSlots());',
    ), (
        ("to-register-radio", login, ("register:radio",), register._replace(code="", **cleared), "keep code on mode change"),
        ("to-register-link", login, ("register:focus",), register._replace(code="", autofocus=True, **cleared), "keep notice"),
        ("to-login-radio", register, ("login:radio",), login._replace(code="", **cleared), "keep field error"),
        ("to-login-link", register, ("login:focus",), login._replace(code="", autofocus=True, **cleared), "keep general error"),
        ("round-trip", login, ("register:focus", "login:radio"), login._replace(code="", **cleared), "keep code on mode change"),
    ), gap=4100)
    yield from cases(LOGIN, "auth-method", auth_ui, (
        'setLoginMethod((m) => (m === "email_code" ? "password" : "email_code"));', 'resetMessages();',
        'setRegisterMethod((m) => (m === "email" ? "username" : "email"));', 'resetMessages();',
    ), (
        ("login-to-password-keeps-code", login, ("toggle-method",), login._replace(login="password", autofocus=True, **cleared), "clear code on method change"),
        ("login-to-code-clears-notice", login._replace(login="password"), ("toggle-method",), login._replace(autofocus=True, **cleared), "keep notice"),
        ("register-to-username-clears-error", register, ("toggle-method",), register._replace(register="username", autofocus=True, **cleared), "keep general error"),
        ("register-to-email-clears-field-errors", register._replace(register="username"), ("toggle-method",), register._replace(autofocus=True, **cleared), "keep field error"),
        ("method-round-trip-preserves-code", register, ("toggle-method", "toggle-method"), register._replace(autofocus=True, **cleared), "clear code on method change"),
    ), gap=850)
    yield from cases(LOGIN, "auth-provider", auth_ui, (
        'if (!providers.email_enabled) {',
        'setLoginMethod((prev) => (prev === "email_code" ? "password" : prev));',
        'setRegisterMethod((prev) => (prev === "email" ? "username" : prev));',
    ), (
        ("disable-email-for-login", login, ("disable-email-provider",), login._replace(login="password", register="username"), "keep unavailable method"),
        ("disable-email-for-register", register, ("disable-email-provider",), register._replace(login="password", register="username"), "keep unavailable method"),
        ("password-already-selected", login._replace(login="password"), ("disable-email-provider",), login._replace(login="password", register="username"), "keep unavailable method"),
        ("username-already-selected", register._replace(register="username"), ("disable-email-provider",), register._replace(login="password", register="username"), "keep unavailable method"),
    ))


class Cooldowns(NamedTuple):
    login: int = 0
    register: int = 0


def cooldown(state, event, mutation):
    if event == "tick":
        floor = -1 if mutation == "tick below zero" else 0
        return Cooldowns(max(floor, state.login - 1), max(floor, state.register - 1))
    purpose, seconds = event.split(":")
    seconds = int(seconds)
    wait = seconds if seconds > 0 or mutation == "keep nonpositive response" else 60
    if mutation == "overwrite other purpose":
        purpose = "login" if purpose == "register" else "register"
    return state._replace(**{purpose: wait})


def cooldown_cases():
    yield from cases(LOGIN, "auth-code-cooldown", cooldown, (
        'sendEmailCode({ email: trimmedEmail, purpose: activePurpose })',
        'res.cooldown_seconds > 0 ? res.cooldown_seconds : 60',
        'setCooldowns((prev) => ({ ...prev, [activePurpose]: waitSeconds }));',
    ), (
        ("login-zero-fallback", Cooldowns(), ("login:0",), Cooldowns(60, 0), "keep nonpositive response"),
        ("registration-zero-fallback", Cooldowns(), ("register:0",), Cooldowns(0, 60), "keep nonpositive response"),
        ("login-negative-fallback", Cooldowns(), ("login:-1",), Cooldowns(60, 0), "keep nonpositive response"),
        ("registration-negative-fallback", Cooldowns(), ("register:-1",), Cooldowns(0, 60), "keep nonpositive response"),
        ("login-positive-server-delay", Cooldowns(), ("login:3",), Cooldowns(3, 0), "overwrite other purpose"),
        ("registration-positive-server-delay", Cooldowns(), ("register:12",), Cooldowns(0, 12), "overwrite other purpose"),
        ("login-leaves-registration-delay", Cooldowns(0, 11), ("login:7",), Cooldowns(7, 11), "overwrite other purpose"),
        ("registration-leaves-login-delay", Cooldowns(11, 0), ("register:7",), Cooldowns(11, 7), "overwrite other purpose"),
    ))
    yield from cases(LOGIN, "auth-cooldown-tick", cooldown, (
        'register: prev.register > 0 ? prev.register - 1 : 0,',
        'login: prev.login > 0 ? prev.login - 1 : 0,',
    ), (
        ("login-counts-down-with-registration-idle", Cooldowns(3, 0), ("tick",), Cooldowns(2, 0), "tick below zero"),
        ("registration-counts-down-with-login-idle", Cooldowns(0, 3), ("tick",), Cooldowns(0, 2), "tick below zero"),
        ("login-stays-at-zero-after-expiration", Cooldowns(1, 5), ("tick", "tick"), Cooldowns(0, 3), "tick below zero"),
        ("registration-stays-at-zero-after-expiration", Cooldowns(5, 1), ("tick", "tick"), Cooldowns(3, 0), "tick below zero"),
    ))


class Popup(NamedTuple):
    open: bool = False
    connecting: bool = False
    outcome: str = ""


def popup(state, event, mutation):
    if event == "mobile-loopback":
        if mutation != "allow mobile loopback":
            return Popup(outcome="mobile-error")
        return Popup(True, True)
    if event == "open":
        return Popup(True, True)
    if event == "blocked":
        return Popup(False, mutation == "keep blocked popup busy", "blocked")
    if event == "close":
        if state.connecting and state.open and mutation != "ignore close":
            return Popup(outcome="closed")
        return state
    source, origin, kind, result = event.split(":")
    if not state.open and mutation != "accept reply without popup":
        return state
    if source != "popup" and mutation != "ignore source":
        return state
    if origin != "gateway" and mutation != "ignore origin":
        return state
    if kind != "response" and mutation != "ignore discriminator":
        return state
    return Popup(False, mutation == "keep response busy", result)


def popup_cases():
    pending = Popup(True, True)
    success = "popup:gateway:response:success"
    denied = "popup:gateway:response:denied"
    yield from cases(CONNECT, "connect-popup-message", popup, (
        'if (!popupRef.current || event.source !== popupRef.current ||',
        'event.origin !== new URL(gatewayUrl).origin) return;',
        'if (event.data?.type === "MAPR_CONNECT_RESPONSE") {',
        'popupRef.current = null;', 'setConnecting(false);', 'if (event.data.ok) {',
    ), (
        ("ignore-before-open", Popup(), (success,), Popup(), "accept reply without popup"),
        ("ignore-foreign-window", pending, ("other:gateway:response:success",), pending, "ignore source"),
        ("ignore-foreign-origin", pending, ("popup:foreign:response:success",), pending, "ignore origin"),
        ("ignore-unrelated-message-type", pending, ("popup:gateway:other:success",), pending, "ignore discriminator"),
        ("foreign-window-cannot-deny", pending, ("other:gateway:response:denied",), pending, "ignore source"),
        ("foreign-origin-cannot-deny", pending, ("popup:foreign:response:denied",), pending, "ignore origin"),
        ("accept-first-success", Popup(), ("open", success), Popup(outcome="success"), "keep response busy"),
        ("accept-first-denial", Popup(), ("open", denied), Popup(outcome="denied"), "keep response busy"),
        ("success-then-denial-ignored", pending, (success, denied), Popup(outcome="success"), "accept reply without popup"),
        ("denial-then-success-ignored", pending, (denied, success), Popup(outcome="denied"), "accept reply without popup"),
        ("late-success-after-close-ignored", pending, ("close", success), Popup(outcome="closed"), "accept reply without popup"),
        ("late-success-after-block-ignored", Popup(), ("blocked", success), Popup(outcome="blocked"), "accept reply without popup"),
        ("foreign-origin-denial-or-success-leaves-popup-open", pending,
         (("popup:foreign:response:success", "popup:foreign:response:denied"),),
         pending, "ignore origin"),
    ))
    yield from cases(CONNECT, "connect-popup-close", popup, (
        'if (popupRef.current?.closed) {', 'popupRef.current = null;',
        'setConnecting(false);', 'onError?.(new Error("授权窗口已关闭，可重新发起申请"));',
    ), (
        ("poll-observes-closed-window", pending, ("close",), Popup(outcome="closed"), "ignore close"),
        ("poll-settles-after-open", Popup(), ("open", "close"), Popup(outcome="closed"), "ignore close"),
    ))
    yield from cases(CONNECT, "connect-popup-start", popup, (
        'if (isMobileBrowser() && new URL(authUrl).hostname === "127.0.0.1") {',
        'popupRef.current = popup;', 'if (!popup) {', 'setConnecting(false);',
    ), (
        ("mobile-cannot-use-local-gateway", Popup(), ("mobile-loopback",), Popup(outcome="mobile-error"), "allow mobile loopback"),
        ("blocked-window-resets-button", Popup(), ("blocked",), Popup(outcome="blocked"), "keep blocked popup busy"),
    ), gap=850)


class Demo(NamedTuple):
    calendar: str = ""
    receipt: str = ""
    error: str = ""


def demo(state, event, mutation):
    card, result = event.split(":")
    if result in ("denied", "closed", "blocked"):
        if mutation == "erase last result on failure":
            state = state._replace(**{card: ""})
        return state._replace(error=result)
    if mutation == "write other card":
        card = "receipt" if card == "calendar" else "calendar"
    return state._replace(error=state.error if mutation == "retain shared error" else "", **{card: result})


def demo_cases():
    yield from cases(DEMO, "connect-demo-result", demo, (
        'scope="calendar.free_busy"',
        'constraints={{ date_from: "2026-10-05", date_to: "2026-10-09" }}',
        'setCalendarResult(res);', 'setErrorMsg(null);', 'onError={(err) => setErrorMsg(err.message)}',
        'scope="email.receipt"',
        'constraints={{ query: "from:12306", date_from: "2026-10-01", date_to: "2026-10-10" }}',
        'setReceiptResult(res);', 'setErrorMsg(null);', 'onError={(err) => setErrorMsg(err.message)}',
    ), (
        ("calendar-success-only-calendar", Demo(), ("calendar:busy",), Demo("busy"), "write other card"),
        ("receipt-success-only-receipt", Demo(), ("receipt:ticket",), Demo(receipt="ticket"), "write other card"),
        ("calendar-retry-clears-calendar-error", Demo(), ("calendar:denied", "calendar:busy"), Demo("busy"), "retain shared error"),
        ("receipt-retry-clears-receipt-error", Demo(), ("receipt:closed", "receipt:ticket"), Demo(receipt="ticket"), "retain shared error"),
        ("calendar-success-clears-receipt-error", Demo(), ("receipt:denied", "calendar:busy"), Demo("busy"), "retain shared error"),
        ("receipt-success-clears-calendar-error", Demo(), ("calendar:blocked", "receipt:ticket"), Demo(receipt="ticket"), "retain shared error"),
        ("calendar-denial-keeps-last-calendar", Demo("busy"), ("calendar:denied",), Demo("busy", error="denied"), "erase last result on failure"),
        ("receipt-denial-keeps-last-receipt", Demo(receipt="ticket"), ("receipt:denied",), Demo(receipt="ticket", error="denied"), "erase last result on failure"),
        ("calendar-close-keeps-calendar", Demo("busy", "ticket"), ("calendar:closed",), Demo("busy", "ticket", "closed"), "erase last result on failure"),
        ("receipt-block-keeps-receipt", Demo("busy", "ticket"), ("receipt:blocked",), Demo("busy", "ticket", "blocked"), "erase last result on failure"),
        ("calendar-replaces-calendar-only", Demo("old", "ticket"), ("calendar:new",), Demo("new", "ticket"), "write other card"),
        ("receipt-replaces-receipt-only", Demo("busy", "old"), ("receipt:new",), Demo("busy", "new"), "write other card"),
    ), gap=1400)


class Share(NamedTuple):
    generation: str
    loading: bool = True
    error: str = ""
    rows: int = 0


def share(state, event, mutation):
    generation, result = event.split(":")
    if result == "start":
        return state._replace(
            generation=generation, loading=mutation != "skip loading on token change",
            error=state.error if mutation == "retain previous error" else "",
        )
    if result == "render":
        if state.loading and mutation != "render messages while loading":
            return "loading"
        if state.error and mutation != "render messages after failure":
            return state.error
        if state.rows:
            return ("messages", state.rows, mutation == "enable composer")
        return ("empty", mutation == "enable composer")
    if generation != state.generation and mutation != "apply stale response":
        return state
    if result == "network":
        return state._replace(loading=False, error="network" if mutation == "expose raw network error" else "网络错误")
    if result == "invalid":
        return state._replace(loading=False, error="网络错误" if mutation == "collapse link error" else "链接已过期或不存在")
    return state._replace(loading=False, rows=int(result))


def share_cases():
    ready = Share("a", False, rows=2)
    invalid = "链接已过期或不存在"
    yield from cases(SHARE, "shared-fetch", share, (
        'async function fetchShared() {', 'setLoading(true);', 'setError("");',
        'const view = await fetchSharedRoomMessages(token ?? "");', 'if (cancelled) return;',
        'setMessages(view.messages);', 'if (cancelled) return;',
        'setError(err instanceof SharedLinkError ? err.message : "网络错误");',
        'if (!cancelled) setLoading(false);', 'cancelled = true;', '}, [token]);',
    ), (
        ("switch-starts-loading", ready, ("b:start",), Share("b", True, rows=2), "skip loading on token change"),
        ("switch-clears-link-error", Share("a", False, invalid), ("b:start",), Share("b"), "retain previous error"),
        ("late-success-keeps-old-rows-while-loading", ready, ("b:start", "a:4"), Share("b", True, rows=2), "apply stale response"),
        ("late-error-cannot-stop-loading", ready, ("b:start", "a:invalid"), Share("b", True, rows=2), "apply stale response"),
        ("late-success-cannot-replace-new-rows", ready, ("b:start", "b:3", "a:4"), Share("b", False, rows=3), "apply stale response"),
        ("late-error-cannot-hide-new-rows", ready, ("b:start", "b:3", "a:invalid"), Share("b", False, rows=3), "apply stale response"),
        ("invalid-link-error-keeps-specific-copy", ready, ("b:start", "b:invalid"), Share("b", False, invalid, 2), "collapse link error"),
        ("network-error-fallback-copy", ready, ("b:start", "b:network"), Share("b", False, "网络错误", 2), "expose raw network error"),
    ), gap=480)
    yield from cases(SHARE, "shared-read-only", share, (
        '只读分享视图 — 仅可浏览工作记录，无法发言',
        '{!loading && !error && (', '{messages.length === 0 && (',
        '<h3 className="pd-empty__title">暂无公开消息</h3>', '{messages.map((msg) => {',
        '<p className="shared-msg__content">{msg.content}</p>',
    ), (
        ("loading-hides-prior-messages", ready, ("b:start", "b:render"), "loading", "render messages while loading"),
        ("invalid-link-hides-prior-messages", ready, ("b:start", "b:invalid", "b:render"), invalid, "render messages after failure"),
        ("network-error-hides-prior-messages", ready, ("b:start", "b:network", "b:render"), "网络错误", "render messages after failure"),
        ("empty-success-is-read-only", Share("a"), ("a:0", "a:render"), ("empty", False), "enable composer"),
        ("populated-view-is-read-only", Share("a"), ("a:1", "a:render"), ("messages", 1, False), "enable composer"),
        ("empty-success-replaces-prior-rows", ready, ("b:start", "b:0", "b:render"), ("empty", False), "enable composer"),
    ), gap=2000)


def shared_payload(state, _action, mutation):
    status, room_name, messages = state
    if status == 404 and mutation != "treat 404 as generic failure":
        return ("error", "链接已过期或不存在")
    if not 200 <= status < 300 and mutation != "ignore non-OK status":
        return ("error", "加载失败")
    return (
        "view",
        room_name if room_name is not None or mutation == "omit name default" else "只读分享",
        messages if messages is not None or mutation == "omit messages default" else (),
    )


def share_api_cases():
    yield from cases(SHARE_API, "shared-api", shared_payload, (
        'const response = await apiFetch(sharedMessagesPath(token));',
        'if (response.status === 404) {', 'if (!response.ok) {',
        'roomName: payload.room_name ?? "只读分享",', 'messages: payload.messages ?? [],',
    ), (
        ("missing-token-response", (404, None, None), ("fetch",), ("error", "链接已过期或不存在"), "treat 404 as generic failure"),
        ("missing-token-does-not-show-payload", (404, "old", ("old",)), ("fetch",), ("error", "链接已过期或不存在"), "treat 404 as generic failure"),
        ("forbidden-response", (403, None, None), ("fetch",), ("error", "加载失败"), "ignore non-OK status"),
        ("unavailable-response", (503, None, None), ("fetch",), ("error", "加载失败"), "ignore non-OK status"),
        ("missing-name-falls-back", (200, None, ("row",)), ("fetch",), ("view", "只读分享", ("row",)), "omit name default"),
        ("missing-messages-fall-back", (200, "room", None), ("fetch",), ("view", "room", ()), "omit messages default"),
        ("missing-both-defaults", (200, None, None), ("fetch",), ("view", "只读分享", ()), "omit messages default"),
        ("empty-name-is-preserved", (200, "", None), ("fetch",), ("view", "", ()), "omit messages default"),
    ))


def landing(state, action, mutation):
    if action in ("nav", "hero", "final"):
        if mutation == "swap auth branch":
            state = not state
        return ("/home", "进入房间") if state else ("/login?mode=register", "开始使用")
    if action == "footer":
        return ("/home", "我的房间") if state != bool(mutation) else ("/login", "登录")
    if action == "nav-login":
        return None if state != bool(mutation) else "/login"
    if action in ("allow", "deny"):
        return {"allow": "allowed", "deny": "denied"}[action] if state == "pending" or mutation == "allow terminal interaction" else state
    return "pending" if state != "pending" and not mutation else state


def landing_cases():
    for action, fragment in (
        ("nav", '<Link to={startHref} className="lp-nav__primary">'),
        ("hero", '<Link to={startHref} className="ui-button ui-button--primary ui-button--lg">{startLabel}</Link>'),
        ("final", '<section className="lp-final" id="lp-connect-guide">'),
    ):
        yield from cases(LANDING, "landing-primary", landing, (
            'const startHref = isAuthenticated ? "/home" : "/login?mode=register";', fragment,
        ), (
            (f"{action}-guest", False, (action,), ("/login?mode=register", "开始使用"), "swap auth branch"),
            (f"{action}-signed-in", True, (action,), ("/home", "进入房间"), "swap auth branch"),
        ), gap=5900)
    yield from cases(LANDING, "landing-login", landing, (
        '{!isAuthenticated && <Link to="/login" className="lp-nav__login">登录</Link>}',
        '<Link to={isAuthenticated ? "/home" : "/login"}>{isAuthenticated ? "我的房间" : "登录"}</Link>',
    ), (
        ("header-guest", False, ("nav-login",), "/login", "reverse header visibility"),
        ("header-signed-in", True, ("nav-login",), None, "reverse header visibility"),
        ("footer-guest", False, ("footer",), ("/login", "登录"), "reverse footer auth branch"),
        ("footer-signed-in", True, ("footer",), ("/home", "我的房间"), "reverse footer auth branch"),
    ), gap=6100)
    yield from cases(LANDING, "landing-preview", landing, (
        'const [decision, setDecision] = useState<"pending" | "allowed" | "denied">("pending");',
        '{decision === "pending" ? <>',
        'onClick={() => setDecision("denied")}', 'onClick={() => setDecision("allowed")}',
        'onClick={() => setDecision("pending")}',
    ), (
        ("cannot-deny-after-allow-without-reset", "pending", ("allow", "deny"), "allowed", "allow terminal interaction"),
        ("cannot-allow-after-deny-without-reset", "pending", ("deny", "allow"), "denied", "allow terminal interaction"),
        ("allowed-can-reset", "pending", ("allow", "reset"), "pending", "skip reset"),
        ("denied-can-reset", "pending", ("deny", "reset"), "pending", "skip reset"),
        ("allow-reset-then-deny", "pending", ("allow", "reset", "deny"), "denied", "skip reset"),
        ("deny-reset-then-allow", "pending", ("deny", "reset", "allow"), "allowed", "skip reset"),
    ), gap=2700)


def static_graph(state, _action, mutation):
    edges, marker = state
    pending = ["landing"]
    visited = set()
    while pending:
        module = pending.pop()
        if module in visited:
            continue
        visited.add(module)
        if module == marker and mutation != "miss marker":
            return "wasm reachable"
        pending.extend(target for source, target, kind in edges
                       if source == module and (kind == "static" or kind == mutation))
    return "clear"


def wasm_cases():
    yield from cases(WASM_CHECK, "landing-wasm-graph", static_graph, (
        'const entry = path.join(frontendRoot, "src", "pages", "LandingPage.tsx");',
        'const wasmMarker = "bindings_wasm_bg";', 'const importPattern', 'const reexportPattern',
        'if (source.includes(wasmMarker)) offenders.push([...chain, wasmMarker]);',
        'for (const next of staticLocalImports(file, source))',
    ), (
        ("direct-marker", ((("landing", "sdk", "static"),), "sdk"), ("scan",), "wasm reachable", "miss marker"),
        ("transitive-marker", ((("landing", "barrel", "static"), ("barrel", "sdk", "static")), "sdk"), ("scan",), "wasm reachable", "miss marker"),
        ("entry-marker", ((), "landing"), ("scan",), "wasm reachable", "miss marker"),
        ("cyclic-import-reaches-marker", ((("landing", "a", "static"), ("a", "landing", "static"), ("a", "sdk", "static")), "sdk"), ("scan",), "wasm reachable", "miss marker"),
        ("dynamic-room-edge-excluded", ((("landing", "room", "dynamic"), ("room", "sdk", "static")), "sdk"), ("scan",), "clear", "dynamic"),
        ("dynamic-decorative-edge-excluded", ((("landing", "ui", "static"), ("ui", "wallpaper", "dynamic")), "wallpaper"), ("scan",), "clear", "dynamic"),
        ("type-only-import-excluded", ((("landing", "types", "type"),), "types"), ("scan",), "clear", "type"),
        ("transitive-type-only-import-excluded", ((("landing", "ui", "static"), ("ui", "types", "type")), "types"), ("scan",), "clear", "type"),
    ), gap=1600)


def route(state, _action, mutation):
    page, authenticated = state
    if page in ("home", "room") and not authenticated and not mutation:
        return "login-redirect"
    if page not in ("home", "room") and not authenticated and mutation:
        return "login-redirect"
    return page


def route_cases():
    yield from cases(APP, "entry-route", route, (
        '<Route path="/login" element={<LoginRoute />} />',
        '<Route path="/register" element={<LoginRoute />} />',
        '<Route path="/shared/:token" element={<SharedRoomPage />} />',
        '<Route path="/connect-demo" element={<ConnectDemoPage />} />',
        '<Route path="/" element={<LandingPage />} />',
        '<Route path="/home" element={<RequireAuth><HomePage /></RequireAuth>} />',
        '<Route path="/rooms/:roomId" element={<RequireAuth><RoomRoute /></RequireAuth>} />',
    ), (
        ("guest-landing", ("landing", False), ("navigate",), "landing", "gate public route"),
        ("guest-login", ("login", False), ("navigate",), "login", "gate public route"),
        ("guest-register", ("register", False), ("navigate",), "register", "gate public route"),
        ("guest-share", ("share", False), ("navigate",), "share", "gate public route"),
        ("guest-connect-demo", ("demo", False), ("navigate",), "demo", "gate public route"),
        ("guest-home-redirects", ("home", False), ("navigate",), "login-redirect", "omit auth gate"),
        ("guest-room-redirects", ("room", False), ("navigate",), "login-redirect", "omit auth gate"),
    ), gap=680)


TRANSITIONS = (
    *otp_cases(),
    *redirect_cases(),
    *submit_cases(),
    *submit_lifecycle_cases(),
    *auth_ui_cases(),
    *cooldown_cases(),
    *popup_cases(),
    *demo_cases(),
    *share_cases(),
    *share_api_cases(),
    *landing_cases(),
    *wasm_cases(),
    *route_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]

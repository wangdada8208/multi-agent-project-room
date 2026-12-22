import { lazy, Suspense, useEffect, useRef, useState, type ClipboardEvent, type FormEvent, type KeyboardEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, Link2, Lock } from "lucide-react";
import { ParlorBadge } from "../components/BrandMark";
import {
  fetchAuthProviders,
  login,
  loginWithEmailCode,
  loginWithGoogle,
  register,
  registerWithEmail,
  sendEmailCode,
} from "../lib/api";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { countFilledOtpSlots, formatOtpProgressHint } from "../lib/domain/onboardingFlow";
import "../components/ui/glisseCompat";
import { Button } from "../components/ui/Button";
import { fieldErrorId, fieldErrorProps, useErrorShake } from "../components/ui/formErrors";
import { useAuthStore } from "../stores/authStore";
import "./LoginPage.css";

const AtmosphereWallpaper = lazy(() => import("../components/ui/AtmosphereWallpaper").then(
  ({ AtmosphereWallpaper }) => ({ default: AtmosphereWallpaper }),
));

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (config: {
            client_id: string;
            callback: (response: { credential?: string }) => void;
          }) => void;
          renderButton: (
            parent: HTMLElement,
            options: {
              theme?: string;
              size?: string;
              shape?: string;
              text?: string;
              width?: number;
            },
          ) => void;
        };
      };
    };
  }
}

const GIS_SCRIPT_ID = "mapr-google-gsi-script";
const GIS_SCRIPT_URL = "https://accounts.google.com/gsi/client";
const GIS_LOAD_TIMEOUT_MS = 8000;
const OTP_LENGTH = 6;
const AUTH_MODES = ["login", "register"] as const;
type AuthMode = (typeof AUTH_MODES)[number];

const AUTH_INTRO_FACTS = [
  { title: "接入电脑助手", body: "复制一段安装指令，把这台电脑接进来。" },
  { title: "等你处理", body: "需要人决定的事会集中出现。" },
  { title: "加密房间", body: "房间内容只给成员看。" },
] as const;

function emptyOtpSlots() {
  return Array.from({ length: OTP_LENGTH }, () => "");
}

function otpDigits(raw: string) {
  return raw.normalize("NFKC").replace(/\D/g, "");
}

let gisLoadPromise: Promise<boolean> | null = null;

function loadGoogleIdentityScript(): Promise<boolean> {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return Promise.resolve(false);
  }
  if (window.google?.accounts?.id) {
    return Promise.resolve(true);
  }
  if (gisLoadPromise) {
    return gisLoadPromise;
  }
  gisLoadPromise = new Promise<boolean>((resolve) => {
    let settled = false;
    const finish = (ok: boolean) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      if (!ok) {
        gisLoadPromise = null;
      }
      resolve(ok);
    };

    const timer = window.setTimeout(() => finish(false), GIS_LOAD_TIMEOUT_MS);
    const existing = document.getElementById(GIS_SCRIPT_ID) as HTMLScriptElement | null;
    if (existing) {
      existing.addEventListener("load", () => finish(Boolean(window.google?.accounts?.id)), { once: true });
      existing.addEventListener("error", () => finish(false), { once: true });
      return;
    }

    const script = document.createElement("script");
    script.id = GIS_SCRIPT_ID;
    script.src = GIS_SCRIPT_URL;
    script.async = true;
    script.defer = true;
    script.onload = () => finish(Boolean(window.google?.accounts?.id));
    script.onerror = () => finish(false);
    document.head.appendChild(script);
  });
  return gisLoadPromise;
}

export function resolveSafeNext(raw: string | null): string {
  if (!raw) return "/home";
  const trimmed = raw.trim();
  if (trimmed.startsWith("/") && !trimmed.startsWith("//") && !trimmed.startsWith("/login")) {
    return trimmed;
  }
  return "/home";
}

function OtpCodeInput({
  value,
  onChange,
  disabled,
  inputId,
  error,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
  inputId: string;
  error?: string;
}) {
  const refs = useRef<Array<HTMLInputElement | null>>([]);
  const [composition, setComposition] = useState<{ index: number; text: string }>();

  function focusAt(index: number) {
    const clamped = Math.max(0, Math.min(OTP_LENGTH - 1, index));
    refs.current[clamped]?.focus();
  }

  function updateAt(index: number, raw: string) {
    const digits = otpDigits(raw);
    if (raw && !digits) return;

    // Autofill or a complete paste replaces the whole code from any slot.
    const start = digits.length >= OTP_LENGTH ? 0 : index;
    const next = [...value];
    const replacement = digits.slice(0, OTP_LENGTH - start);
    next.splice(start, replacement.length || 1, ...(replacement || [""]));
    onChange(next);
    if (replacement) focusAt(start + replacement.length);
  }

  function handleKeyDown(index: number, event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
    if (event.key === "Backspace" && !value[index] && index > 0) {
      event.preventDefault();
      updateAt(index - 1, "");
      focusAt(index - 1);
    } else if (event.key === "ArrowLeft" && index > 0) {
      event.preventDefault();
      focusAt(index - 1);
    } else if (event.key === "ArrowRight" && index < OTP_LENGTH - 1) {
      event.preventDefault();
      focusAt(index + 1);
    }
  }

  function handlePaste(index: number, event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const pasted = event.clipboardData.getData("text");
    if (pasted) updateAt(index, pasted);
  }

  return (
    <div className="wb-otp-grid" role="group" aria-label="6 位邮箱验证码">
      {value.map((digit, index) => (
        <input
          key={index}
          ref={(el) => {
            refs.current[index] = el;
          }}
          className="wb-otp-cell"
          data-filled={digit ? "true" : undefined}
          inputMode="numeric"
          autoComplete={index === 0 ? "one-time-code" : "off"}
          maxLength={OTP_LENGTH}
          aria-label={`验证码第 ${index + 1} 位`}
          value={composition?.index === index ? composition.text : digit}
          {...errorProps(inputId, error)}
          disabled={disabled}
          onFocus={(e) => e.currentTarget.select()}
          onCompositionStart={(e) => setComposition({ index, text: e.currentTarget.value })}
          onCompositionEnd={(e) => {
            setComposition(undefined);
            updateAt(index, e.currentTarget.value);
          }}
          onChange={(e) => {
            if (composition?.index === index) {
              setComposition({ index, text: e.currentTarget.value });
            } else {
              updateAt(index, e.currentTarget.value);
            }
          }}
          onKeyDown={(e) => handleKeyDown(index, e)}
          onPaste={(e) => handlePaste(index, e)}
        />
      ))}
    </div>
  );
}

type AuthField = "identifier" | "email" | "code" | "password";
type AuthFieldErrors = Partial<Record<AuthField, string>>;

const AUTH_USERNAME_RE = /^[\w.-]{3,64}$/;

function errorProps(inputId: string, message?: string) {
  return fieldErrorProps(inputId, message);
}

function AuthFieldError({ inputId, message }: { inputId: string; message?: string }) {
  if (!message) return null;
  return (
    <p className="wb-auth-field-error t-alert-reveal" id={fieldErrorId(inputId)} role="alert">
      {message}
    </p>
  );
}

function friendlyAuthError(error: unknown, fallback: string): string {
  const raw = error instanceof Error ? error.message : "";
  if (!raw.trim()) return fallback;
  if (/invalid username or password|账号或密码错误/iu.test(raw)) return "账号或密码错误，请检查后重试";
  if (/inactive account/iu.test(raw)) return "该账号已被停用，请换用其他账号";
  if (/username already exists|该用户名已被注册/iu.test(raw)) return "这个用户名已被注册，请换一个";
  if (/failed to fetch|networkerror|load failed|timeout|timed out/iu.test(raw)) return "网络连接异常，请稍后重试";
  if (/password/iu.test(raw) && /8|at least/iu.test(raw)) return "密码至少需要 8 位字符";
  if (/[\u4e00-\u9fff]/u.test(raw) && !/\b(?:xmtp|hub|scope|traceback|exception)\b/iu.test(raw)) return raw;
  return fallback;
}

function AuthTextField({
  id,
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
  error,
  shakeKey = 0,
  type,
  autoFocus,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  autoComplete: string;
  error?: string;
  shakeKey?: number;
  type?: string;
  autoFocus?: boolean;
}) {
  const shakeRef = useErrorShake(Boolean(error), shakeKey);
  return (
    <div className="wb-auth-field">
      <label htmlFor={id}>{label}</label>
      <div ref={shakeRef} className="t-error-shake">
        <input
          id={id}
          className="wb-auth-input"
          type={type}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          autoFocus={autoFocus}
          {...errorProps(id, error)}
        />
      </div>
      <AuthFieldError inputId={id} message={error} />
    </div>
  );
}

function PasswordInput({
  id,
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
  error,
  shakeKey = 0,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  autoComplete: string;
  error?: string;
  shakeKey?: number;
}) {
  const [visible, setVisible] = useState(false);
  const shakeRef = useErrorShake(Boolean(error), shakeKey);
  return (
    <div className="wb-auth-field">
      <label htmlFor={id}>{label}</label>
      <div ref={shakeRef} className="wb-auth-password t-error-shake">
        <input
          id={id}
          className="wb-auth-input wb-auth-password__input"
          type={visible ? "text" : "password"}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          {...errorProps(id, error)}
        />
        <button
          type="button"
          className="wb-auth-password__toggle"
          aria-label={visible ? "隐藏密码" : "显示密码"}
          aria-pressed={visible}
          onClick={() => setVisible((current) => !current)}
        >
          {visible ? <EyeOff size={17} strokeWidth={1.8} aria-hidden="true" /> : <Eye size={17} strokeWidth={1.8} aria-hidden="true" />}
        </button>
      </div>
      <AuthFieldError inputId={id} message={error} />
    </div>
  );
}

export function LoginPage() {
  useDocumentTitle("登录 · Parlor");
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const initialMode = location.pathname === "/register" || searchParams.get("mode") === "register" ? "register" : "login";
  const nextPath = resolveSafeNext(searchParams.get("next"));

  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [focusFirstField, setFocusFirstField] = useState(false);
  const [loginMethod, setLoginMethod] = useState<"email_code" | "password">("email_code");
  const [registerMethod, setRegisterMethod] = useState<"email" | "username">("email");

  const [identifier, setIdentifier] = useState("");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState(emptyOtpSlots);
  const [displayName, setDisplayNameInput] = useState("");
  const [password, setPassword] = useState("");

  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<AuthFieldErrors>({});
  const [shakeKey, setShakeKey] = useState(0);
  const otpShakeRef = useErrorShake(Boolean(fieldErrors.code), shakeKey);
  const [notice, setNotice] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [cooldowns, setCooldowns] = useState<{ register: number; login: number }>({
    register: 0,
    login: 0,
  });

  const [googleEnabled, setGoogleEnabled] = useState(false);
  const [googleClientId, setGoogleClientId] = useState("");
  const [googleReady, setGoogleReady] = useState(false);
  const googleButtonRef = useRef<HTMLDivElement | null>(null);

  const navigate = useNavigate();
  const setSession = useAuthStore((state) => state.setSession);

  const googleHandlerRef = useRef<(response: { credential?: string }) => void>(() => {});
  googleHandlerRef.current = async (response) => {
    const credential = response?.credential?.trim();
    if (!credential) {
      setError("未获取到 Google 登录凭证，请重试");
      return;
    }
    setError("");
    setNotice("");
    setSubmitting(true);
    try {
      const payload = await loginWithGoogle(credential);
      setSession(payload.user, payload.access_token);
      navigate(nextPath, { replace: true });
    } catch (err) {
      setError(friendlyAuthError(err, "Google 登录失败，请重试"));
    } finally {
      setSubmitting(false);
    }
  };

  useEffect(() => {
    let active = true;
    fetchAuthProviders()
      .then((providers) => {
        if (!active) return;
        const cid = (providers.google_client_id || "").trim();
        const allowGoogle = Boolean(providers.google_enabled && cid);
        setGoogleEnabled(allowGoogle);
        setGoogleClientId(allowGoogle ? cid : "");
        if (!providers.email_enabled) {
          setLoginMethod((prev) => (prev === "email_code" ? "password" : prev));
          setRegisterMethod((prev) => (prev === "email" ? "username" : prev));
        }
      })
      .catch(() => {
        if (!active) return;
        setGoogleEnabled(false);
        setGoogleClientId("");
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!googleEnabled || !googleClientId) {
      setGoogleReady(false);
      return;
    }
    let cancelled = false;
    loadGoogleIdentityScript().then((ok) => {
      if (cancelled) return;
      setGoogleReady(Boolean(ok && window.google?.accounts?.id));
    });
    return () => {
      cancelled = true;
    };
  }, [googleEnabled, googleClientId]);

  useEffect(() => {
    if (!googleReady || !googleClientId || !googleButtonRef.current || !window.google?.accounts?.id) {
      return;
    }
    const container = googleButtonRef.current;
    const google = window.google.accounts.id;
    google.initialize({
      client_id: googleClientId,
      callback: (resp) => googleHandlerRef.current(resp),
    });
    let renderedWidth = 0;
    function render() {
      const width = Math.min(336, container.clientWidth);
      if (width === 0 || width === renderedWidth) return;
      renderedWidth = width;
      container.replaceChildren();
      google.renderButton(container, {
        theme: "outline",
        size: "large",
        shape: "rectangular",
        text: mode === "register" ? "signup_with" : "signin_with",
        width,
      });
    }
    render();
    const observer = new ResizeObserver(render);
    observer.observe(container);
    return () => observer.disconnect();
  }, [googleReady, googleClientId, mode]);

  useEffect(() => {
    if (cooldowns.register <= 0 && cooldowns.login <= 0) return;
    const timer = window.setInterval(() => {
      setCooldowns((prev) => ({
        register: prev.register > 0 ? prev.register - 1 : 0,
        login: prev.login > 0 ? prev.login - 1 : 0,
      }));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldowns.register > 0, cooldowns.login > 0]);

  const activePurpose = mode === "register" ? "register" : "login";
  const activeCooldown = cooldowns[activePurpose];

  function clearFieldError(field: AuthField) {
    setFieldErrors((current) => {
      if (!current[field]) return current;
      const next = { ...current };
      delete next[field];
      return next;
    });
  }

  function resetMessages() {
    setError("");
    setNotice("");
    setFieldErrors({});
  }

  function validateForm(): AuthField | null {
    const nextErrors: AuthFieldErrors = {};
    const trimmedEmail = email.trim();
    const trimmedIdentifier = identifier.trim();

    if (mode === "register" && registerMethod === "username") {
      if (!trimmedIdentifier) nextErrors.identifier = "请输入用户名";
      else if (!AUTH_USERNAME_RE.test(trimmedIdentifier)) nextErrors.identifier = "用户名至少 3 个字符，可包含字母、数字、下划线、点或短横线";
    }
    if (mode === "login" && loginMethod === "password" && !trimmedIdentifier) {
      nextErrors.identifier = "请输入邮箱或用户名";
    }

    const usesEmail = (mode === "login" && loginMethod === "email_code") || (mode === "register" && registerMethod === "email");
    if (usesEmail) {
      if (!trimmedEmail) nextErrors.email = "请输入邮箱地址";
      else if (!trimmedEmail.includes("@")) nextErrors.email = "请输入有效的邮箱地址";
      if (code.some((digit) => !digit)) nextErrors.code = "请输入 6 位数字验证码";
    }

    const usesPassword = mode === "register" || (mode === "login" && loginMethod === "password");
    if (usesPassword) {
      if (!password) nextErrors.password = mode === "register" ? "请设置密码" : "请输入密码";
      else if (mode === "register" && password.length < 8) nextErrors.password = "密码至少需要 8 位字符";
    }

    setFieldErrors(nextErrors);
    const order: AuthField[] = ["identifier", "email", "code", "password"];
    return order.find((field) => Boolean(nextErrors[field])) ?? null;
  }

  function authFieldSelector(field: AuthField): string | null {
    if (field === "identifier") {
      if (mode === "register" && registerMethod === "username") return "#auth-username";
      if (mode === "login" && loginMethod === "password") return "#auth-identifier";
      return null;
    }
    if (field === "email") return mode === "register" ? "#auth-reg-email" : "#auth-email";
    if (field === "code") return ".wb-otp-cell";
    if (field === "password") {
      if (mode === "register" && registerMethod === "username") return "#auth-user-password";
      if (mode === "register") return "#auth-reg-password";
      if (loginMethod === "password") return "#auth-password";
    }
    return null;
  }

  function focusInvalidField(field: AuthField) {
    window.setTimeout(() => {
      const selector = authFieldSelector(field);
      const input = selector ? document.querySelector<HTMLElement>(selector) : null;
      input?.focus();
    }, 0);
  }

  function applyAuthError(err: unknown, fallback: string) {
    const message = friendlyAuthError(err, fallback);
    if (message.includes("账号或密码错误")) {
      setFieldErrors({ password: message });
      setShakeKey((count) => count + 1);
      focusInvalidField("password");
      return;
    }
    if (message.includes("用户名已被注册") || message.includes("用户名格式")) {
      setFieldErrors({ identifier: message });
      setShakeKey((count) => count + 1);
      focusInvalidField("identifier");
      return;
    }
    if (message.includes("邮箱")) {
      setFieldErrors({ email: message });
      setShakeKey((count) => count + 1);
      focusInvalidField("email");
      return;
    }
    if (message.includes("密码")) {
      setFieldErrors({ password: message });
      setShakeKey((count) => count + 1);
      focusInvalidField("password");
      return;
    }
    setError(message);
  }

  function switchMode(nextMode: AuthMode, focusForm: boolean) {
    setFocusFirstField(focusForm);
    setMode(nextMode);
    resetMessages();
    setCode(emptyOtpSlots());
  }

  async function handleSendCode() {
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setError("");
      setFieldErrors((current) => ({ ...current, email: "请先输入有效的邮箱地址" }));
      setShakeKey((count) => count + 1);
      focusInvalidField("email");
      return;
    }
    setError("");
    setNotice("");
    clearFieldError("email");
    setSendingCode(true);
    try {
      const res = await sendEmailCode({ email: trimmedEmail, purpose: activePurpose });
      const waitSeconds = res.cooldown_seconds > 0 ? res.cooldown_seconds : 60;
      setCooldowns((prev) => ({ ...prev, [activePurpose]: waitSeconds }));
      setNotice("验证码已发送至邮箱，10 分钟内有效");
    } catch (err) {
      setError(friendlyAuthError(err, "发送验证码失败，请稍后重试"));
    } finally {
      setSendingCode(false);
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (submitting) return;
    setError("");
    setNotice("");
    const invalidField = validateForm();
    if (invalidField) {
      setShakeKey((count) => count + 1);
      focusInvalidField(invalidField);
      return;
    }

    setSubmitting(true);
    try {
      let payload;
      if (mode === "register") {
        if (registerMethod === "email") {
          payload = await registerWithEmail({
            email: email.trim(),
            code: code.join(""),
            password,
            display_name: displayName.trim() || undefined,
          });
        } else {
          payload = await register({
            username: identifier.trim(),
            password,
            display_name: displayName.trim() || identifier.trim(),
            user_type: "human",
          });
        }
      } else if (loginMethod === "email_code") {
        payload = await loginWithEmailCode({
          email: email.trim(),
          code: code.join(""),
        });
      } else {
        payload = await login({
          username: identifier.trim(),
          password,
        });
      }

      setSession(payload.user, payload.access_token);
      navigate(nextPath, { replace: true });
    } catch (err) {
      applyAuthError(err, mode === "login" ? "登录没有成功，请检查信息后重试" : "注册没有成功，请检查信息后重试");
    } finally {
      setSubmitting(false);
    }
  }

  const showGoogleSection = googleEnabled && Boolean(googleClientId);
  const hasInviteTarget = nextPath.startsWith("/rooms/");

  const updateEmail = (next: string) => {
    setEmail(next);
    clearFieldError("email");
  };
  const updateIdentifier = (next: string) => {
    setIdentifier(next);
    clearFieldError("identifier");
  };
  const updateCode = (next: string[]) => {
    setCode(next);
    clearFieldError("code");
  };
  const updatePassword = (next: string) => {
    setPassword(next);
    clearFieldError("password");
  };

  const renderOtpCodeSection = (inputId: string, label: string, showValidityMeta = false) => (
    <div className="wb-auth-field">
      <div className="wb-auth-field__head">
        <label>{label}{showValidityMeta && notice && <span className="wb-auth-field__meta"> · 10 分钟内有效</span>}</label>
        <button
          type="button"
          className="wb-auth-link-btn"
          disabled={sendingCode || activeCooldown > 0 || !email.trim()}
          onClick={() => void handleSendCode()}
        >
          {sendingCode
            ? "发送中…"
            : activeCooldown > 0
              ? `重新发送（${activeCooldown} 秒）`
              : "获取验证码"}
        </button>
      </div>
      <div ref={otpShakeRef} className="t-error-shake">
        <OtpCodeInput value={code} onChange={updateCode} disabled={submitting} inputId={inputId} error={fieldErrors.code} />
      </div>
      {countFilledOtpSlots(code) > 0 && !fieldErrors.code && (
        <p className="wb-auth-otp-hint" aria-live="polite">
          {formatOtpProgressHint(code)}
        </p>
      )}
      <AuthFieldError inputId={inputId} message={fieldErrors.code} />
    </div>
  );

  const renderEmailField = (id: string) => (
    <AuthTextField
      id={id}
      label="邮箱"
      type="email"
      value={email}
      onChange={updateEmail}
      placeholder="you@example.com"
      autoComplete="email"
      autoFocus={focusFirstField}
      error={fieldErrors.email}
      shakeKey={shakeKey}
    />
  );

  const renderDisplayNameField = (id: string) => (
    <AuthTextField
      id={id}
      label="显示名称（可选）"
      value={displayName}
      onChange={setDisplayNameInput}
      placeholder="群内展示的称呼"
      autoComplete="name"
    />
  );

  const renderNewPasswordField = (id: string) => (
    <PasswordInput
      id={id}
      label="设置密码"
      value={password}
      onChange={updatePassword}
      placeholder="至少 8 位字符"
      autoComplete="new-password"
      error={fieldErrors.password}
      shakeKey={shakeKey}
    />
  );

  return (
    <div className="wb-auth">
      <header className="wb-auth__top">
        <Link to="/" className="wb-auth__brand">
          <span className="wb-auth__mark" aria-hidden="true">
            <ParlorBadge size={24} />
          </span>
          <span className="wb-auth__wordmark">Parlor</span>
        </Link>
        <Link to="/" className="ui-button ui-button--ghost ui-button--sm">
          <ArrowLeft size={14} strokeWidth={1.9} />
          <span>返回首页</span>
        </Link>
      </header>

      <main className="wb-auth__center" data-glisse-backdrop="">
        <Suspense fallback={null}>
          <AtmosphereWallpaper mode="auth" seed="parlor-auth" />
        </Suspense>
        <div className="wb-auth__stage">
          <section className="wb-auth-intro" aria-labelledby="wb-auth-intro-title">
            <p className="wb-auth-intro__eyebrow">多助手房间</p>
            <h1 id="wb-auth-intro-title">把人和电脑助手接回同一个房间。</h1>
            <p className="wb-auth-intro__lead">登录后，可以让电脑助手进房帮忙。</p>
            <ul className="wb-auth-intro__facts" aria-label="登录后可用">
              {AUTH_INTRO_FACTS.map((fact) => (
                <li key={fact.title}>
                  <strong>{fact.title}</strong>
                  <span>{fact.body}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="wb-auth-card" role="region" aria-label={mode === "login" ? "登录" : "注册"}>
            <div className="wb-auth-card__content">
              <h2>{mode === "login" ? "登录 Parlor" : "创建账户"}</h2>
              <p className="wb-auth-card__sub">
                {mode === "login" ? (
                  <>输入已有账号即可进入；首次使用请先注册。</>
                ) : (
                  "端到端加密 · 一个人或多个团队都能用"
                )}
              </p>

              <div className="wb-auth-mode" role="radiogroup" aria-label="登录或注册">
                {AUTH_MODES.map((option) => (
                  <label key={option}>
                    <input
                      type="radio"
                      name="auth-mode"
                      checked={mode === option}
                      onChange={() => switchMode(option, false)}
                    />
                    <span>{option === "login" ? "登录" : "注册"}</span>
                  </label>
                ))}
              </div>

              {hasInviteTarget && (
                <span className="wb-auth-card__next-pill">
                  <Link2 size={12} strokeWidth={2} aria-hidden="true" />
                  登录后将自动回到邀请房间
                </span>
              )}

              {showGoogleSection && (
                <>
                  <div className="wb-auth-google">
                    {googleReady ? (
                      <div className="wb-auth-google__slot" ref={googleButtonRef} />
                    ) : (
                      <button
                        type="button"
                        className="wb-auth-google__fallback"
                        disabled
                      >
                        使用 Google 继续
                      </button>
                    )}
                  </div>
                  <div className="wb-auth-or">或使用邮箱</div>
                </>
              )}

              <form
                key={`${mode}:${mode === "login" ? loginMethod : registerMethod}`}
                className={showGoogleSection ? "wb-auth-form wb-auth-form--after-or" : "wb-auth-form"}
                onSubmit={handleSubmit}
              >
                {mode === "login" && loginMethod === "email_code" && (
                  <>
                    {renderEmailField("auth-email")}

                    {renderOtpCodeSection("auth-code", "验证码", true)}
                  </>
                )}

                {mode === "login" && loginMethod === "password" && (
                  <>
                    <AuthTextField
                      id="auth-identifier"
                      label="邮箱或用户名"
                      value={identifier}
                      onChange={updateIdentifier}
                      placeholder="输入邮箱或用户名"
                      autoComplete="username"
                      autoFocus={focusFirstField}
                      error={fieldErrors.identifier}
                      shakeKey={shakeKey}
                    />

                    <PasswordInput
                      id="auth-password"
                      label="密码"
                      value={password}
                      onChange={updatePassword}
                      placeholder="输入密码"
                      autoComplete="current-password"
                      error={fieldErrors.password}
                      shakeKey={shakeKey}
                    />
                  </>
                )}

                {mode === "register" && registerMethod === "email" && (
                  <>
                    {renderEmailField("auth-reg-email")}

                    {renderOtpCodeSection("auth-reg-code", "邮箱验证码")}

                    {renderDisplayNameField("auth-display-name")}

                    {renderNewPasswordField("auth-reg-password")}
                  </>
                )}

                {mode === "register" && registerMethod === "username" && (
                  <>
                    <AuthTextField
                      id="auth-username"
                      label="用户名"
                      value={identifier}
                      onChange={updateIdentifier}
                      placeholder="输入用户名"
                      autoComplete="username"
                      autoFocus={focusFirstField}
                      error={fieldErrors.identifier}
                      shakeKey={shakeKey}
                    />

                    {renderDisplayNameField("auth-user-display-name")}

                    {renderNewPasswordField("auth-user-password")}
                  </>
                )}

                {notice && (
                  <div className="wb-auth-notice" role="status">
                    {notice}
                  </div>
                )}

                {error && (
                  <div className="wb-auth-error t-alert-reveal" role="alert">
                    {error}
                  </div>
                )}

                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  className="wb-auth-submit"
                  status={submitting ? "loading" : "idle"}
                  loadingLabel={mode === "login" ? "正在登录…" : "正在创建账户…"}
                >
                  {mode === "login" ? "登录" : "创建账户并继续"}
                </Button>
              </form>

              <div className="wb-auth-links">
                {mode === "login" ? (
                  <button
                    type="button"
                    className="wb-auth-link-btn"
                    onClick={() => {
                      setFocusFirstField(true);
                      setLoginMethod((m) => (m === "email_code" ? "password" : "email_code"));
                      resetMessages();
                    }}
                  >
                    {loginMethod === "email_code" ? "改用密码登录" : "改用邮箱验证码登录"}
                  </button>
                ) : (
                  <button
                    type="button"
                    className="wb-auth-link-btn"
                    onClick={() => {
                      setFocusFirstField(true);
                      setRegisterMethod((m) => (m === "email" ? "username" : "email"));
                      resetMessages();
                    }}
                  >
                    {registerMethod === "email" ? "改用用户名注册" : "改用邮箱验证码注册"}
                  </button>
                )}

                <button
                  type="button"
                  className="wb-auth-link-btn"
                  onClick={() => {
                    switchMode(mode === "login" ? "register" : "login", true);
                  }}
                >
                  {mode === "login" ? "注册账号" : "已有账号？去登录"}
                </button>
              </div>

              <div className="wb-auth-trust" role="note" aria-label="隐私与加密说明">
                <span className="wb-auth-trust__dot" aria-hidden="true" />
                <Lock size={12} strokeWidth={2} aria-hidden="true" />
                <span>端到端加密 · 密钥仅存于你的设备</span>
              </div>

              <p className="wb-auth-foot">
                <span>收到邀请链接？登录后会自动跳回对应房间。</span>
              </p>
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}

export default LoginPage;

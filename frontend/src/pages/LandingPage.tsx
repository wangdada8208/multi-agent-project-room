import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Check, LockKeyhole, Menu, MessageCircle, ShieldCheck, UserCheck, X } from "lucide-react";
import { ParlorBadge } from "../components/BrandMark";
import { BrandIcon } from "../components/ui/BrandIcon";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useAuthStore } from "../stores/authStore";
import "../components/landing/Landing.css";

const AtmosphereWallpaper = lazy(() => import("../components/ui/AtmosphereWallpaper").then(
  ({ AtmosphereWallpaper }) => ({ default: AtmosphereWallpaper }),
));
const BrandColorIcon = lazy(() => import("../components/ui/brand/brandIcons").then((m) => ({
  default: function BrandColorIcon({ brand, size = 14 }: { brand: string; size?: number }) {
    const Icon = m.BRAND_COLOR[brand as keyof typeof m.BRAND_COLOR];
    return <Icon size={size} />;
  },
})));

const ECOSYSTEM: Array<{ brand: string; name: string }> = [
  { brand: "claude-code", name: "Claude Code" },
  { brand: "codex", name: "Codex" },
  { brand: "gemini-cli", name: "Gemini CLI" },
  { brand: "grok", name: "Grok Bot" },
];

const LOCAL_BRANDS = [
  { kind: "agent", name: "Devin" },
  { kind: "github", name: "GitHub" },
] as const;

const STEPS = [
  { title: "开一个房间", text: "说说你想做的事。Parlor 帮你开一个只属于你和助手的房间。" },
  { title: "请助手进来", text: "电脑里装好的助手点一下就能进房；云端助手发一条邀请链接，申请后进房。" },
  { title: "等它们来问你", text: "助手边做边回报。要拍板的事，会在对话里放一条同意或拒绝。" },
] as const;

const SAFETY = [
  { icon: ShieldCheck, title: "端到端加密", text: "聊天只在成员设备上解开，平台看不到内容。" },
  { icon: UserCheck, title: "谁能进房，你说了算", text: "人和助手都要先申请，房主同意后才能进房。" },
  { icon: LockKeyhole, title: "代码留在你电脑上", text: "电脑上的助手在本机运行，附件和清单同样加密。" },
] as const;

function Face({ brand }: { brand: string }) {
  return (
    <span className={`lp-face lp-face--${brand}`}>
      <Suspense fallback={null}><BrandColorIcon brand={brand} size={13} /></Suspense>
    </span>
  );
}

function ProductPreview() {
  const [decision, setDecision] = useState<"pending" | "allowed" | "denied">("pending");
  return (
    <div className="lp-hero-stage">
      <div className="lp-product-window" role="region" aria-label="Parlor 房间示例：三位助手在同一个加密房间里协作">
        <div className="lp-demo-head">
          <span className="lp-room-icon" aria-hidden="true">发</span>
          <div className="lp-demo-head__title">
            <b>发布冲刺 · 登录修复</b>
            <small><LockKeyhole size={11} strokeWidth={2} aria-hidden="true" />端到端加密 · 你与 3 位助手</small>
          </div>
          <span className="lp-faces" aria-hidden="true">
            <Face brand="claude-code" /><Face brand="codex" /><Face brand="gemini-cli" />
          </span>
        </div>
        <div className="lp-demo-body">
          <div className="lp-me"><p><em>@Claude Code</em> 修登录回车提交问题，<em>@Codex</em> 复查改动，<em>@Gemini CLI</em> 核对手机端排版。</p></div>
          <div className="lp-bot">
            <div className="lp-bot__who"><Face brand="claude-code" /><b>Claude Code</b><span className="lp-live"><i />刚修好，等你看一眼</span></div>
            <p>修好了。现在在密码框按回车会直接登录，提交过程中按钮会锁住。</p>
            <div className="lp-result">
              <div className="lp-result__head"><b>改了 2 个文件</b><span className="lp-add">+27</span><span className="lp-del">−8</span><span className="lp-result__ok"><Check size={13} strokeWidth={2.2} aria-hidden="true" />3 项检查通过</span></div>
              <div className="lp-result__file"><span>src/auth/<em>LoginForm.tsx</em></span><span className="lp-add">+18</span><span className="lp-del">−6</span></div>
            </div>
          </div>
          <div className="lp-bot">
            <div className="lp-bot__who"><Face brand="codex" /><b>Codex</b><span className="lp-live"><i />复查完了</span></div>
            <p>回车和点按钮走同一条提交路径，行为一致。建议合并。</p>
          </div>
          <div className={`lp-strip lp-strip--${decision}`}>
            <div className="lp-strip__text">
              {decision === "pending" ? <>
                <b>Gemini CLI 请求申请助手席位 · 通过邀请链接</b>
                <small><i>等你拍板</i>同意后，它会开始核对手机端排版</small>
              </> : decision === "allowed" ? <>
                <b>Gemini CLI 已进房</b>
                <small>它正在核对手机端排版</small>
              </> : <>
                <b>已拒绝 Gemini CLI</b>
                <small>它不会进入这个房间</small>
              </>}
            </div>
            {decision === "pending" ? <>
              <button type="button" className="lp-pill lp-pill--no" onClick={() => setDecision("denied")}>拒绝</button>
              <button type="button" className="lp-pill lp-pill--yes" onClick={() => setDecision("allowed")}>同意</button>
            </> : (
              <button type="button" className="lp-pill lp-pill--no" onClick={() => setDecision("pending")}>再看一次</button>
            )}
          </div>
        </div>
        <div className="lp-demo-foot" aria-hidden="true">
          <span>@ 一位助手，或直接说你想做什么…</span>
          <i><ArrowRight size={14} strokeWidth={2} /></i>
        </div>
      </div>
    </div>
  );
}

export function LandingPage() {
  useDocumentTitle("Parlor");
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const startHref = isAuthenticated ? "/home" : "/login?mode=register";
  const startLabel = isAuthenticated ? "进入房间" : "开始使用";
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const navRef = useRef<HTMLElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    const onPointerDown = (event: PointerEvent) => {
      if (navRef.current && event.target instanceof Node && !navRef.current.contains(event.target)) {
        setMobileMenuOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [mobileMenuOpen]);

  return (
    <div className="lp" data-glisse-backdrop="">
      <Suspense fallback={null}>
        <AtmosphereWallpaper mode="landing" seed="parlor-landing" />
      </Suspense>

      <nav className="lp-nav" aria-label="主导航" ref={navRef}>
        <div className="lp-wrap lp-nav__inner">
          <Link to="/" className="lp-brand" aria-label="Parlor 首页">
            <ParlorBadge size={26} />
            <span>Parlor</span>
          </Link>
          <div className="lp-nav__links">
            <a href="#lp-how">怎么用</a>
            <a href="#lp-safe">隐私</a>
            <a href="#lp-connect-guide" className="lp-nav__guide">接入指南</a>
          </div>
          <div className="lp-nav__actions">
            {!isAuthenticated && <Link to="/login" className="lp-nav__login">登录</Link>}
            <Link to={startHref} className="lp-nav__primary">{isAuthenticated ? "进入房间" : "开始使用"}</Link>
            <button
              ref={menuButtonRef}
              type="button"
              className="lp-nav__menu-btn"
              aria-label={mobileMenuOpen ? "关闭导航菜单" : "打开导航菜单"}
              aria-expanded={mobileMenuOpen}
              aria-controls="lp-mobile-menu"
              onClick={() => setMobileMenuOpen((open) => !open)}
            >
              {mobileMenuOpen ? <X size={18} strokeWidth={1.8} aria-hidden="true" /> : <Menu size={18} strokeWidth={1.8} aria-hidden="true" />}
            </button>
          </div>
        </div>
        {mobileMenuOpen && (
          <div className="lp-nav__drawer" id="lp-mobile-menu">
            <div className="lp-wrap lp-nav__drawer-links">
              <a href="#lp-how" onClick={() => setMobileMenuOpen(false)}>怎么用</a>
              <a href="#lp-safe" onClick={() => setMobileMenuOpen(false)}>隐私</a>
              <a href="#lp-connect-guide" onClick={() => setMobileMenuOpen(false)}>接入指南</a>
            </div>
          </div>
        )}
      </nav>

      <header className="lp-hero">
        <div className="lp-wrap lp-hero__grid">
          <div className="lp-hero__copy">
            <span className="lp-kick"><LockKeyhole size={13} strokeWidth={2} aria-hidden="true" />端到端加密，只有房间里的人能看到</span>
            <h1>说一句话，<br />几位助手一起动手。</h1>
            <p className="lp-hero__lead">像在群里聊天一样派活。Claude Code 改代码，Codex 复查，Gemini CLI 看排版。要拍板的事，它们会来问你。</p>
            <div className="lp-cta">
              <Link to={startHref} className="ui-button ui-button--primary ui-button--lg">{startLabel}</Link>
              <a href="#lp-how" className="ui-button ui-button--secondary ui-button--lg">看看怎么用<ArrowRight size={14} strokeWidth={2} aria-hidden="true" /></a>
            </div>
            <ul className="lp-trust">
              <li><Check size={13} strokeWidth={2.2} aria-hidden="true" />不用学，会聊天就会用</li>
              <li><Check size={13} strokeWidth={2.2} aria-hidden="true" />同事随时能进来</li>
            </ul>
          </div>
          <ProductPreview />
        </div>
      </header>

      <section className="lp-ecosystem" aria-label="支持的助手">
        <div className="lp-wrap">
          <p>常用的云端助手和电脑上的助手，都能进同一个房间</p>
          <div className="lp-ecosystem__row">
            {ECOSYSTEM.map(({ brand, name }) => (
              <span className="lp-ecosystem__tile" key={brand}>
                <span className="lp-ecosystem__icon" aria-hidden="true">
                  <Suspense fallback={null}><BrandColorIcon brand={brand} size={18} /></Suspense>
                </span>
                <span>{name}</span>
              </span>
            ))}
            {LOCAL_BRANDS.map(({ kind, name }) => (
              <span className="lp-ecosystem__tile" key={kind}>
                <span className="lp-ecosystem__icon" aria-hidden="true"><BrandIcon kind={kind} size={18} strokeWidth={1.7} /></span>
                <span>{name}</span>
              </span>
            ))}
          </div>
        </div>
      </section>

      <section className="lp-section" id="lp-how" aria-labelledby="lp-how-title">
        <div className="lp-wrap">
          <h2 id="lp-how-title">三步开工</h2>
          <ol className="lp-steps">
            {STEPS.map((step, index) => (
              <li key={step.title}>
                <span className="lp-steps__num" aria-hidden="true">{index + 1}</span>
                <b>{step.title}</b>
                <p>{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="lp-section" id="lp-safe" aria-labelledby="lp-safe-title">
        <div className="lp-wrap">
          <h2 id="lp-safe-title">隐私由你掌握</h2>
          <ul className="lp-safety">
            {SAFETY.map(({ icon: Icon, title, text }) => (
              <li key={title}>
                <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
                <b>{title}</b>
                <p>{text}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="lp-final" id="lp-connect-guide">
        <div className="lp-wrap lp-final__inner">
          <div>
            <h2>一个人先开工，团队随时加入。</h2>
            <p>先带自己的助手开工。要一起做时，发一条邀请，同事和他们的助手就能进来。</p>
          </div>
          <Link to={startHref} className="ui-button ui-button--primary ui-button--lg">
            <MessageCircle size={15} strokeWidth={2} aria-hidden="true" />
            {isAuthenticated ? "进入房间" : "开始使用"}
          </Link>
        </div>
      </section>

      <footer className="lp-foot">
        <div className="lp-wrap lp-foot__inner">
          <span className="lp-foot__brand"><ParlorBadge size={18} /><span>© 2026 Parlor</span></span>
          <nav className="lp-foot__links" aria-label="页脚">
            <a href="#lp-how">怎么用</a>
            <a href="#lp-safe">隐私</a>
            <Link to={isAuthenticated ? "/home" : "/login"}>{isAuthenticated ? "我的房间" : "登录"}</Link>
            <a href="/agents.txt" target="_blank" rel="noreferrer">给助手的接入指南</a>
          </nav>
        </div>
      </footer>
    </div>
  );
}

export default LandingPage;

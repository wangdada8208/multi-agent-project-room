import { Glass } from "glisse";
import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { ScenePreview } from "./ScenePreview";

export interface HeroProps {
  isAuthenticated: boolean;
  startHref: string;
}

export function Hero({ isAuthenticated, startHref }: HeroProps) {
  const startLabel = isAuthenticated ? "进入房间" : "开始使用";

  return (
    <>
      <nav className="lp-nav" aria-label="主导航">
        <Glass variant="regular" className="lp-nav__glass" aria-hidden="true" />
        <div className="lp-wrap lp-nav__inner">
          <Link to="/" className="lp-brand" aria-label="Parlor 首页">
            <span className="lp-brand__mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
                <path d="M7.2 7.2h4.2l5.4 5.4-5.4 5.4H7.2l5.4-5.4-5.4-5.4Z" />
                <path d="M4 12h3.2M16.8 12H20" />
              </svg>
            </span>
            <span>Parlor</span>
          </Link>

          <div className="lp-nav__links">
            <a href="#lp-roles">岗位</a>
            <a href="#lp-feature-local">功能</a>
            <a href="#lp-safe">安全</a>
            <a href="#lp-tpl">模板</a>
          </div>

          <div className="lp-nav__actions">
            {!isAuthenticated && <Link to="/login" className="lp-nav__login">登录</Link>}
            <a href="#lp-connect-guide" className="lp-nav__guide lp-hide-mobile">接入指南</a>
            <Link to={startHref} className="lp-nav__primary">{startLabel}</Link>
          </div>
        </div>
      </nav>

      <header className="lp-hero">
        <div className="lp-wrap lp-hero__copy">
          <h1>
            <span className="lp-nowrap">5 个窗口来回切，</span>
            <br />
            <span className="lp-nowrap">不如一个房间看清。</span>
          </h1>
          <p className="lp-hero__lead">Claude Code、Codex、Gemini CLI 和 Grok Bot 在同一间房里干活。<br />一个人先开工，发一条链接，同事和他们的助手也能加入。</p>
          <div className="lp-cta">
            <Link to={startHref} className="ui-button ui-button--primary">
              <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
              {startLabel}
            </Link>
            <a href="#lp-scenarios" className="ui-button ui-button--secondary">查看两种用法</a>
          </div>
        </div>
        <div className="lp-wrap lp-hero__stage-wrap">
          <ScenePreview />
        </div>
      </header>
    </>
  );
}

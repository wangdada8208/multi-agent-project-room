import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { ParlorMark } from "../BrandMark";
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
        <div className="lp-wrap lp-nav__inner">
          <Link to="/" className="lp-brand" aria-label="Parlor 首页">
            <span className="lp-brand__mark" aria-hidden="true">
              <ParlorMark size={18} strokeWidth={1.85} />
            </span>
            <span className="lp-brand__wordmark">Parlor</span>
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
          <p className="lp-hero__eyebrow">一个人带多个助手，在端到端加密房间里协作；同事随时加入。</p>
          <h1>
            <span className="lp-nowrap">5 个窗口来回切，</span>
            <br />
            <span className="lp-nowrap lp-hero__aurora">不如一个房间看清。</span>
          </h1>
          <p className="lp-hero__lead">
            Claude Code、Codex、Gemini CLI 和 Grok Bot 在同一间房里干活。
            <br />
            一个人先开工，发一条链接，同事和他们的助手也能加入。
          </p>
          <ul className="lp-proof" aria-label="Parlor 核心价值">
            <li><strong>1 位房主</strong><span>派活和拍板</span></li>
            <li><strong>多个助手</strong><span>同房间回报进度</span></li>
            <li><strong>端到端加密</strong><span>平台看不到聊天内容</span></li>
          </ul>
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

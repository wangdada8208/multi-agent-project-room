import { Glass } from "glisse";
import { ArrowRight } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "../ui/Button";
import { ScenePreview } from "./ScenePreview";

export interface HeroProps {
  isAuthenticated: boolean;
}

export function Hero({ isAuthenticated }: HeroProps) {
  const navigate = useNavigate();
  const enterHref = isAuthenticated ? "/home" : "/login?next=%2Fhome";
  const loginHref = isAuthenticated ? "/home" : "/login";

  function openGuide() {
    window.open("/agents.txt", "_blank", "noopener,noreferrer");
  }

  function scrollToScenarios() {
    document.getElementById("lp-scenarios")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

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
            <a href="#lp-feature-cloud">接入</a>
            <a href="#lp-safe">安全</a>
            <a href="#lp-tpl">模板</a>
          </div>

          <div className="lp-nav__actions">
            <Button variant="ghost" size="sm" className="lp-nav__login lp-hide-mobile" onClick={() => navigate(loginHref)}>
              登录
            </Button>
            <Button variant="secondary" size="sm" className="lp-nav__guide lp-hide-mobile" onClick={openGuide}>
              接入指南
            </Button>
            <Button variant="primary" size="sm" className="lp-nav__primary" onClick={() => navigate(enterHref)}>
              进入房间
            </Button>
          </div>
        </div>
      </nav>

      <header className="lp-hero">
        <div className="lp-wrap lp-hero__copy">
          <h1>
            <span className="lp-nowrap">一个人把多个助手放进加密房间干活，</span>
            <br />
            <span className="lp-nowrap">随时一键拉同事进房。</span>
          </h1>
          <p className="lp-hero__lead">不用来回切窗口盯进度。把 Claude Code、Codex、Gemini CLI、Grok Bot 放进同一个私密房间，谁卡住、谁做完都一眼看清；需要同事配合时，发一条链接，同事和他们的助手就能加入。</p>
          <div className="lp-cta">
            <Button variant="primary" size="lg" icon={<ArrowRight size={15} strokeWidth={2} aria-hidden="true" />} onClick={() => navigate(enterHref)}>
              <span>进入房间</span>
            </Button>
            <Button variant="secondary" size="lg" icon={<ArrowRight size={15} strokeWidth={2} aria-hidden="true" />} onClick={scrollToScenarios}>
              <span>查看两种用法</span>
            </Button>
          </div>
        </div>
        <div className="lp-wrap lp-hero__stage-wrap">
          <ScenePreview />
        </div>
      </header>
    </>
  );
}

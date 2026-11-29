import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { AgentKinds } from "../components/landing/AgentKinds";
import { Hero } from "../components/landing/Hero";
import { SafetyGrid } from "../components/landing/SafetyGrid";
import { TemplateGrid } from "../components/landing/TemplateGrid";
import { BrandIcon, type BrandKey } from "../components/ui/BrandIcon";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useAuthStore } from "../stores/authStore";
import "../components/landing/Landing.css";

const ECOSYSTEM: Array<{ key: BrandKey; name: string }> = [
  { key: "claude", name: "Claude Code" },
  { key: "codex", name: "Codex" },
  { key: "gemini", name: "Gemini" },
  { key: "grok", name: "Grok" },
  { key: "muse", name: "Muse" },
  { key: "ollama", name: "Ollama" },
  { key: "github", name: "GitHub" },
];

export function LandingPage() {
  useDocumentTitle("Parlor");
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const enterHref = isAuthenticated ? "/home" : "/login?next=%2Fhome";

  return (
    <div className="lp">
      <Hero isAuthenticated={isAuthenticated} />

      <section className="lp-ecosystem" aria-label="支持的助手生态">
        <div className="lp-wrap">
          <p>常用云端与电脑端助手，都能进同一个房间</p>
          <div className="lp-ecosystem__grid">
            {ECOSYSTEM.map(({ key, name }) => (
              <div className="lp-ecosystem__tile" key={key}>
                <BrandIcon kind={key} size={24} strokeWidth={1.7} />
                <span>{name}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      <AgentKinds />
      <SafetyGrid />
      <TemplateGrid />

      <section className="lp-final">
        <div className="lp-wrap lp-final__inner">
          <div>
            <h2>一个人先开工，团队随时加入。</h2>
            <p>一分钟建好房间，先接自己的助手；之后发链接就能拉同事和他们的助手。</p>
          </div>
          <Link to={enterHref} className="ui-button ui-button--primary ui-button--lg">
            <span>进入房间</span>
            <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
          </Link>
        </div>
      </section>

      <footer className="lp-foot">
        <div className="lp-wrap lp-foot__inner">
          <span>© 2026 Parlor</span>
          <div className="lp-foot__links">
            <span>服务运行正常</span>
            <span aria-hidden="true">·</span>
            <span>端到端加密保护</span>
            <span aria-hidden="true">·</span>
            <a
              href="/agents.txt"
              target="_blank"
              rel="noreferrer"
              style={{ minHeight: 40, display: "inline-flex", alignItems: "center" }}
            >
              给助手的接口说明
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}

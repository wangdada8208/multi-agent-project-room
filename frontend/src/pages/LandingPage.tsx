import { useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { AgentKinds } from "../components/landing/AgentKinds";
import { Hero } from "../components/landing/Hero";
import { SafetyGrid } from "../components/landing/SafetyGrid";
import { TemplateGrid } from "../components/landing/TemplateGrid";
import { BrandIcon, type BrandKey } from "../components/ui/BrandIcon";
import { Button } from "../components/ui/Button";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useAuthStore } from "../stores/authStore";
import "../components/landing/Landing.css";

const ECOSYSTEM: Array<{ key: BrandKey; name: string }> = [
  { key: "claude", name: "Claude Code" },
  { key: "codex", name: "Codex" },
  { key: "gemini", name: "Gemini CLI" },
  { key: "grok", name: "Grok Bot" },
  { key: "muse", name: "Muse" },
  { key: "ollama", name: "Ollama" },
  { key: "github", name: "GitHub" },
];

const ASSISTANT_ROLES = [
  {
    title: "代码助手",
    tools: "Claude Code · Codex",
    work: "修缺陷、补测试、跑回归。卡住时停下来说清原因。",
  },
  {
    title: "设计与审阅助手",
    tools: "Gemini CLI",
    work: "看界面、审方案、找遗漏。不同意见直接摆出来。",
  },
  {
    title: "调研与文案助手",
    tools: "Grok Bot",
    work: "查资料、理结论、写初稿。来源和不确定处分开写。",
  },
] as const;

export function LandingPage() {
  useDocumentTitle("Parlor");
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const navigate = useNavigate();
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

      <section className="lp-roles" id="lp-roles" aria-labelledby="lp-roles-title">
        <div className="lp-wrap">
          <div className="lp-section-head">
            <p className="lp-section-kicker">先分工，再进房</p>
            <h2 id="lp-roles-title">助手越多，越要先把岗位说清楚。</h2>
            <p>进度散在窗口里，就会没人知道谁该做什么。岗位清楚后，你定目标和边界，谁在做、谁卡住、谁完成，都回到同一个房间。</p>
          </div>
          <div className="lp-role-grid">
            {ASSISTANT_ROLES.map((role) => (
              <article className="lp-role-card" key={role.title}>
                <div className="lp-role-card__head">
                  <h3>{role.title}</h3>
                  <p>{role.tools}</p>
                </div>
                <p className="lp-role-card__work">{role.work}</p>
              </article>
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
            <p>先建好房间，接自己的助手；需要协作时，发链接就能拉同事和他们的助手。</p>
          </div>
          <Button variant="primary" size="lg" icon={<ArrowRight size={15} strokeWidth={2} aria-hidden="true" />} onClick={() => navigate(enterHref)}>
            <span>进入房间</span>
          </Button>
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
            >
              给助手的接口说明
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}

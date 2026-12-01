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
  { key: "agent", name: "Devin" },
  { key: "muse", name: "Muse" },
  { key: "ollama", name: "Ollama" },
  { key: "github", name: "GitHub" },
];

const ASSISTANT_ROLES = [
  {
    title: "前端 / 后端开发",
    tools: "常派给 Claude Code",
    assign: "写页面、改后台功能、修缺陷、补检查。",
    report: "每一步说进度；改完交代码前后对照。",
  },
  {
    title: "代码复查",
    tools: "常派给 Codex",
    assign: "看改动有没有漏、有没有风险。",
    report: "把问题和建议写成清单；卡住时说明缺什么。",
  },
  {
    title: "测试验收",
    tools: "常派给 Gemini CLI",
    assign: "跑检查、看截图、核对验收标准。",
    report: "通过、失败、待你确认，逐条写清。",
  },
  {
    title: "资料整理",
    tools: "常派给 Grok Bot",
    assign: "查资料、比方案、整理结论。",
    report: "来源、能确定和不能确定的地方分开写。",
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
            <h2 id="lp-roles-title">先给助手一张岗位名片。</h2>
            <p>你只管派活和验收。每个助手都按岗位回报进度；代码改动带前后对照，看准后再放进核对清单。</p>
          </div>
          <div className="lp-role-grid">
            {ASSISTANT_ROLES.map((role) => (
              <article className="lp-role-card" key={role.title}>
                <div className="lp-role-card__head">
                  <h3>{role.title}</h3>
                  <p>{role.tools}</p>
                </div>
                <dl className="lp-role-card__facts">
                  <div>
                    <dt>派它</dt>
                    <dd>{role.assign}</dd>
                  </div>
                  <div>
                    <dt>汇报</dt>
                    <dd>{role.report}</dd>
                  </div>
                </dl>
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

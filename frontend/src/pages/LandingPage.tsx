import { lazy, Suspense } from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { ParlorMark } from "../components/BrandMark";
import { AgentKinds } from "../components/landing/AgentKinds";
import { Hero } from "../components/landing/Hero";
import { SafetyGrid } from "../components/landing/SafetyGrid";
import { TemplateGrid } from "../components/landing/TemplateGrid";
import { BrandIcon } from "../components/ui/BrandIcon";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useAuthStore } from "../stores/authStore";
import "../components/landing/Landing.css";

const AtmosphereWallpaper = lazy(() => import("../components/ui/AtmosphereWallpaper").then(
  ({ AtmosphereWallpaper }) => ({ default: AtmosphereWallpaper }),
));
const BrandColorIcon = lazy(() => import("../components/ui/brand/brandIcons").then((m) => ({
  default: function BrandColorIcon({ brand }: { brand: string }) {
    const Icon = m.BRAND_COLOR[brand as keyof typeof m.BRAND_COLOR];
    return <Icon size={24} />;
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
  const startHref = isAuthenticated ? "/home" : "/login?mode=register";

  return (
    <div className="lp" data-glisse-backdrop="">
      <Suspense fallback={null}>
        <AtmosphereWallpaper mode="landing" seed="parlor-landing" />
      </Suspense>
      <Hero isAuthenticated={isAuthenticated} startHref={startHref} />

      <section className="lp-ecosystem" aria-label="支持的助手生态">
        <div className="lp-wrap">
          <p>常用云端与电脑端助手，都能进同一个房间</p>
          <div className="lp-ecosystem__field">
            <svg className="lp-ecosystem__wires" viewBox="0 0 1200 180" preserveAspectRatio="none" aria-hidden="true" focusable="false">
              <path d="M100 168 C320 120 470 60 600 14" />
              <path d="M300 174 C420 120 520 64 600 14" />
              <path d="M500 178 C550 118 580 66 600 14" />
              <path d="M700 178 C650 118 620 66 600 14" />
              <path d="M900 174 C780 120 680 64 600 14" />
              <path d="M1100 168 C880 120 730 60 600 14" />
            </svg>
            <div className="lp-ecosystem__grid">
              {ECOSYSTEM.map(({ brand, name }) => (
                <div className="lp-ecosystem__tile" key={brand}>
                  <span className="lp-ecosystem__icon" aria-hidden="true">
                    <Suspense fallback={<span className="lp-ecosystem__icon--pending" />}>
                      <BrandColorIcon brand={brand} />
                    </Suspense>
                  </span>
                  <span>{name}</span>
                </div>
              ))}
              {LOCAL_BRANDS.map(({ kind, name }) => (
                <div className="lp-ecosystem__tile" key={kind}>
                  <BrandIcon kind={kind} size={24} strokeWidth={1.7} />
                  <span>{name}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section className="lp-roles" id="lp-roles" aria-labelledby="lp-roles-title">
        <div className="lp-wrap">
          <div className="lp-section-head">
            <h2 id="lp-roles-title">先给助手一张岗位名片。</h2>
            <p>你只管派活和验收。助手按岗位回报进度；改动带前后对照，看准后放进核对清单。</p>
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
            <p>先带自己的助手开工。要一起做时，在同一个房间发邀请，同事和他们的助手就能加入。</p>
          </div>
          <Link to={startHref} className="ui-button ui-button--primary ui-button--lg">
            <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
            {isAuthenticated ? "进入房间" : "开始使用"}
          </Link>
        </div>
      </section>

      <footer className="lp-foot">
        <div className="lp-wrap lp-foot__inner">
          <span className="lp-foot__brand">
            <ParlorMark size={15} strokeWidth={1.8} />
            <span>© 2026 Parlor</span>
          </span>
          <div className="lp-foot__links">
            <span>端到端加密保护</span>
            <span aria-hidden="true">·</span>
            <a
              href="/agents.txt"
              target="_blank"
              rel="noreferrer"
            >
              给助手的接入指南
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}

export default LandingPage;

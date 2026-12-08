import { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2 } from "lucide-react";
import { PairingGuide } from "../components/agents/PairingGuide";
import { AgentGlassBackdrop } from "../components/agents/GlassBackdrop";
import { HelperIntroDemo } from "../components/HelperIntroDemo";
import { AppShell } from "../components/layout/AppShell";
import { Button } from "../components/ui/Button";
import { usePairingCode } from "../hooks/agents/useLocalAgents";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useLocalHelper } from "../hooks/useLocalHelper";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { apiUrl } from "../lib/api";
import { isMobileBrowser } from "../lib/localHelper";
import { AppQueryProvider } from "../lib/appQueryClient";
import "./HelperPage.css";
import "../components/agents/Agents.css";
import "../styles-workspace.css";

function HelperPageContent() {
  useDocumentTitle("接入电脑助手 · Parlor");
  const mobile = useViewportWidth() < 768 || isMobileBrowser();
  const { pairing, pairingError, ensurePairing } = usePairingCode();
  const helper = useLocalHelper(!mobile, {
    trackWait: true,
    waitStartedAt: pairing?.issuedAtMs,
  });
  const hubOrigin = new URL(apiUrl(""), window.location.href).origin;
  const running = helper.available;
  const paired = helper.probe?.state === "running" && helper.probe.hello.paired;

  useEffect(() => {
    ensurePairing(false);
  }, [ensurePairing]);

  return <AppShell>
    <div className="helper-page">
      <header className="helper-page__hero">
        <p className="helper-page__eyebrow">电脑端助手</p>
        <h1>三步，把这台电脑接进来</h1>
        <p>先在这台电脑运行一行命令，再确认配对。完成后，就能让电脑上的助手进房间帮忙。</p>
      </header>

      <ol className="helper-page__steps" aria-label="接入进度">
        <li className={running ? "is-done" : "is-current"}>
          <span aria-hidden="true">{running ? <CheckCircle2 size={16} /> : "1"}</span>
          <strong>安装并启动</strong>
          <small>{running ? "电脑助手已启动" : "复制命令到电脑终端"}</small>
        </li>
        <li className={paired ? "is-done" : running ? "is-current" : ""}>
          <span aria-hidden="true">{paired ? <CheckCircle2 size={16} /> : "2"}</span>
          <strong>确认配对</strong>
          <small>{paired ? "这台电脑已绑定" : "页面会自动确认"}</small>
        </li>
        <li>
          <span aria-hidden="true">3</span>
          <strong>进房帮忙</strong>
          <small>选择房间和助手</small>
        </li>
      </ol>

      <section className="helper-page__card" aria-labelledby="helper-pairing-title">
        <AgentGlassBackdrop />
        <div className="helper-page__card-head">
          <div>
            <h2 id="helper-pairing-title">第 1 步：复制并运行配对命令</h2>
            <p>{mobile ? "手机和平板不能直接运行这行命令。请把它发到电脑，在电脑终端里运行。" : "命令只在这台电脑上运行一次。页面会自动检查进度。"}</p>
          </div>
          {paired ? <span className="helper-page__ready" role="status"><CheckCircle2 size={15} />已配对</span> : null}
        </div>
        <PairingGuide
          mobile={mobile}
          running={running}
          pairing={pairing}
          error={pairingError}
          hubOrigin={hubOrigin}
          demoInDetails={false}
          onGenerate={() => ensurePairing(true)}
        />
        {paired ? <div className="helper-page__next">
          <p><strong>第 3 步：</strong>这台电脑已经准备好。现在去选房间和助手。</p>
          <Link className="ui-button ui-button--primary" to="/agents">去选择房间<ArrowRight size={15} /></Link>
        </div> : null}
      </section>

      <section className="helper-page__card helper-page__demo" aria-labelledby="helper-demo-title">
        <AgentGlassBackdrop />
        <div className="helper-page__card-head">
          <div>
            <h2 id="helper-demo-title">先看一遍会发生什么</h2>
            <p>这段演示只说明操作顺序，不会改动你的电脑。</p>
          </div>
        </div>
        <HelperIntroDemo />
      </section>

      <footer className="helper-page__footer">
        <p>配对完成后，你可以在「接入助手」里选择要帮忙的房间。</p>
        <Button variant="secondary" onClick={() => { window.location.href = "/agents"; }}>打开接入助手</Button>
      </footer>
    </div>
  </AppShell>;
}

export function HelperPage() {
  return <AppQueryProvider><HelperPageContent /></AppQueryProvider>;
}

export default HelperPage;

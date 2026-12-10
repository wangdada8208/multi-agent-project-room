import { lazy, Suspense, useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2 } from "lucide-react";
import { PairingGuide } from "../components/agents/PairingGuide";
import { PermissionReceipt } from "../components/agents/PermissionReceipt";
import { PairingPhone } from "../components/agents/PairingPhone";
import { helperPackageUrl } from "../lib/localHelper";
import { CopyButton } from "../components/CopyButton";
import { HelperIntroDemo } from "../components/HelperIntroDemo";
import { AppShell } from "../components/layout/AppShell";
import { Button } from "../components/ui/Button";
import { GlassCard } from "../components/ui/GlassCard";
const AtmosphereWallpaper = lazy(() => import("../components/ui/AtmosphereWallpaper").then((m) => ({ default: m.AtmosphereWallpaper })));
import { usePairingCode } from "../hooks/agents/useLocalAgents";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useLocalHelper } from "../hooks/useLocalHelper";
import { useViewportWidth } from "../hooks/useViewportWidth";
import { apiUrl } from "../lib/api";
import { isMobileBrowser } from "../lib/localHelper";
import { AppQueryProvider } from "../lib/appQueryClient";
import "../components/agents/Agents.css";
import "./HelperPage.css";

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
      <Suspense fallback={null}><AtmosphereWallpaper mode="quiet" seed="helper" /></Suspense>
      <div className="helper-page__content">
      <header className="helper-page__hero">
        <p className="helper-page__eyebrow">电脑端助手</p>
        <h1>三步，把这台电脑接进来</h1>
        <p>先在这台电脑运行一段安装指令，再确认配对。完成后，就能让电脑上的助手进房间帮忙。</p>
      </header>

      <ol className="helper-page__steps" aria-label="接入进度">
        <li className={running ? "is-done" : "is-current"}>
          <span aria-hidden="true">{running ? <CheckCircle2 size={16} /> : "1"}</span>
          <strong>安装并启动</strong>
          <small>{running ? "电脑助手已启动" : "复制指令到电脑"}</small>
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

      <GlassCard className="helper-page__card" aria-labelledby="helper-pairing-title">
        <div className="helper-page__card-head">
          <div>
            <h2 id="helper-pairing-title">第 1 步：下载并安装电脑助手</h2>
            <p>{mobile ? "手机和平板不能直接运行这段指令。请把它发到电脑。" : "指令只在这台电脑上运行一次。页面会自动检查进度。"}</p>
          </div>
          {paired ? <span className="helper-page__ready" role="status"><CheckCircle2 size={15} />已配对</span> : null}
        </div>
        {!mobile && (
          <div className="helper-page__download-first">
            <a className="ui-button ui-button--primary" href={helperPackageUrl(hubOrigin)} download>
              下载电脑助手
            </a>
            <p>先把助手装到这台电脑上，再在浏览器里给它起个名字并批准。装好后页面会自动接上。</p>
            <label className="helper-page__name-label" htmlFor="helper-device-name">把这台电脑命名为「」并接入</label>
            <input id="helper-device-name" className="input" placeholder="比如：我的工作电脑" defaultValue="我的工作电脑" />
            <CopyButton text={helperPackageUrl(hubOrigin)} label="复制下载地址" />
          </div>
        )}
        <PermissionReceipt context="install" />
        {mobile ? (
          <PairingPhone url={`${hubOrigin}/helper`} />
        ) : (
          <PairingGuide
            mobile={mobile}
            running={running}
            pairing={pairing}
            error={pairingError}
            hubOrigin={hubOrigin}
            demoInDetails={false}
            presentation="guided"
            onGenerate={() => ensurePairing(true)}
          />
        )}
        {paired ? <div className="helper-page__next">
          <p><strong>第 3 步：</strong>这台电脑已经准备好。现在去选房间和助手。</p>
          <Link className="ui-button ui-button--primary" to="/agents">去选择房间<ArrowRight size={15} /></Link>
        </div> : null}
      </GlassCard>

      <section className="helper-page__card helper-page__demo" aria-labelledby="helper-demo-title">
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
    </div>
  </AppShell>;
}

export function HelperPage() {
  return <AppQueryProvider><HelperPageContent /></AppQueryProvider>;
}

export default HelperPage;

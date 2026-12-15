import { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2 } from "lucide-react";
import { PairingGuide } from "../components/agents/PairingGuide";
import { PermissionReceipt } from "../components/agents/PermissionReceipt";
import { PairingPhone } from "../components/agents/PairingPhone";
import { helperPackageUrl } from "../lib/localHelper";
import { CopyButton } from "../components/CopyButton";
import { HelperIntroDemo } from "../components/HelperIntroDemo";
import { AppShell } from "../components/layout/AppShell";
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
    if (!mobile && !paired) ensurePairing(false);
  }, [ensurePairing, mobile, paired]);

  return <AppShell mobileTopbarTitle="电脑助手">
    <div className="helper-page">
      <div className="helper-page__content">
      <header className="helper-page__hero">
        <p className="helper-page__eyebrow">电脑端助手</p>
        <h1>三步，把这台电脑接进来</h1>
        <p>下载并打开电脑助手，配对后就能在房间里 @ 它帮忙。</p>
      </header>

      <ol className="helper-page__steps" aria-label={paired ? "接入进度：进房帮忙" : running ? "接入进度：确认配对" : "接入进度：下载并打开"}>
        <li className={running ? "is-done" : "is-current"}>
          <span aria-hidden="true">{running ? <CheckCircle2 size={16} /> : "1"}</span>
          <strong>下载并打开</strong>
          <small>{running ? "电脑助手已启动" : "在电脑上操作"}</small>
        </li>
        <li className={paired ? "is-done" : running ? "is-current" : ""}>
          <span aria-hidden="true">{paired ? <CheckCircle2 size={16} /> : "2"}</span>
          <strong aria-current={running && !paired ? "step" : undefined}>确认配对</strong>
          <small>{paired ? "这台电脑已绑定" : "复制一次性配对码"}</small>
        </li>
        <li className={paired ? "is-current" : ""} aria-current={paired ? "step" : undefined}>
          <span aria-hidden="true">3</span>
          <strong>进房帮忙</strong>
          <small>进房间后 @ 助手</small>
        </li>
      </ol>

      <section className="helper-page__card" aria-labelledby="helper-pairing-title">
        <div className="helper-page__card-head">
          <div>
            <h2 id="helper-pairing-title">{mobile ? "先到电脑上继续" : paired ? "这台电脑已配对" : "下载并打开电脑助手"}</h2>
            <p>{mobile ? "把这一页的链接带到要接入的电脑。" : paired ? "现在可以让电脑上的助手进房帮忙。" : "安装后打开助手。如果需要安装步骤，可以展开下方的安装说明。"}</p>
          </div>
        </div>
        {!mobile && (
          paired ? null : <div className="helper-page__download-first">
            <a className="ui-button ui-button--primary" href={helperPackageUrl(hubOrigin)} download>下载电脑助手</a>
            <CopyButton text={helperPackageUrl(hubOrigin)} label="复制下载地址" />
          </div>
        )}
        {mobile ? (
          <PairingPhone url={`${hubOrigin}/helper`} />
        ) : !paired ? (
          <PairingGuide
            mobile={false}
            running={running}
            pairing={pairing}
            error={pairingError}
            hubOrigin={hubOrigin}
            demoInDetails={false}
            presentation="guided"
            onGenerate={() => ensurePairing(true)}
          />
        ) : null}
        {paired ? <div className="helper-page__next">
          <p>选好房间，接入助手后，在聊天里 @ 它就能交办。</p>
          <Link className="ui-button ui-button--primary" to="/agents">去选择房间<ArrowRight size={15} aria-hidden="true" /></Link>
        </div> : null}
        {!paired && <PermissionReceipt context="install" />}
      </section>

      <section className="helper-page__card helper-page__demo" aria-labelledby="helper-demo-title">
        <div className="helper-page__card-head">
          <div>
            <h2 id="helper-demo-title">先看一遍会发生什么</h2>
            <p>这段演示只说明操作顺序，不会改动你的电脑。</p>
          </div>
        </div>
        <HelperIntroDemo />
      </section>

      {!paired && <footer className="helper-page__footer">
        <Link className="ui-button ui-button--secondary" to="/agents">打开接入助手</Link>
      </footer>}
      </div>
    </div>
  </AppShell>;
}

export function HelperPage() {
  return <AppQueryProvider><HelperPageContent /></AppQueryProvider>;
}

export default HelperPage;

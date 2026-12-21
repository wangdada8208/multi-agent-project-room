import { Component, type ReactNode } from "react";
import "./ErrorBoundary.css";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorReport {
  code: string;
  time: string;
  path: string;
  type: string;
}

type CopyState = "idle" | "copied" | "failed";

type ErrorBoundaryState =
  | { kind: "ok" }
  | { kind: "failed"; report: ErrorReport; copyState: CopyState };

function makeReport(error: Error): ErrorReport {
  const path = window.location.pathname.replace(/^\/shared\/.*/u, "/shared/<已隐藏>") || "/";
  const type = /^[A-Za-z][A-Za-z0-9]{0,31}$/u.test(error.name) ? error.name : "Error";
  return {
    code: `P-${Date.now().toString(36).slice(-6).toUpperCase().padStart(6, "0")}`,
    time: new Date().toISOString(),
    path: path.split(/[?#]/u, 1)[0] || "/",
    type,
  };
}

function copyText(report: ErrorReport): string {
  return `短码：${report.code}\n时间：${report.time}\n页面：${report.path}\n错误类型：${report.type}`;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { kind: "ok" };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { kind: "failed", report: makeReport(error), copyState: "idle" };
  }

  async copyDetails(report: ErrorReport) {
    let copyState: CopyState = "copied";
    try {
      await navigator.clipboard.writeText(copyText(report));
    } catch {
      copyState = "failed";
    }
    this.setState({ kind: "failed", report, copyState });
  }

  render() {
    if (this.state.kind === "ok") return this.props.children;
    const { report, copyState } = this.state;

    return (
      <main className="error-boundary" role="alert">
        <section className="error-boundary__card" aria-labelledby="error-boundary-title">
          <h1 id="error-boundary-title">这个页面刚刚遇到了一点小问题</h1>
          <p>你的草稿和房间内容不会丢。</p>
          <div className="error-boundary__actions">
            <button className="error-boundary__button ui-button ui-button--primary" onClick={() => window.location.reload()}>
              重新加载当前页面
            </button>
            <a className="error-boundary__button ui-button ui-button--secondary" href="/home">回到房间列表</a>
            <button className="error-boundary__button ui-button ui-button--ghost" onClick={() => void this.copyDetails(report)}>
              复制脱敏排错摘要
            </button>
          </div>
          <p className="error-boundary__copy-state" role="status">
            {copyState === "copied" ? "已复制脱敏排错摘要。" : ""}
            {copyState === "failed" ? "复制未成功，请记下短码。" : ""}
          </p>
          <details className="error-boundary__details">
            <summary>查看脱敏排错摘要</summary>
            <pre>{copyText(report)}</pre>
            <p>摘要不包含口令、私钥、访问令牌、邮箱、房间正文或草稿。</p>
          </details>
        </section>
      </main>
    );
  }
}

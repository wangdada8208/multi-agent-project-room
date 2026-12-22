import { isMobileBrowser } from "../lib/localHelper";
import { useEffect, useRef, useState } from "react";
import { Plug } from "lucide-react";
import {
  buildConnectUrl,
  type ConnectClientRequest,
} from "../lib/connectClient";
import { formatPlainConnectError } from "../lib/domain/quickCommandConnect";

export interface ConnectButtonProps extends ConnectClientRequest {
  gatewayUrl?: string;
  className?: string;
  buttonText?: string;
  onSuccess: (data: { grant: unknown; signature: string; payload: unknown }) => void;
  onError?: (err: Error) => void;
}

export function ConnectButton({
  appId,
  scope,
  purpose,
  redirectUri,
  constraints,
  gatewayUrl = "http://127.0.0.1:8787",
  className = "",
  buttonText = "用 Parlor 连接",
  onSuccess,
  onError,
}: ConnectButtonProps) {
  const [connecting, setConnecting] = useState(false);
  const popupRef = useRef<Window | null>(null);

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      if (!popupRef.current || event.source !== popupRef.current ||
          event.origin !== new URL(gatewayUrl).origin) return;
      if (event.data?.type === "MAPR_CONNECT_RESPONSE") {
        popupRef.current = null;
        setConnecting(false);
        if (event.data.ok) {
          onSuccess({
            grant: event.data.grant,
            signature: event.data.signature,
            payload: event.data.payload,
          });
        } else {
          onError?.(new Error(formatPlainConnectError(event.data.reason)));
        }
      }
    }
    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, [gatewayUrl, onSuccess, onError]);

  useEffect(() => {
    if (!connecting) return;
    const timer = window.setInterval(() => {
      if (popupRef.current?.closed) {
        popupRef.current = null;
        setConnecting(false);
        onError?.(new Error("授权窗口已关闭，可重新发起申请"));
      }
    }, 500);
    return () => window.clearInterval(timer);
  }, [connecting, onError]);

  function handleClick() {
    const authUrl = buildConnectUrl(gatewayUrl, {
      appId,
      scope,
      purpose,
      redirectUri: redirectUri ?? window.location.href.split("#")[0],
      constraints,
    });
    if (isMobileBrowser() && new URL(authUrl).hostname === "127.0.0.1") {
      onError?.(new Error("请在运行本机网关的电脑浏览器中发起授权"));
      return;
    }
    setConnecting(true);
    const width = 540;
    const height = 640;
    const left = window.screenX + (window.outerWidth - width) / 2;
    const top = window.screenY + (window.outerHeight - height) / 2;

    const popup = window.open(
      authUrl,
      "mapr_connect_auth",
      `width=${width},height=${height},left=${left},top=${top},status=no,resizable=yes`
    );

    popupRef.current = popup;
    if (!popup) {
      setConnecting(false);
      onError?.(new Error("浏览器阻止了授权弹窗，请允许弹窗后重试"));
    }
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={connecting}
      data-connecting={connecting ? "true" : undefined}
      aria-busy={connecting || undefined}
      className={`btn btn-primary ${className}`.trim()}
    >
      <Plug size={15} strokeWidth={1.9} />
      <span>{connecting ? "连接中..." : buttonText}</span>
    </button>
  );
}

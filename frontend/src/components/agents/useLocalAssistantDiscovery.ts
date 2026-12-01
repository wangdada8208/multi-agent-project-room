import { useCallback, useEffect, useRef, useState } from "react";
import { fetchLocalAssistantDiscovery, type LocalAssistantDiscoveryReport } from "./localAssistantDiscovery";

/**
 * `/agents` 的本机安装扫描状态。首次自动检查永远走普通快速接口；
 * 人手动点“重新扫描本电脑”时才带 fresh=1。null 只表示“这次没有连上或响应不可信”，
 * 和“连接程序正常但一个助手都没装”的有效空报告严格分开。
 */
export function useLocalAssistantDiscovery() {
  const [report, setReport] = useState<LocalAssistantDiscoveryReport | null>(null);
  const [checking, setChecking] = useState(true);
  const [freshScanning, setFreshScanning] = useState(false);
  const [checked, setChecked] = useState(false);
  const [manualUnavailable, setManualUnavailable] = useState(false);
  const requestSerial = useRef(0);
  const mounted = useRef(false);

  const scan = useCallback((fresh: boolean, manual: boolean) => {
    const serial = ++requestSerial.current;
    setChecking(true);
    if (fresh) setFreshScanning(true);
    void fetchLocalAssistantDiscovery(undefined, { fresh }).then(
      (next) => {
        if (!mounted.current || serial !== requestSerial.current) return;
        if (next) {
          setReport(next);
          setManualUnavailable(false);
        } else {
          if (manual) {
            setReport(null);
            setManualUnavailable(true);
          }
        }
        setChecked(true);
        setChecking(false);
        if (fresh) setFreshScanning(false);
      },
      () => {
        if (!mounted.current || serial !== requestSerial.current) return;
        if (manual) setManualUnavailable(true);
        setChecked(true);
        setChecking(false);
        if (fresh) setFreshScanning(false);
      },
    );
  }, []);

  const refresh = useCallback(() => scan(true, true), [scan]);

  useEffect(() => {
    mounted.current = true;
    scan(false, false);
    return () => {
      mounted.current = false;
      requestSerial.current += 1;
    };
  }, [scan]);

  return {
    report,
    checking,
    freshScanning,
    checked,
    manualUnavailable,
    refresh,
  };
}

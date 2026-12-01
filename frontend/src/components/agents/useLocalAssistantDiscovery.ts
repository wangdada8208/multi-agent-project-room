import { useCallback, useEffect, useRef, useState } from "react";
import { fetchLocalAssistantDiscovery, type LocalAssistantDiscoveryReport } from "./localAssistantDiscovery";

export function useLocalAssistantDiscovery() {
  const [report, setReport] = useState<LocalAssistantDiscoveryReport | null>(null);
  const [checking, setChecking] = useState(true);
  const requestSerial = useRef(0);
  const mounted = useRef(false);

  const finish = useCallback((serial: number, next: LocalAssistantDiscoveryReport | null) => {
    if (!mounted.current || serial !== requestSerial.current) return;
    setReport(next);
    setChecking(false);
  }, []);

  const refresh = useCallback(() => {
    const serial = ++requestSerial.current;
    setChecking(true);
    void fetchLocalAssistantDiscovery().then(
      (next) => finish(serial, next),
      () => finish(serial, null),
    );
  }, [finish]);

  useEffect(() => {
    mounted.current = true;
    refresh();
    return () => {
      mounted.current = false;
      requestSerial.current += 1;
    };
  }, [refresh]);

  return { report, checking, refresh };
}

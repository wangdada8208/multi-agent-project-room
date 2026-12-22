import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop } from "lucide-react";
import { formatConnectionError, listMyHelpers, revokeHelper, type HelperDevice } from "../../lib/localHelper";

export type { HelperDevice };
import { Button } from "../ui/Button";

export const helpersKey = ["helper", "devices"];

/** 停用撤销窗口：点「立即停用」后 5 秒内可撤销，这期间还没真停。 */
export const DEVICE_STOP_UNDO_WINDOW_MS = 5_000;

/** 把上次使用时间说成人话（Signal 式安心列表）。 */
export function deviceLastUsedLabel(lastSeenAt: string | null | undefined, nowMs: number = Date.now()): string {
  if (!lastSeenAt) return "从未用过";
  const at = Date.parse(lastSeenAt);
  if (!Number.isFinite(at)) return "从未用过";
  const diffMs = nowMs - at;
  if (diffMs < 60_000) return "刚刚用过";
  if (diffMs < 3_600_000) return `${Math.max(1, Math.floor(diffMs / 60_000))} 分钟前用过`;
  if (diffMs < 86_400_000) return `${Math.max(1, Math.floor(diffMs / 3_600_000))} 小时前用过`;
  const date = new Date(at);
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日用过`;
}

export function pairedDeviceTitle(device: Pick<HelperDevice, "device_name" | "last_seen_at">, nowMs: number = Date.now()): string {
  return `${device.device_name} · ${deviceLastUsedLabel(device.last_seen_at, nowMs)}`;
}

interface PendingStop {
  id: string;
  name: string;
  deadline: number;
}

export function PairedDevices() {
  const [pendingStop, setPendingStop] = useState<PendingStop | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(5);
  const pendingRef = useRef<PendingStop | null>(null);
  pendingRef.current = pendingStop;
  const client = useQueryClient();
  const devices = useQuery({ queryKey: helpersKey, queryFn: listMyHelpers, retry: false });
  const revoke = useMutation({
    mutationFn: revokeHelper,
    onSuccess: async () => {
      setPendingStop(null);
      await client.invalidateQueries({ queryKey: ["helper"] });
    },
    onError: () => {
      setPendingStop(null);
    },
  });

  useEffect(() => {
    if (!pendingStop) return undefined;
    const { deadline } = pendingStop;
    const tick = () => setSecondsLeft(Math.max(0, Math.ceil((deadline - Date.now()) / 1000)));
    tick();
    const interval = window.setInterval(tick, 200);
    const timer = window.setTimeout(() => {
      const pending = pendingRef.current;
      if (pending) revoke.mutate(pending.id);
    }, Math.max(0, deadline - Date.now()));
    return () => {
      window.clearInterval(interval);
      window.clearTimeout(timer);
    };
    // revoke.mutate 身份稳定，只依赖待停设备本身。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingStop]);

  function beginStop(device: HelperDevice) {
    revoke.reset();
    setSecondsLeft(5);
    setPendingStop({ id: device.id, name: device.device_name, deadline: Date.now() + DEVICE_STOP_UNDO_WINDOW_MS });
  }

  function cancelStop() {
    setPendingStop(null);
    setSecondsLeft(5);
  }

  return <section id="paired-devices" className="wb-device-list">
    <h3><Laptop size={17} />已配对的电脑设备</h3>
    <p>停用后，这台电脑上的助手将不再接入房间。不是你配对的这台电脑？点「立即停用」马上停，5 秒内可以撤销。</p>
    {devices.isPending && <p className="wb-muted">正在读取设备…</p>}
    {devices.isSuccess && !devices.data.length && <p className="wb-muted">暂无已配对设备。</p>}
    {(devices.error || revoke.error) && <p className="wb-error" role="alert">{formatConnectionError(devices.error || revoke.error, "server", "设备操作失败，请重试。")}</p>}
    {devices.data?.map((device) => <article key={device.id} className="wb-seat pd-row">
      <div className="wb-seat__info"><strong>{pairedDeviceTitle(device)}</strong>
        <small>{device.platform} · {device.revoked ? "已停用" : deviceLastUsedLabel(device.last_seen_at)}</small>
      </div>
      {!device.revoked && (pendingStop?.id === device.id ? (
        <span className="wb-device-stop-undo" role="status">
          <span>马上停「{device.device_name}」，还剩 {secondsLeft} 秒。还没真停。</span>
          <Button variant="secondary" size="sm" onClick={cancelStop}>撤销停用</Button>
        </span>
      ) : (
        <Button variant="danger" size="sm" disabled={revoke.isPending || pendingStop !== null}
          aria-label={`解除配对 ${device.device_name}`} onClick={() => beginStop(device)}>
          不是你？立即停用
        </Button>
      ))}
    </article>)}
  </section>;
}

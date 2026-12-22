import { normalizePairingUrl } from "../../domain/shellPanelsAndPermissionsUx";
import { CopyButton } from "../CopyButton";
import "./PairingPhone.css";

export function PairingPhone({ url }: { url: string }) {
  const normalized = normalizePairingUrl(url);
  if (!normalized.valid) {
    return (
      <div className="wb-pairing-phone" role="status">
        <p>接入链接暂时不可用，请重新生成。</p>
      </div>
    );
  }
  return (
    <div className="wb-pairing-phone" data-pairing-host={normalized.host}>
      <p title={normalized.host}>{normalized.displayText}</p>
      <CopyButton text={normalized.url} label="复制接入链接" />
    </div>
  );
}

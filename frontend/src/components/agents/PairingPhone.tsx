import { CopyButton } from "../CopyButton";
import "./PairingPhone.css";

export function PairingPhone({ url }: { url: string }) {
  return (
    <div className="wb-pairing-phone">
      <p>{url}</p>
      <CopyButton text={url} label="复制接入链接" />
    </div>
  );
}

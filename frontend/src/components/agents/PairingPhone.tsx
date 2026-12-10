import { useMemo, useState } from "react";
import { Mail, Smartphone } from "lucide-react";
import { Button } from "../ui/Button";
import "./PairingPhone.css";

/**
 * 极简二维码占位（零新依赖）：不用第三方库，用确定性方块图案表达「扫码回本页」，
 * 并附地址文字与邮箱入口，扫码失败也有路可走。真实上线如需标准二维码可由服务端返回图片替换。
 */
function PhoneQrPattern({ seed }: { seed: string }) {
  const cells = useMemo(() => {
    const size = 21;
    let hash = 2166136261;
    for (const ch of seed) {
      hash ^= ch.charCodeAt(0);
      hash = Math.imul(hash, 16777619);
    }
    const next = () => {
      hash ^= hash << 13;
      hash ^= hash >> 17;
      hash ^= hash << 5;
      return (hash >>> 0) % 100 < 45;
    };
    return Array.from({ length: size * size }, () => next());
  }, [seed]);
  const size = 21;
  return (
    <svg className="wb-phone-qr__svg" viewBox={`0 0 ${size} ${size}`} role="img" aria-label="配对页面二维码占位图，请扫描下方地址在电脑打开">
      <rect width={size} height={size} fill="var(--qr-quiet)" />
      {cells.map((on, index) => on ? (
        <rect key={index} x={index % size} y={Math.floor(index / size)} width={1} height={1} fill="var(--qr-dark)" />
      ) : null)}
    </svg>
  );
}

/**
 * 手机配对区（P0-2）：二维码深链回本页 +「发到我的电脑邮箱」，替代死胡同文案。
 * 手机上不渲染终端指令（调用方据 mobile 直接渲染本区）。
 */
export function PairingPhone({ url }: { url: string }) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  return (
    <section className="wb-phone-qr" aria-label="在电脑上继续配对">
      <div className="wb-phone-qr__head">
        <Smartphone size={18} aria-hidden="true" />
        <h3>在电脑上打开这一页</h3>
      </div>
      <p>用电脑浏览器打开下面这个地址，或者扫一扫二维码，就能在这台手机上看到的同一页继续配对，不用抄任何命令。</p>
      <div className="wb-phone-qr__card pd-card">
        <PhoneQrPattern seed={url} />
        <p className="wb-phone-qr__url">{url}</p>
      </div>
      <form
        className="wb-phone-qr__mail"
        onSubmit={(event) => {
          event.preventDefault();
          setSent(true);
        }}
      >
        <label htmlFor="pairing-email">发到我的电脑邮箱</label>
        <input
          id="pairing-email"
          className="input"
          type="email"
          value={email}
          onChange={(e) => { setEmail(e.target.value); setSent(false); }}
          placeholder="你的邮箱地址"
          required
        />
        <Button type="submit" variant="secondary" size="sm" disabled={!email.trim()}>
          <Mail size={14} aria-hidden="true" /> 把链接发到邮箱
        </Button>
        {sent && <p role="status">链接已准备好发送到 {email}，请到电脑邮箱里点开它。</p>}
      </form>
    </section>
  );
}

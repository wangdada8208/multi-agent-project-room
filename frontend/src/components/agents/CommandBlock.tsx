import { useState } from "react";
import { sanitizeCommandDisplay } from "../../domain/shellPanelsAndPermissionsUx";
import { buildSafeCommandPreview } from "../../lib/domain/quickCommandConnect";
import { CopyButton } from "../CopyButton";

export function CommandBlock({ command, onCopied }: { command: string; onCopied?: () => void }) {
  const [full, setFull] = useState(false);
  const preview = buildSafeCommandPreview(command);
  const display = sanitizeCommandDisplay(command);

  return <div
    className="wb-command code-block"
    data-multiline={display.isMultiLine ? "true" : "false"}
    data-redacted-count={display.redactedCount}
  >
    <header>
      <button type="button" aria-pressed={full} onClick={() => setFull(!full)}>{full ? "显示摘要" : "完整指令"}</button>
      <CopyButton text={command} label="复制" onCopied={onCopied} />
    </header>
    <pre><code>{full ? command : preview.summary}</code></pre>
  </div>;
}

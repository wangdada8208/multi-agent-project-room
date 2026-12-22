import { useEffect, useRef, useState } from "react";
import {
  cleanCodeCopyPayload,
  resolveCopyFeedbackDurationMs,
} from "../../domain/streamingMarkdownAndComposerUx";

export function useCopyFeedback(rawText: string, rawSuccessDuration: number) {
  const text = cleanCodeCopyPayload(rawText);
  const successDuration = resolveCopyFeedbackDurationMs("copied", rawSuccessDuration);
  const [feedback, setFeedback] = useState<"copied" | "failed" | null>(null);
  const attempt = useRef(0);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => {
    attempt.current += 1;
    window.clearTimeout(timer.current);
  }, []);

  async function copy() {
    const current = ++attempt.current;
    let result: "copied" | "failed";
    try {
      await navigator.clipboard.writeText(text);
      result = "copied";
    } catch {
      result = "failed";
    }
    if (current !== attempt.current) return;
    window.clearTimeout(timer.current);
    setFeedback(result);
    timer.current = window.setTimeout(() => setFeedback(null), result === "copied" ? successDuration : 3000);
  }

  return { feedback, copy };
}

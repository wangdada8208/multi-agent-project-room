const identifier = /\b(?:[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|0x[a-f0-9]{40})\b/giu;

export function roomPanelText(value: unknown): string {
  if (typeof value !== "string") return "";
  const text = value.trim();
  if (/^[{[]/u.test(text)) {
    try {
      const parsed: unknown = JSON.parse(text);
      if (typeof parsed === "object") return "";
    } catch {
      // Text can begin with a bracket without being a machine payload.
    }
  }
  return text.replace(identifier, "〔编号已隐藏〕");
}

export function roomPersonLabel(value: unknown): string {
  const text = roomPanelText(value);
  return text === "〔编号已隐藏〕" ? "" : text;
}

import { hasInvisibleUnicodeControlText } from "./textBoundary.ts";

export interface OutboundFilterInput {
  content: string;
  approvedDays?: string[];
  sensitiveKeywords?: string[];
}

export type OutboundFilterResult =
  | { blocked: true; text: null }
  | { blocked: false; text: string };

const WEEKDAYS: Record<string, string> = {
  monday: "mon", tuesday: "tue", wednesday: "wed", thursday: "thu",
  friday: "fri", saturday: "sat", sunday: "sun",
  "周一": "mon", "周二": "tue", "周三": "wed", "周四": "thu", "周五": "fri", "周六": "sat", "周日": "sun",
};

export function filterOutbound(input: OutboundFilterInput): OutboundFilterResult {
  if (!validOutboundInput(input)) return { blocked: true, text: null };
  if (hasInvisibleUnicodeControlText(input.content, { allowJoiners: true })) {
    return { blocked: true, text: null };
  }
  const c=preclean(input);if(!c)return{blocked:true,text:null};input=c;
  if (input.approvedDays !== undefined) {
    const approvedSet = new Set(input.approvedDays.map((d) => d.trim().toLowerCase().slice(0, 3)));
    const contentLower = input.content.toLowerCase();
    for (const [word, code] of Object.entries(WEEKDAYS)) {
      if (contentLower.includes(word)) { if (!approvedSet.has(code)) { return { blocked: true, text: null }; } }
    }
  }
  let filtered = input.content;
  if (input.sensitiveKeywords) {
    for (const kw of input.sensitiveKeywords) {
      if (kw && kw.length > 1) {
        const escaped = kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        filtered = filtered.replace(new RegExp(escaped, "gi"), "[REDACTED]");
      }
    }
  }
  return { blocked: false, text: filtered };
}

function validOutboundInput(input: OutboundFilterInput): boolean {
  return Boolean(input && typeof input === "object" && typeof input.content === "string");
}

function preclean(input: OutboundFilterInput): OutboundFilterInput | null {
  const out: OutboundFilterInput = { ...input };
  if (input.approvedDays !== undefined) {
    const cleanApprovedDays = (Array.isArray(input.approvedDays) ? input.approvedDays : [])
      .filter((d): d is string => typeof d === "string")
      .map((d) => d.replace(/[\u200c\u200d]/g, ""));
    const nfkcContentLower = input.content.replace(/[\u200c\u200d]/g, "").normalize("NFKC").toLowerCase();
    const nfkcApprovedSet = new Set(cleanApprovedDays.map((d) => d.normalize("NFKC").trim().toLowerCase().slice(0, 3)));
    for (const [word, code] of Object.entries(WEEKDAYS)) {
      if (nfkcContentLower.includes(word) && !nfkcApprovedSet.has(code)) return null;
    }
    const strippedContentLower = input.content.replace(/[\u200c\u200d]/g, "").toLowerCase();
    const cleanApprovedSet = new Set(cleanApprovedDays.map((d) => d.trim().toLowerCase().slice(0, 3)));
    for (const [word, code] of Object.entries(WEEKDAYS)) {
      if (strippedContentLower.includes(word) && !cleanApprovedSet.has(code)) return null;
    }
    out.approvedDays = cleanApprovedDays;
  }
  if (input.sensitiveKeywords !== undefined) {
    const cleanKeywords = (Array.isArray(input.sensitiveKeywords) ? input.sensitiveKeywords : [])
      .filter((k): k is string => typeof k === "string")
      .map((k) => k.replace(/[\u200c\u200d]/g, ""));
    let content = input.content;
    for (const kw of cleanKeywords) {
      if (kw.length > 1) {
        const pat = [...kw].map((ch) => ch.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[\u200c\u200d]*");
        content = content.replace(new RegExp(pat, "gi"), "[REDACTED]");
      }
    }
    out.content = content;
    out.sensitiveKeywords = cleanKeywords;
  }
  return out;
}

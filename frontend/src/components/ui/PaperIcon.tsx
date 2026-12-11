import type { ReactNode } from "react";

const stroke = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.5,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

const paths = {
  mark: <><rect x="3" y="3" width="14" height="14" rx="4.5" {...stroke} strokeWidth={1.6} /><circle cx="10" cy="10" r="2.6" fill="currentColor" /></>,
  search: <><circle cx="9" cy="9" r="5.25" {...stroke} /><path d="M13 13l3.5 3.5" {...stroke} /></>,
  home: <path d="M3.5 8.6L10 3.5l6.5 5.1V16a.5.5 0 0 1-.5.5h-3.75v-4.5h-4.5v4.5H4a.5.5 0 0 1-.5-.5z" {...stroke} />,
  inbox: <><path d="M3.5 11.5l1.8-6.2a1 1 0 0 1 1-.8h7.4a1 1 0 0 1 1 .8l1.8 6.2V15a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 3.5 15z" {...stroke} /><path d="M3.5 11.5h3.75l.75 1.75h4l.75-1.75h3.75" {...stroke} /></>,
  assistant: <><rect x="3.5" y="5" width="13" height="10.5" rx="3.5" {...stroke} /><path d="M10 2.75V5" {...stroke} /><circle cx="7.6" cy="10.25" r=".9" fill="currentColor" /><circle cx="12.4" cy="10.25" r=".9" fill="currentColor" /></>,
  plus: <path d="M10 4.5v11M4.5 10h11" {...stroke} />,
  chev: <path d="M8 5.5L12.5 10 8 14.5" {...stroke} />,
  lock: <><rect x="4.5" y="8.75" width="11" height="8" rx="2.25" {...stroke} /><path d="M7 8.75V6.5a3 3 0 0 1 6 0v2.25" {...stroke} /></>,
  clip: <path d="M15.5 9.5l-5.8 5.8a3.6 3.6 0 0 1-5.1-5.1l6-6a2.4 2.4 0 0 1 3.4 3.4l-6 6a1.2 1.2 0 0 1-1.7-1.7l5.5-5.5" {...stroke} />,
  at: <><circle cx="10" cy="10" r="2.9" {...stroke} /><path d="M12.9 10v1.1a2.1 2.1 0 0 0 4.2 0V10a7.1 7.1 0 1 0-2.8 5.65" {...stroke} /></>,
  up: <path d="M10 15.5v-11M5.5 9L10 4.5 14.5 9" {...stroke} strokeWidth={1.8} />,
  more: <><circle cx="5" cy="10" r="1.2" fill="currentColor" /><circle cx="10" cy="10" r="1.2" fill="currentColor" /><circle cx="15" cy="10" r="1.2" fill="currentColor" /></>,
  list: <><path d="M8.5 6h8M8.5 10h8M8.5 14h8" {...stroke} /><path d="M3.5 6l1 1 1.75-2M3.5 10l1 1 1.75-2" {...stroke} /><circle cx="4.75" cy="14" r=".9" fill="currentColor" /></>,
  tick: <path d="M4.5 10.5l3.5 3.5 7.5-8" {...stroke} strokeWidth={2} />,
  sun: <><circle cx="10" cy="10" r="2.4" {...stroke} /><path d="M10 2.75v2M10 15.25v2M2.75 10h2M15.25 10h2M4.9 4.9l1.4 1.4M13.7 13.7l1.4 1.4M4.9 15.1l1.4-1.4M13.7 6.3l1.4-1.4" {...stroke} /></>,
  moon: <path d="M15.75 12.4A6.25 6.25 0 0 1 7.6 4.25a6.25 6.25 0 1 0 8.15 8.15z" {...stroke} />,
  close: <path d="M5.5 5.5l9 9M14.5 5.5l-9 9" {...stroke} />,
  invite: <><circle cx="8.5" cy="7" r="3" {...stroke} /><path d="M3 16.5c.6-2.9 2.8-4.5 5.5-4.5 1.2 0 2.3.3 3.2.9M15 11.5v5M12.5 14h5" {...stroke} /></>,
  back: <path d="M12 5.5L7.5 10l4.5 4.5" {...stroke} />,
  bell: <><path d="M5.5 13.5V9a4.5 4.5 0 0 1 9 0v4.5l1.25 1.5H4.25z" {...stroke} /><path d="M8.5 17h3" {...stroke} /></>,
  panel: <><rect x="3.5" y="4" width="13" height="12" rx="2.5" {...stroke} /><path d="M12 4v12" {...stroke} /></>,
  trash: <><path d="M4.5 6h11M8 6V4.5h4V6M6 6l.7 9.6a1 1 0 0 0 1 .9h4.6a1 1 0 0 0 1-.9L14 6" {...stroke} /></>,
  pencil: <path d="M12.75 4.75l2.5 2.5-7.5 7.5-3.25.75.75-3.25z" {...stroke} />,
  archive: <><rect x="3" y="4.5" width="14" height="3.5" rx="1" {...stroke} /><path d="M5 8v6.5a1.5 1.5 0 0 0 1.5 1.5h7A1.5 1.5 0 0 0 15 14.5V8M10 10.5V14M8 12h4" {...stroke} /></>,
} satisfies Record<string, ReactNode>;

export type PaperIconName = keyof typeof paths;

export function PaperIcon({ name, size = 16, className }: { name: PaperIconName; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" className={className} aria-hidden="true" focusable="false">
      {paths[name]}
    </svg>
  );
}

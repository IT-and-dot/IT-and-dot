import type { ReactNode } from "react";

const paths = {
  documents: <><rect x="4" y="6" width="12" height="14" rx="2" /><path d="M8 6V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-2M7 11h6m-6 4h6" /></>,
  analysis: <><circle cx="10.5" cy="10.5" r="5.5" /><path d="m15 15 5 5M8 10.5h5m-2.5-2.5v5" /></>,
  results: <><rect x="4" y="4" width="16" height="16" rx="3" /><path d="m8 13 3 3 5-6M8 8h4" /></>,
  upload: <><path d="M7 17H6a4 4 0 0 1-.65-7.95 6.85 6.85 0 0 1 13.3 0A4 4 0 0 1 18 17h-1" /><path d="M12 20v-8m-3.25 3.25L12 12l3.25 3.25" /></>,
  file: <path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9Zm0 0v6h6M8 13h8m-8 4h8" />,
  download: <path d="M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4" />,
  check: <><circle cx="12" cy="12" r="8" /><path d="m8.5 12 2.4 2.4 4.7-5" /></>,
  clock: <><circle cx="12" cy="12" r="8" /><path d="M12 8v4l2.5 1.5" /></>,
  warning: <><path d="M10.3 5a2 2 0 0 1 3.4 0l6.3 11a2 2 0 0 1-1.7 3H5.7A2 2 0 0 1 4 16ZM12 9v3" /><path d="M12 15h.01" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  arrow: <path d="M5 12h14m-5-5 5 5-5 5" />,
  chevron: <path d="m9 6 6 6-6 6" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof paths;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}

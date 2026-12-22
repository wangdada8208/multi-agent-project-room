export interface TextShimmerProps {
  text: string;
  active: boolean;
  className?: string;
}

export function TextShimmer({ text, active, className = "" }: TextShimmerProps) {
  const extra = className ? ` ${className}` : "";
  if (!active) return <span className={`pd-shimmer pd-shimmer--idle${extra}`}>{text}</span>;
  return (
    <span className={`pd-shimmer t-shimmer${extra}`} data-shimmer="active">
      {text}
    </span>
  );
}

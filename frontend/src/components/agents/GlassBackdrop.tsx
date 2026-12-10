// 140D 退役空玻璃背景。D4 摘除剩余用法后由 140Z 删除。
export function AgentGlassBackdrop({ className = "" }: { className?: string }) {
  return <div className={`agent-glass-backdrop ${className}`} aria-hidden="true" />;
}

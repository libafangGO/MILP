import type { LucideIcon } from "lucide-react";
import { AlertTriangle, CloudSun, LoaderCircle, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

export function Panel({ title, aside, className = "", children }: { title: string; aside?: ReactNode; className?: string; children: ReactNode }) {
  return <section className={`panel visual-block ${className}`}><header className="panel-head"><h2>{title}</h2>{aside}</header>{children}</section>;
}

export function KpiStrip({ items }: { items: Array<{ label: string; value?: string; unit?: string; meta?: string; icon?: LucideIcon; tone?: string }> }) {
  const groups = [items.slice(0, 3), items.slice(3, 6)].filter((group) => group.length > 0);
  return <div className="kpi-ribbons">{groups.map((group, index) => <div className="kpi-ribbon" key={index}>{group.map((item) => { const Icon = item.icon; return <div className="kpi-item" key={item.label}>{Icon && <Icon size={19} />}<span className="kpi-label">{item.label}</span><strong className={item.tone || ""}>{item.value}{item.unit && <small className="kpi-unit">{item.unit}</small>}</strong>{item.meta && <small>{item.meta}</small>}</div>; })}</div>)}</div>;
}

export function MetricList({ items }: { items: Array<{ label: string; value: string; tone?: string }> }) {
  return <dl className="metric-list">{items.map((item) => <div key={item.label}><dt>{item.label}</dt><dd className={item.tone || ""}>{item.value}</dd></div>)}</dl>;
}

export function LoadingState() {
  return <div className="center-state"><LoaderCircle className="spin" size={30} /><strong>正在连接园区数据</strong><span>读取仿真时钟与运行结果</span></div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return <div className="center-state error-state"><AlertTriangle size={31} /><strong>数据暂时不可用</strong><span>{message}</span><button className="command-button" onClick={onRetry}><RefreshCw size={16} />重新加载</button></div>;
}

export function Weather({ condition, temperature }: { condition: string; temperature: number }) {
  return <span className="weather"><CloudSun size={17} />{condition} {temperature.toFixed(1)}°C</span>;
}

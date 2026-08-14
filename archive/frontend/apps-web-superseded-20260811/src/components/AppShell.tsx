import { Maximize2, RefreshCw, SunMedium } from "lucide-react";
import type { ReactNode } from "react";

import type { DashboardData } from "@/api/types";
import { Weather } from "./DashboardUi";
import { hashForScreen, type ScreenId } from "@/app/routes";

const nav: Array<{ id: ScreenId; label: string }> = [
  { id: "overview", label: "概览" },
  { id: "coordination", label: "能源" },
  { id: "strategy", label: "策略" },
];

export function AppShell({ screen, data, refreshing, onRefresh, children }: { screen: ScreenId; data: DashboardData; refreshing: boolean; onRefresh: () => void; children: ReactNode }) {
  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void document.documentElement.requestFullscreen();
  };
  return <div className="app-shell isolar-canvas">
    <header className="topbar"><div className="brand-mark"><SunMedium size={23} /><span>ENERGY AI</span></div><div className="title-glow"><div className="park-title title-plate"><strong>{data.configuration.park.name}</strong></div></div><div className="top-status"><Weather condition={data.display.weather.condition} temperature={data.display.weather.temperature_c} /><span className="sim-time">{data.clock.now.slice(0, 16).replace("T", " ")}</span><span className="status-dot">系统正常</span><button className="icon-button" onClick={toggleFullscreen} title="全屏显示"><Maximize2 size={17} /></button><button className="icon-button" onClick={onRefresh} disabled={refreshing} title="刷新数据"><RefreshCw size={17} className={refreshing ? "spin" : ""} /></button></div></header>
    <main>{children}</main>
    <nav className="bottom-capsule">{nav.map(({ id, label }) => <a key={id} href={hashForScreen(id)} className={screen === id ? "active" : ""}>{label}</a>)}</nav>
  </div>;
}

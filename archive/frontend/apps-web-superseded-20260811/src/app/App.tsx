import { useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { ErrorState, LoadingState } from "@/components/DashboardUi";
import { CoordinationPage } from "@/features/coordination/CoordinationPage";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { StrategyPage } from "@/features/strategy/StrategyPage";
import { useDashboard } from "@/hooks/useDashboard";
import { readPageFromHash, type ScreenId } from "./routes";

export function App() {
  const [screen, setScreen] = useState<ScreenId>(() => readPageFromHash(window.location.hash));
  const { data, error, loading, refresh } = useDashboard();

  useEffect(() => {
    if (!window.location.hash) window.location.hash = "#/overview";
    const update = () => setScreen(readPageFromHash(window.location.hash));
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  if (!data && loading) return <LoadingState />;
  if (!data || error) return <ErrorState message={error || "数据为空"} onRetry={refresh} />;
  return <AppShell screen={screen} data={data} refreshing={loading} onRefresh={refresh}>
    {screen === "overview" && <OverviewPage data={data} />}
    {screen === "coordination" && <CoordinationPage data={data} />}
    {screen === "strategy" && <StrategyPage data={data} />}
  </AppShell>;
}

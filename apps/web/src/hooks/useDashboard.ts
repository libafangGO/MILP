import { useCallback, useEffect, useState } from "react";

import { loadDashboard, loadDashboardStatistics } from "../api/client";
import type { DashboardData } from "../api/types";

export const DASHBOARD_REFRESH_INTERVAL_MS = 5_000;

export function useDashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async (showLoading = true, loadStatistics = true) => {
    if (showLoading) setLoading(true);
    setError(null);
    try {
      const dashboard = await loadDashboard();
      setData((current) => {
        if (!current || current.park.id !== dashboard.park.id) return dashboard;
        return {
          ...dashboard,
          energyStatistics: current.energyStatistics,
          energyStatisticsHistory: current.energyStatisticsHistory
        };
      });
      if (loadStatistics) {
        void loadDashboardStatistics(dashboard.park.id, dashboard.clock.now.slice(0, 10))
          .then((statistics) => {
            setData((current) => current ? { ...current, ...statistics } : current);
          })
          .catch(() => undefined);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "大屏数据加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(
      () => void refresh(false, false),
      DASHBOARD_REFRESH_INTERVAL_MS
    );
    return () => window.clearInterval(timer);
  }, [refresh]);
  return { data, error, loading, refresh };
}

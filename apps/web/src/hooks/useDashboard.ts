import { useCallback, useEffect, useState } from "react";

import { loadDashboard } from "../api/client";
import type { DashboardData } from "../api/types";

export function useDashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await loadDashboard());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "大屏数据加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => void refresh(), [refresh]);
  return { data, error, loading, refresh };
}

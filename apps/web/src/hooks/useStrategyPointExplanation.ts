import { useEffect, useRef, useState } from "react";
import { loadStrategyPointExplanation } from "../api/client";
import type { StrategyPointExplanation } from "../api/types";

interface ExplanationState {
  data: StrategyPointExplanation | null;
  loading: boolean;
  error: string | null;
}

export function strategySlotOf(index: number): string | null {
  if (!Number.isInteger(index) || index < 0 || index >= 96) return null;
  const hour = Math.floor(index / 4);
  const minute = (index % 4) * 15;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

export function useStrategyPointExplanation(
  parkId: string,
  day: string,
  planId: string | null,
  intervalIndex: number
): ExplanationState & { retry: () => void } {
  const cache = useRef(new Map<string, StrategyPointExplanation>());
  const [state, setState] = useState<ExplanationState>({ data: null, loading: false, error: null });
  const [retryToken, setRetryToken] = useState(0);
  const slot = strategySlotOf(intervalIndex);
  const cacheKey = planId && slot ? `${planId}|${day}|${slot}` : null;

  useEffect(() => {
    if (!planId || !slot || !cacheKey) {
      setState({ data: null, loading: false, error: null });
      return;
    }
    const cached = cache.current.get(cacheKey);
    if (cached) {
      setState({ data: cached, loading: false, error: null });
      return;
    }

    let cancelled = false;
    setState({ data: null, loading: true, error: null });
    loadStrategyPointExplanation(parkId, day, slot, planId)
      .then((data) => {
        if (cancelled) return;
        cache.current.set(cacheKey, data);
        setState({ data, loading: false, error: null });
      })
      .catch((reason: unknown) => {
        if (cancelled) return;
        setState({
          data: null,
          loading: false,
          error: reason instanceof Error ? reason.message : "时点解释加载失败"
        });
      });

    return () => {
      cancelled = true;
    };
  }, [cacheKey, day, intervalIndex, parkId, planId, retryToken, slot]);

  return { ...state, retry: () => setRetryToken((value) => value + 1) };
}

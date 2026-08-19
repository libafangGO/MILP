import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import { loadEnergyDayView } from "../api/client";
import type { EnergyDayView } from "../api/types";

export const ENERGY_DAY_REFRESH_MS = 15 * 60 * 1000;

export interface EnergyDaySelection {
  day: string;
  selectedSlotStart: string | null;
  hasManualSelection: boolean;
}

export type EnergyDaySelectionAction =
  | { type: "select-day"; day: string }
  | { type: "select-slot"; slot: string }
  | { type: "refresh-default"; slot: string };

export function initialEnergyDaySelection(day: string): EnergyDaySelection {
  return { day, selectedSlotStart: null, hasManualSelection: false };
}

export function reduceEnergyDaySelection(
  state: EnergyDaySelection,
  action: EnergyDaySelectionAction
): EnergyDaySelection {
  if (action.type === "select-day") {
    return { day: action.day, selectedSlotStart: null, hasManualSelection: false };
  }
  if (action.type === "select-slot") {
    return { ...state, selectedSlotStart: action.slot, hasManualSelection: true };
  }
  return state.hasManualSelection
    ? state
    : { ...state, selectedSlotStart: action.slot };
}

export function shouldAutoRefreshEnergyDayView(
  selection: EnergyDaySelection,
  today: string
): boolean {
  return selection.day === today && !selection.hasManualSelection;
}

export function slotFromIso(iso: string): string {
  return iso.slice(11, 16);
}

export function useEnergyDayView(parkId: string, today: string) {
  const [selection, dispatch] = useReducer(
    reduceEnergyDaySelection,
    today,
    initialEnergyDaySelection
  );
  const [data, setData] = useState<EnergyDayView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const requestedSlot = useMemo(
    () => selection.hasManualSelection ? selection.selectedSlotStart : null,
    [selection.hasManualSelection, selection.selectedSlotStart]
  );

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const view = await loadEnergyDayView(parkId, selection.day, requestedSlot);
      setData(view);
      if (!selection.hasManualSelection) {
        dispatch({ type: "refresh-default", slot: slotFromIso(view.selected_slot_start) });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "能源日视图请求失败");
    } finally {
      setLoading(false);
    }
  }, [parkId, requestedSlot, selection.day, selection.hasManualSelection]);

  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setError(null);
    loadEnergyDayView(parkId, selection.day, requestedSlot)
      .then((view) => {
        if (ignore) return;
        setData(view);
        if (!selection.hasManualSelection) {
          dispatch({ type: "refresh-default", slot: slotFromIso(view.selected_slot_start) });
        }
      })
      .catch((err) => {
        if (ignore) return;
        setError(err instanceof Error ? err.message : "能源日视图请求失败");
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [parkId, requestedSlot, selection.day, selection.hasManualSelection]);

  useEffect(() => {
    if (!shouldAutoRefreshEnergyDayView(selection, today)) return undefined;
    const timer = window.setInterval(() => {
      void refresh();
    }, ENERGY_DAY_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [refresh, selection, today]);

  return {
    data,
    error,
    loading,
    selection,
    refresh,
    selectDay: (day: string) => dispatch({ type: "select-day", day }),
    selectSlot: (slot: string) => dispatch({ type: "select-slot", slot })
  };
}

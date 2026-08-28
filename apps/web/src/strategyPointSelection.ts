export type SelectionMode = "AUTO" | "MANUAL";

export interface SelectionState {
  mode: SelectionMode;
  intervalIndex: number;
  contextKey: string;
}

export type SelectionAction =
  | { type: "CLOCK_REFRESH"; suggestedIndex: number }
  | { type: "POINT_CLICKED"; intervalIndex: number }
  | { type: "CONTEXT_CHANGED"; contextKey: string; initialIndex: number };

export function selectableIntervalIndex(index: number): number | null {
  return Number.isInteger(index) && index >= 0 && index < 96 ? index : null;
}

export function reduceSelection(state: SelectionState, action: SelectionAction): SelectionState {
  if (action.type === "CONTEXT_CHANGED") {
    const intervalIndex = selectableIntervalIndex(action.initialIndex) ?? 0;
    return { mode: "AUTO", intervalIndex, contextKey: action.contextKey };
  }

  if (action.type === "CLOCK_REFRESH") {
    if (state.mode === "MANUAL") return state;
    const intervalIndex = selectableIntervalIndex(action.suggestedIndex);
    return intervalIndex === null ? state : { ...state, intervalIndex };
  }

  const intervalIndex = selectableIntervalIndex(action.intervalIndex);
  return intervalIndex === null ? state : { ...state, mode: "MANUAL", intervalIndex };
}

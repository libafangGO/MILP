export type ScreenId = "overview" | "coordination" | "strategy";

const SCREEN_BY_HASH: Record<string, ScreenId> = {
  "#/overview": "overview",
  "#/coordination": "coordination",
  "#/strategy": "strategy",
};

export function readPageFromHash(hash: string): ScreenId {
  return SCREEN_BY_HASH[hash] ?? "overview";
}

export function hashForScreen(screen: ScreenId): string {
  return `#/${screen}`;
}

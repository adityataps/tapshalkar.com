import type { BrowserState } from "./agent.ts";
import { clearBrowserState, emptyState, mergeBrowserStates, restoreState, STORAGE_KEY } from "./storage.ts";

let snapshot: BrowserState | null = null;
let persistent = true;
const listeners = new Set<() => void>();

export function getSnapshot(): BrowserState | null {
  if (typeof window === "undefined") return null;
  if (!snapshot) {
    try { snapshot = restoreState(window.localStorage.getItem(STORAGE_KEY)); }
    catch { snapshot = emptyState(); persistent = false; }
  }
  return snapshot;
}

export const getServerSnapshot = () => null;
export const canPersist = () => persistent;

export function updateBrowser(update: (state: BrowserState) => BrowserState) {
  let current = getSnapshot();
  if (!current) return;
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored) current = mergeBrowserStates(current, restoreState(stored));
  } catch { persistent = false; }
  snapshot = update(current);
  try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(snapshot)); persistent = true; }
  catch { persistent = false; }
  for (const listener of listeners) listener();
}

export function subscribe(listener: () => void) {
  listeners.add(listener);
  const receive = (event: StorageEvent) => {
    if (event.key !== STORAGE_KEY && event.key !== null) return;
    const current = getSnapshot();
    const incoming = event.newValue === null && current ? clearBrowserState(current) : restoreState(event.newValue);
    snapshot = current ? mergeBrowserStates(current, incoming) : incoming;
    // Repair stale storage too, so a reload cannot resurrect the discarded state.
    const serialized = JSON.stringify(snapshot);
    if (serialized !== event.newValue) {
      try { window.localStorage.setItem(STORAGE_KEY, serialized); persistent = true; }
      catch { persistent = false; }
    }
    for (const notify of listeners) notify();
  };
  window.addEventListener("storage", receive);
  return () => { listeners.delete(listener); window.removeEventListener("storage", receive); };
}

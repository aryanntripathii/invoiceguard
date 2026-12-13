const listeners = new Set();

const state = {
  me: null,
  invoices: [],
  count: 0,
  stats: { counts: {}, total: 0, approved_total: {} },
  filter: "",
  q: "",
  sort: "created_at",
  order: "desc",
  selectedId: null,
  loading: false,
  error: null,
  onboarding: false,
  uploadQueue: [],
  theme: "light",
  refreshToken: 0,
  drawerOpen: false,
};

export function getState() {
  return state;
}

export function setState(patch) {
  Object.assign(state, patch);
  listeners.forEach((fn) => fn(state));
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

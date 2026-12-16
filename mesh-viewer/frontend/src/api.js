const base = "";

export async function fetchModels() {
  const res = await fetch(`${base}/api/models`);
  if (!res.ok) throw new Error(`Failed to list models (${res.status})`);
  return res.json();
}

async function getJson(url) {
  const res = await fetch(url);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchManifest(modelId) {
  return getJson(`${base}/api/models/${modelId}/manifest`);
}

export async function fetchCustom(modelId, ratio, aggressive) {
  const q = `ratio=${ratio}&aggressive=${aggressive ? "true" : "false"}`;
  return getJson(`${base}/api/models/${modelId}/custom?${q}`);
}

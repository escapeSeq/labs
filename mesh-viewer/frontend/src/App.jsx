import { useCallback, useEffect, useMemo, useState } from "react";
import Viewer from "./Viewer.jsx";
import { fetchCustom, fetchManifest, fetchModels } from "./api.js";

function formatBytes(n) {
  if (!n) return "-";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

export default function App() {
  const [models, setModels] = useState([]);
  const [selected, setSelected] = useState(null);
  const [manifest, setManifest] = useState(null);
  const [loadingManifest, setLoadingManifest] = useState(false);
  const [error, setError] = useState(null);
  const [forcedLevel, setForcedLevel] = useState(null); // null = automatic
  const [status, setStatus] = useState({ activeLevel: 0, distance: 0 });
  const [wireframe, setWireframe] = useState(false);
  const [showTextures, setShowTextures] = useState(true);

  // Custom triangle-reduction state.
  const [targetTris, setTargetTris] = useState(100000);
  const [aggressive, setAggressive] = useState(false);
  const [customBusy, setCustomBusy] = useState(false);
  const [custom, setCustom] = useState(null); // { ratio, triangles, bytes, url, download_url }
  const [viewingCustom, setViewingCustom] = useState(false);

  useEffect(() => {
    fetchModels()
      .then(setModels)
      .catch((e) => setError(e.message));
  }, []);

  const selectModel = useCallback((model) => {
    setSelected(model.id);
    setManifest(null);
    setError(null);
    setForcedLevel(null);
    setCustom(null);
    setViewingCustom(false);
    setLoadingManifest(true);
    fetchManifest(model.id)
      .then((m) => {
        setManifest(m);
        const full = m.lods?.[0]?.triangles || 0;
        if (full) setTargetTris(Math.max(100, Math.round(full / 4)));
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoadingManifest(false));
  }, []);

  const onStatus = useCallback((s) => {
    if (s.error) setError(s.error);
    else setStatus(s);
  }, []);

  const fullTris = manifest?.lods?.[0]?.triangles || 0;

  const generateCustom = useCallback(() => {
    if (!selected || !fullTris) return;
    const ratio = Math.min(1, Math.max(0.00001, targetTris / fullTris));
    setCustomBusy(true);
    setError(null);
    fetchCustom(selected, ratio, aggressive)
      .then((c) => {
        setCustom({ ...c, requested: targetTris });
        setViewingCustom(true);
      })
      .catch((e) => setError(e.message))
      .finally(() => setCustomBusy(false));
  }, [selected, targetTris, fullTris, aggressive]);

  // The viewer shows either the full LOD set or, when requested, a single
  // custom-simplified mesh (reusing the same THREE.LOD machinery).
  const viewerManifest = useMemo(() => {
    if (viewingCustom && custom && manifest) {
      return {
        id: manifest.id,
        name: manifest.name,
        lods: [
          {
            level: 0,
            ratio: custom.ratio,
            distance: 0,
            triangles: custom.triangles,
            bytes: custom.bytes,
            url: custom.url,
          },
        ],
      };
    }
    return manifest;
  }, [viewingCustom, custom, manifest]);

  const activeLod = viewerManifest?.lods?.find(
    (l) => l.level === (viewingCustom ? 0 : status.activeLevel)
  );

  return (
    <div className="app">
      <aside className="sidebar">
        <header>
          <h1>Mesh Viewer</h1>
          <p className="subtitle">LOD streaming via gltfpack</p>
        </header>

        <section>
          <h2>Models</h2>
          <ul className="model-list">
            {models.map((m) => (
              <li key={m.id}>
                <button
                  className={selected === m.id ? "model active" : "model"}
                  onClick={() => selectModel(m)}
                >
                  <span className="model-name">{m.name}</span>
                  <span className="model-meta">
                    {m.format.toUpperCase()} · {formatBytes(m.bytes)}
                  </span>
                </button>
              </li>
            ))}
            {models.length === 0 && !error && <li className="muted">Scanning…</li>}
          </ul>
        </section>

        {loadingManifest && (
          <p className="muted">Generating LOD levels… (first time can take a moment)</p>
        )}

        {error && <div className="error">{error}</div>}

        {manifest && (
          <section>
            <h2>Detail levels</h2>
            <div className="lod-controls">
              <button
                className={!viewingCustom && forcedLevel === null ? "chip active" : "chip"}
                onClick={() => {
                  setViewingCustom(false);
                  setForcedLevel(null);
                }}
              >
                Auto
              </button>
              {manifest.lods.map((l) => (
                <button
                  key={l.level}
                  className={
                    !viewingCustom && forcedLevel === l.level ? "chip active" : "chip"
                  }
                  onClick={() => {
                    setViewingCustom(false);
                    setForcedLevel(l.level);
                  }}
                  title={`${l.triangles.toLocaleString()} triangles`}
                >
                  LOD {l.level}
                </button>
              ))}
            </div>

            <table className="lod-table">
              <thead>
                <tr>
                  <th>Lvl</th>
                  <th>Ratio</th>
                  <th>Triangles</th>
                  <th>Size</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {manifest.lods.map((l) => (
                  <tr
                    key={l.level}
                    className={
                      !viewingCustom && status.activeLevel === l.level ? "row-active" : ""
                    }
                  >
                    <td>{l.level}</td>
                    <td>{Math.round(l.ratio * 100)}%</td>
                    <td>{l.triangles.toLocaleString()}</td>
                    <td>{formatBytes(l.bytes)}</td>
                    <td>
                      <a
                        className="dl"
                        href={`${l.url}?download=true`}
                        title="Download this LOD as .glb"
                      >
                        ↓
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="hint">Zoom out to drop detail, zoom in to restore it.</p>
          </section>
        )}

        {manifest && (
          <section>
            <h2>Display</h2>
            <label className="reduce-check">
              <input
                type="checkbox"
                checked={wireframe}
                onChange={(e) => setWireframe(e.target.checked)}
              />
              Wireframe
            </label>
            <label className="reduce-check">
              <input
                type="checkbox"
                checked={showTextures}
                onChange={(e) => setShowTextures(e.target.checked)}
              />
              Show textures
            </label>
          </section>
        )}

        {manifest && (
          <section>
            <h2>Reduce triangles</h2>
            <div className="reduce">
              <div className="reduce-row">
                <span>Target</span>
                <input
                  className="tri-input"
                  type="number"
                  min="100"
                  max={fullTris || undefined}
                  step="1000"
                  value={targetTris}
                  onChange={(e) =>
                    setTargetTris(
                      Math.max(100, Math.min(fullTris || 1e12, Number(e.target.value) || 0))
                    )
                  }
                />
                <span className="reduce-unit">tris</span>
              </div>
              <input
                type="range"
                min="100"
                max={fullTris || 100}
                step="100"
                value={Math.min(targetTris, fullTris || targetTris)}
                onChange={(e) => setTargetTris(Number(e.target.value))}
              />
              <p className="hint" style={{ margin: 0 }}>
                Full model: {fullTris.toLocaleString()} tris
                {fullTris > 0 && ` · ~${Math.round((targetTris / fullTris) * 100)}%`}
              </p>
              <label className="reduce-check">
                <input
                  type="checkbox"
                  checked={aggressive}
                  onChange={(e) => setAggressive(e.target.checked)}
                />
                Aggressive (needed for low targets; ignores seams)
              </label>
              <button
                className="btn"
                onClick={generateCustom}
                disabled={customBusy}
              >
                {customBusy ? "Reducing…" : "Reduce & preview"}
              </button>
            </div>

            {custom && (
              <div className="custom-result">
                <div className="custom-stats">
                  <span>{custom.triangles.toLocaleString()} tris</span>
                  <span>asked {custom.requested?.toLocaleString()}</span>
                  <span>{formatBytes(custom.bytes)}</span>
                </div>
                {!aggressive && custom.triangles > custom.requested * 1.5 && (
                  <p className="warn">
                    Couldn't reach the target — border-locked mode preserves
                    seams. Tick <b>Aggressive</b> and regenerate to get close to{" "}
                    {custom.requested.toLocaleString()}.
                  </p>
                )}
                <div className="custom-actions">
                  <button
                    className={viewingCustom ? "chip active" : "chip"}
                    onClick={() => setViewingCustom((v) => !v)}
                  >
                    {viewingCustom ? "Previewing" : "Preview"}
                  </button>
                  <a className="btn-link" href={custom.download_url}>
                    Download .glb
                  </a>
                </div>
              </div>
            )}
          </section>
        )}
      </aside>

      <main className="stage">
        {viewerManifest ? (
          <Viewer
            manifest={viewerManifest}
            forcedLevel={viewingCustom ? 0 : forcedLevel}
            onStatus={onStatus}
            wireframe={wireframe}
            showTextures={showTextures}
          />
        ) : (
          <div className="placeholder">
            {selected ? "" : "Select a model to start"}
          </div>
        )}

        {viewerManifest && (
          <div className="hud">
            <div>
              <span className="hud-label">View</span>{" "}
              {viewingCustom
                ? "Custom"
                : `LOD ${status.activeLevel}${forcedLevel !== null ? " (forced)" : ""}`}
            </div>
            {activeLod && (
              <div>
                <span className="hud-label">Tris</span>{" "}
                {activeLod.triangles.toLocaleString()}
              </div>
            )}
            <div>
              <span className="hud-label">Dist</span> {status.distance.toFixed(1)}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

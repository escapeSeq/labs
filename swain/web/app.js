const canvas = document.getElementById("view");
const ctx = canvas.getContext("2d");
const metricsEl = document.getElementById("metrics");
const clockEl = document.getElementById("clock");
const nSlider = document.getElementById("nSlider");
const nLabel = document.getElementById("nLabel");
const areaSlider = document.getElementById("areaSlider");
const areaLabel = document.getElementById("areaLabel");
const tgtSlider = document.getElementById("tgtSlider");
const tgtLabel = document.getElementById("tgtLabel");
const obsSlider = document.getElementById("obsSlider");
const obsLabel = document.getElementById("obsLabel");
const radSlider = document.getElementById("radSlider");
const radLabel = document.getElementById("radLabel");
const pauseBtn = document.getElementById("pause");
const pausedBanner = document.getElementById("pausedBanner");
const inspectBox = document.getElementById("inspect");
const inspectDl = document.getElementById("inspectDl");
const inspectIdEl = document.getElementById("inspectId");

let state = null;
let selectedId = null;
let inspect = null;
let pendingN = null;
let pendingScenario = null;
let pendingWorld = null;
const view = { zoom: 1, cx: null, cy: null, panned: false };
let lastWorldSide = null;
let drag = null;
let justPanned = false;

function resize() {
  canvas.width = canvas.clientWidth * devicePixelRatio;
  canvas.height = canvas.clientHeight * devicePixelRatio;
}
window.addEventListener("resize", resize);
resize();

nSlider.addEventListener("input", () => {
  pendingN = Number(nSlider.value);
  nLabel.textContent = nSlider.value;
});

document.getElementById("scenario").addEventListener("change", () => {
  pendingScenario = document.getElementById("scenario").value;
});

document.getElementById("applyN").onclick = async () => {
  pendingN = Number(nSlider.value);
  await fetch("/resize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ n: pendingN }),
  });
};

function areaCaption(area) {
  const side = Math.sqrt(area);
  return `${area} m² · ${side.toFixed(1)}×${side.toFixed(1)} m`;
}

function markWorldPending() {
  pendingWorld = {
    n_targets: Number(tgtSlider.value),
    n_obstacles: Number(obsSlider.value),
    target_radius_m: Number(radSlider.value),
    area_m2: Number(areaSlider.value),
  };
  tgtLabel.textContent = String(pendingWorld.n_targets);
  obsLabel.textContent = String(pendingWorld.n_obstacles);
  radLabel.textContent = `${pendingWorld.target_radius_m} m`;
  areaLabel.textContent = areaCaption(pendingWorld.area_m2);
}

async function applyWorld() {
  markWorldPending();
  await fetch("/world", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(pendingWorld),
  });
}

areaSlider.addEventListener("input", markWorldPending);
tgtSlider.addEventListener("input", markWorldPending);
obsSlider.addEventListener("input", markWorldPending);
radSlider.addEventListener("input", markWorldPending);
areaSlider.addEventListener("change", applyWorld);
tgtSlider.addEventListener("change", applyWorld);
obsSlider.addEventListener("change", applyWorld);
radSlider.addEventListener("change", applyWorld);
document.getElementById("applyWorld").onclick = applyWorld;

function worldFromState(s) {
  const w = s.world || {};
  const area = w.area_m2 != null
    ? Math.round(w.area_m2)
    : (w.size ? Math.round(w.size[0] * w.size[1]) : 400);
  return {
    n_targets: w.n_targets ?? (w.targets ? w.targets.length : 4),
    n_obstacles: w.n_obstacles ?? (w.obstacles ? w.obstacles.length : 24),
    target_radius_m: w.target_radius_m ?? 1,
    area_m2: area,
  };
}

function worldMatches(a, b) {
  return a.n_targets === b.n_targets
    && a.n_obstacles === b.n_obstacles
    && a.target_radius_m === b.target_radius_m
    && a.area_m2 === b.area_m2;
}

function syncWorldSliders(s) {
  const live = worldFromState(s);
  if (pendingWorld == null || worldMatches(pendingWorld, live)) {
    pendingWorld = null;
    tgtSlider.value = live.n_targets;
    obsSlider.value = live.n_obstacles;
    radSlider.value = live.target_radius_m;
    areaSlider.value = live.area_m2;
    tgtLabel.textContent = String(live.n_targets);
    obsLabel.textContent = String(live.n_obstacles);
    radLabel.textContent = `${live.target_radius_m} m`;
    areaLabel.textContent = areaCaption(live.area_m2);
  }
}

async function postMission(path, body) {
  const opts = { method: "POST", headers: { "Content-Type": "application/json" } };
  if (body) opts.body = JSON.stringify(body);
  const r = await fetch(path, opts);
  if (r.ok) state = await r.json();
}

document.getElementById("missionStart").onclick = () =>
  postMission("/mission/start", { kind: document.getElementById("missionKind").value });
document.getElementById("missionSuspend").onclick = () => postMission("/mission/suspend");
document.getElementById("missionResume").onclick = () => postMission("/mission/resume");
document.getElementById("missionAbort").onclick = () => postMission("/mission/abort");

async function togglePause() {
  const r = await fetch("/pause", { method: "POST" });
  const j = await r.json();
  syncPause(j.paused);
}

pauseBtn.onclick = togglePause;
window.addEventListener("keydown", (ev) => {
  if (ev.code === "Space" && ev.target === document.body) {
    ev.preventDefault();
    togglePause();
  }
});

function syncPause(paused) {
  pauseBtn.textContent = paused ? "Resume" : "Pause";
  pausedBanner.hidden = !paused;
}

document.getElementById("reset").onclick = async () => {
  selectedId = null;
  inspect = null;
  pendingN = Number(nSlider.value);
  pendingScenario = document.getElementById("scenario").value;
  markWorldPending();
  await fetch("/reset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      scenario: document.getElementById("scenario").value,
      n: Number(nSlider.value),
      n_targets: Number(tgtSlider.value),
      n_obstacles: Number(obsSlider.value),
      target_radius_m: Number(radSlider.value),
      area_m2: Number(areaSlider.value),
    }),
  });
};

document.getElementById("fail").onclick = async () => {
  if (!state) return;
  const alive = state.drones.filter((d) => d.alive);
  if (!alive.length) return;
  const pick = alive[Math.floor(Math.random() * alive.length)];
  await fetch(`/fail/${pick.drone_id}`, { method: "POST" });
};

document.getElementById("failSelected").onclick = async () => {
  if (selectedId == null) return;
  await fetch(`/fail/${selectedId}`, { method: "POST" });
};

document.getElementById("clearInspect").onclick = () => {
  selectedId = null;
  inspect = null;
  inspectBox.hidden = true;
};

function fitScale(size) {
  const pad = 36 * devicePixelRatio;
  return Math.min((canvas.width - 2 * pad) / size[0], (canvas.height - 2 * pad) / size[1]);
}

function ensureView(size) {
  const side = size[0];
  if (lastWorldSide != null && Math.abs(lastWorldSide - side) > 1e-6) {
    const k = side / lastWorldSide;
    if (view.cx != null) view.cx *= k;
    if (view.cy != null) view.cy *= k;
  }
  lastWorldSide = side;
  if (view.cx == null || view.cy == null) {
    view.cx = size[0] / 2;
    view.cy = size[1] / 2;
  }
}

function worldToScreen(x, y, size) {
  ensureView(size);
  const s = fitScale(size) * view.zoom;
  return [
    canvas.width / 2 + (x - view.cx) * s,
    canvas.height / 2 - (y - view.cy) * s,
    s,
  ];
}

function screenToWorld(px, py, size) {
  ensureView(size);
  const s = fitScale(size) * view.zoom;
  return [
    view.cx + (px - canvas.width / 2) / s,
    view.cy - (py - canvas.height / 2) / s,
  ];
}

function canvasPoint(ev) {
  const rect = canvas.getBoundingClientRect();
  return [
    (ev.clientX - rect.left) * (canvas.width / rect.width),
    (ev.clientY - rect.top) * (canvas.height / rect.height),
  ];
}

function resetView() {
  view.zoom = 1;
  view.panned = false;
  if (state && state.world) {
    view.cx = state.world.size[0] / 2;
    view.cy = state.world.size[1] / 2;
  } else {
    view.cx = null;
    view.cy = null;
  }
  syncViewHud();
}

function setZoomAt(mx, my, nextZoom, size) {
  const [wx, wy] = screenToWorld(mx, my, size);
  view.zoom = Math.min(24, Math.max(0.4, nextZoom));
  const s = fitScale(size) * view.zoom;
  view.cx = wx - (mx - canvas.width / 2) / s;
  view.cy = wy + (my - canvas.height / 2) / s;
  view.panned = true;
  syncViewHud();
}

function syncViewHud() {
  const hud = document.getElementById("viewHud");
  if (hud) hud.textContent = `${view.zoom.toFixed(1)}×`;
  const reset = document.getElementById("resetView");
  if (reset) reset.hidden = view.zoom === 1 && !view.panned;
}

canvas.addEventListener("wheel", (ev) => {
  if (!state) return;
  ev.preventDefault();
  const [mx, my] = canvasPoint(ev);
  const factor = ev.deltaY < 0 ? 1.12 : 1 / 1.12;
  setZoomAt(mx, my, view.zoom * factor, state.world.size);
}, { passive: false });

canvas.addEventListener("pointerdown", (ev) => {
  if (ev.button !== 0) return;
  const [mx, my] = canvasPoint(ev);
  drag = { x: mx, y: my, moved: false, id: ev.pointerId };
  canvas.setPointerCapture(ev.pointerId);
  canvas.classList.add("grabbing");
});

canvas.addEventListener("pointermove", (ev) => {
  if (!drag || !state) return;
  const [mx, my] = canvasPoint(ev);
  const dx = mx - drag.x;
  const dy = my - drag.y;
  if (!drag.moved && Math.hypot(dx, dy) < 4 * devicePixelRatio) return;
  drag.moved = true;
  const s = fitScale(state.world.size) * view.zoom;
  view.cx -= dx / s;
  view.cy += dy / s;
  view.panned = true;
  drag.x = mx;
  drag.y = my;
  syncViewHud();
});

function endDrag(ev) {
  if (!drag) return;
  justPanned = drag.moved;
  if (canvas.hasPointerCapture(drag.id)) canvas.releasePointerCapture(drag.id);
  drag = null;
  canvas.classList.remove("grabbing");
}

canvas.addEventListener("pointerup", endDrag);
canvas.addEventListener("pointercancel", endDrag);

canvas.addEventListener("dblclick", (ev) => {
  ev.preventDefault();
  resetView();
});

canvas.addEventListener("click", async (ev) => {
  if (!state) return;
  if (justPanned) {
    justPanned = false;
    return;
  }
  const [mx, my] = canvasPoint(ev);
  const size = state.world.size;
  let best = null;
  let bestD = 18 * devicePixelRatio;
  for (const d of state.drones) {
    const [px, py] = worldToScreen(d.position[0], d.position[1], size);
    const dist = Math.hypot(px - mx, py - my);
    if (dist < bestD) {
      bestD = dist;
      best = d.drone_id;
    }
  }
  if (best == null) return;
  selectedId = best;
  await refreshInspect();
});

async function refreshInspect() {
  if (selectedId == null) {
    inspectBox.hidden = true;
    return;
  }
  const r = await fetch(`/drones/${selectedId}`);
  if (!r.ok) return;
  inspect = await r.json();
  inspectBox.hidden = false;
  inspectIdEl.textContent = `#${inspect.drone_id}`;
  const hop = inspect.next_hop === -1 ? "ground station" : inspect.next_hop;
  inspectDl.innerHTML = [
    ["role", inspect.role],
    ["alive", inspect.alive ? "yes" : "no"],
    ["airborne", inspect.airborne ? "yes" : "no"],
    ["battery", `${(inspect.battery * 100).toFixed(0)}%`],
    ["payload capacity", `${(inspect.payload_frac * 100).toFixed(0)}%`],
    ["position", inspect.position.map((v) => v.toFixed(2)).join(", ")],
    ["velocity", inspect.velocity.map((v) => v.toFixed(2)).join(", ")],
    ["yaw", `${((inspect.yaw * 180) / Math.PI).toFixed(0)}°`],
    ["intent sector", inspect.intent_sector || "—"],
    ["goal", inspect.goal ? inspect.goal.map((v) => v.toFixed(2)).join(", ") : "—"],
    ["active target", inspect.claimed_target ?? "return to base"],
    ["hears ground station", inspect.hears_gs ? "yes (direct radio)" : "no"],
    ["hops to GS", inspect.hops_to_gs ?? "none"],
    ["next hop", hop ?? "—"],
    ["neighbors", inspect.neighbors.length ? inspect.neighbors.join(", ") : "none"],
    ["local voxels", inspect.voxels_known],
    ["SLAM landmarks", inspect.slam_count],
    ["swarm mission", state && state.mission ? state.mission.label : "—"],
  ]
    .map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`)
    .join("");
}

function drawDiamond(px, py, r) {
  ctx.beginPath();
  ctx.moveTo(px, py - r);
  ctx.lineTo(px + r, py);
  ctx.lineTo(px, py + r);
  ctx.lineTo(px - r, py);
  ctx.closePath();
}

function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!state) return;
  const world = state.world;
  const size = world.size;
  const res = state.occupancy_resolution || 1.0;
  const occ = state.occupancy;

  ctx.fillStyle = "#0f1720";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const [o0x, o0y, scale] = worldToScreen(0, 0, size);
  const [o1x, o1y] = worldToScreen(size[0], size[1], size);
  ctx.fillStyle = "#111923";
  ctx.fillRect(o0x, o1y, o1x - o0x, o0y - o1y);
  ctx.strokeStyle = "rgba(215,227,239,0.18)";
  ctx.lineWidth = 1;
  ctx.strokeRect(o0x, o1y, o1x - o0x, o0y - o1y);

  if (document.getElementById("lyOcc").checked && occ) {
    const cell = Math.max(scale * res, 1);
    for (const v of occ) {
      const [px, py] = worldToScreen(v.k[0] * res, v.k[1] * res, size);
      if (v.s === 2) ctx.fillStyle = "rgba(227,93,106,0.4)";
      else ctx.fillStyle = "rgba(94, 196, 255, 0.32)";
      ctx.fillRect(px - cell / 2, py - cell / 2, cell + 0.5, cell + 0.5);
    }
  }

  if (document.getElementById("lyObstacles").checked && world.obstacles) {
    ctx.fillStyle = "rgba(227,93,106,0.55)";
    ctx.strokeStyle = "rgba(255,140,150,0.95)";
    ctx.lineWidth = 1;
    for (const box of world.obstacles) {
      const [ax, ay] = worldToScreen(box.lo[0], box.lo[1], size);
      const [bx, by] = worldToScreen(box.hi[0], box.hi[1], size);
      const w = bx - ax;
      const h = ay - by;
      ctx.fillRect(ax, by, w, h);
      ctx.strokeRect(ax, by, w, h);
    }
  }

  if (document.getElementById("lyMesh").checked) {
    ctx.strokeStyle = "rgba(91,141,239,0.35)";
    ctx.lineWidth = 1;
    const byId = Object.fromEntries(state.drones.map((d) => [d.drone_id, d]));
    const gs = world.ground_station;
    for (const [a, b] of state.links) {
      const da = a === -1 ? { position: gs } : byId[a];
      const db = b === -1 ? { position: gs } : byId[b];
      if (!da || !db) continue;
      const pa = worldToScreen(da.position[0], da.position[1], size);
      const pb = worldToScreen(db.position[0], db.position[1], size);
      ctx.beginPath();
      ctx.moveTo(pa[0], pa[1]);
      ctx.lineTo(pb[0], pb[1]);
      ctx.stroke();
    }
  }

  if (document.getElementById("lyLanes")?.checked && state.lanes) {
    ctx.setLineDash([6, 4]);
    ctx.strokeStyle = "rgba(62,224,178,0.7)";
    ctx.lineWidth = 2;
    for (const lane of state.lanes) {
      const wall = worldToScreen(lane.wall[0], lane.wall[1], size);
      const via = worldToScreen(lane.via[0], lane.via[1], size);
      const dest = worldToScreen(lane.dest[0], lane.dest[1], size);
      ctx.beginPath();
      ctx.moveTo(wall[0], wall[1]);
      ctx.lineTo(via[0], via[1]);
      ctx.lineTo(dest[0], dest[1]);
      ctx.stroke();
    }
    ctx.setLineDash([]);
  }

  const [gsx, gsy, gsScale] = worldToScreen(world.ground_station[0], world.ground_station[1], size);
  ctx.fillStyle = "#fff";
  ctx.fillRect(gsx - 8, gsy - 8, 16, 16);
  ctx.fillStyle = "#0b1016";
  ctx.fillRect(gsx - 4, gsy - 4, 8, 8);
  ctx.fillStyle = "#d7e3ef";
  ctx.font = `${11 * devicePixelRatio}px sans-serif`;
  ctx.fillText("GROUND STATION", gsx + 12, gsy + 4);

  const activeId = state.metrics.active_target;
  const showRings = document.getElementById("lyTargets").checked;
  for (const t of world.targets) {
    if (!t.discovered) continue;
    const [px, py, s] = worldToScreen(t.position[0], t.position[1], size);
    const radius = t.radius_m || 50;
    if (showRings) {
      ctx.beginPath();
      ctx.arc(px, py, radius * s, 0, Math.PI * 2);
      ctx.strokeStyle = t.completed
        ? "rgba(62,224,178,0.35)"
        : t.id === activeId
          ? "rgba(245,197,66,0.7)"
          : "rgba(245,197,66,0.25)";
      ctx.lineWidth = t.id === activeId ? 2 : 1;
      ctx.stroke();
    }
    ctx.fillStyle = t.completed ? "#3ee0b2" : "#f5c542";
    drawDiamond(px, py, 7);
    ctx.fill();
    const pct = Math.round((t.coverage_frac || 0) * 100);
    ctx.fillStyle = "#d7e3ef";
    ctx.fillText(`T${t.id} ${pct}%`, px + 10, py - 6);
  }

  if (document.getElementById("lyIntent").checked) {
    ctx.strokeStyle = "rgba(245,197,66,0.35)";
    for (const d of state.drones) {
      if (!d.alive || !d.goal) continue;
      const a = worldToScreen(d.position[0], d.position[1], size);
      const b = worldToScreen(d.goal[0], d.goal[1], size);
      ctx.beginPath();
      ctx.moveTo(a[0], a[1]);
      ctx.lineTo(b[0], b[1]);
      ctx.stroke();
    }
  }

  if (document.getElementById("lyRanger").checked) {
    ctx.strokeStyle = "rgba(94, 196, 255, 0.45)";
    ctx.lineWidth = 1.5;
    for (const d of state.drones) {
      if (!d.alive || !d.ranger) continue;
      const [ox, oy] = worldToScreen(d.position[0], d.position[1], size);
      for (const ray of d.ranger) {
        const [dx, dy, , dist] = ray;
        const [ex, ey] = worldToScreen(
          d.position[0] + dx * dist,
          d.position[1] + dy * dist,
          size
        );
        ctx.beginPath();
        ctx.moveTo(ox, oy);
        ctx.lineTo(ex, ey);
        ctx.stroke();
      }
    }
  }

  if (document.getElementById("lyVision").checked) {
    ctx.strokeStyle = "rgba(255, 176, 64, 0.8)";
    ctx.lineWidth = 1.8;
    for (const d of state.drones) {
      if (!d.alive || !d.vision) continue;
      const [ox, oy] = worldToScreen(d.position[0], d.position[1], size);
      for (const ray of d.vision) {
        const [dx, dy, , dist] = ray;
        const [ex, ey] = worldToScreen(
          d.position[0] + dx * dist,
          d.position[1] + dy * dist,
          size
        );
        ctx.beginPath();
        ctx.moveTo(ox, oy);
        ctx.lineTo(ex, ey);
        ctx.stroke();
      }
    }
  }

  const showIds = state.n <= 24;
  ctx.font = `${10 * devicePixelRatio}px sans-serif`;
  for (const d of state.drones) {
    const [px, py] = worldToScreen(d.position[0], d.position[1], size);
    const parked = d.alive && !d.airborne;
    const r = d.alive ? (parked ? 3.5 : 5) : 3;
    ctx.fillStyle = d.alive ? (parked ? "#2b7d66" : "#3ee0b2") : "#445";
    ctx.beginPath();
    ctx.arc(px, py, r, 0, Math.PI * 2);
    ctx.fill();
    if (d.alive && d.is_relay) {
      ctx.strokeStyle = "#5b8def";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(px, py, r + 4, 0, Math.PI * 2);
      ctx.stroke();
    }
    if (d.alive && d.is_leader) {
      ctx.strokeStyle = "#ff8a3d";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(px, py, r + 7, 0, Math.PI * 2);
      ctx.stroke();
    }
    if (d.drone_id === selectedId) {
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(px, py, r + 10, 0, Math.PI * 2);
      ctx.stroke();
    }
    if (showIds) {
      ctx.fillStyle = "#d7e3ef";
      ctx.fillText(String(d.drone_id), px + 7, py - 7);
    }
  }

  clockEl.textContent = `t = ${state.time.toFixed(1)}s · ${state.n} × Crazyflie 2.1${state.paused ? " · paused" : ""}`;
  const m = state.metrics;
  const mappedCells = occ ? occ.length : 0;
  metricsEl.innerHTML = [
    ["alive", `${m.alive}/${state.n}`],
    ["on the pad", `${m.on_pad ?? 0} charging`],
    ["map", `${Math.round(size[0] * size[1])} m² · ${size[0].toFixed(1)}×${size[1].toFixed(1)} m`],
    ["mapped ground", `${mappedCells} cells · global`],
    ["mapped voxels", m.mapped_voxels],
    ["largest local map", m.largest_local_map ?? "—"],
    ["SLAM landmarks", m.slam_landmarks],
    ["targets found", `${m.targets_found ?? 0}/${m.targets_total}`],
    ["targets done", `${m.targets_done}/${m.targets_total}`],
    ["mission", missionLine(state.mission)],
    ["GS connected", m.connected_to_gs],
    ["biggest group", `${m.largest_group ?? 0} in touch`],
    ["relays", m.relays],
    ["mean battery", `${(m.mean_battery * 100).toFixed(0)}%`],
    ["leader", state.leader ?? "none (leaderless)"],
    ["scenario", state.scenario],
  ]
    .map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`)
    .join("");
}

function missionLine(mission) {
  if (!mission) return "idle — waiting for command";
  const stacked = mission.stack && mission.stack.length
    ? ` · then ${mission.stack.slice().reverse().join(" → ")}`
    : "";
  if (!mission.active) {
    return (mission.stack && mission.stack.length)
      ? `suspended${stacked}`
      : "idle — waiting for command";
  }
  const pct = mission.progress == null ? "" : ` ${Math.round(mission.progress * 100)}%`;
  return `${mission.label}${pct}${stacked}`;
}

function syncMission(mission) {
  const status = document.getElementById("missionStatus");
  status.textContent = missionLine(mission);
  const running = !!(mission && mission.active);
  const stacked = !!(mission && mission.stack && mission.stack.length);
  document.getElementById("missionSuspend").disabled = !running;
  document.getElementById("missionResume").disabled = running || !stacked;
  document.getElementById("missionAbort").disabled = !running;
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/stream`);
  ws.onmessage = (ev) => {
    state = JSON.parse(ev.data);
    if (pendingN == null) {
      nSlider.value = state.n;
      nLabel.textContent = state.n;
    } else if (pendingN === state.n) {
      pendingN = null;
      nSlider.value = state.n;
      nLabel.textContent = state.n;
    }
    if (pendingScenario == null) {
      document.getElementById("scenario").value = state.scenario;
    } else if (pendingScenario === state.scenario) {
      pendingScenario = null;
    }
    syncWorldSliders(state);
    syncPause(state.paused);
    syncMission(state.mission);
    draw();
  };
  ws.onclose = () => setTimeout(connect, 800);
}
document.getElementById("resetView").onclick = resetView;
syncViewHud();
syncMission(null);
connect();

setInterval(() => {
  if (selectedId != null) refreshInspect();
}, 250);

requestAnimationFrame(function loop() {
  draw();
  requestAnimationFrame(loop);
});

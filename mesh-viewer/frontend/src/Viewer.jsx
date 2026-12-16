import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

const TARGET_SIZE = 6; // normalized world size of the largest model dimension

// Apply wireframe / texture-visibility toggles to every material under `root`.
// The first time a material is seen we snapshot its texture-valued properties so
// that hiding textures (set to null) can be fully reversed later.
function setMaterialState(root, { wireframe, textures }) {
  root.traverse((node) => {
    if (!node.material) return;
    const mats = Array.isArray(node.material) ? node.material : [node.material];
    for (const mat of mats) {
      if (!mat.userData.__texSnapshot) {
        const snap = {};
        for (const k of Object.keys(mat)) {
          if (mat[k] && mat[k].isTexture) snap[k] = mat[k];
        }
        mat.userData.__texSnapshot = snap;
      }
      const snap = mat.userData.__texSnapshot;
      for (const k of Object.keys(snap)) {
        mat[k] = textures ? snap[k] : null;
      }
      mat.wireframe = wireframe;
      mat.needsUpdate = true;
    }
  });
}

function disposeObject(obj) {
  obj.traverse((node) => {
    if (node.geometry) node.geometry.dispose();
    if (node.material) {
      const materials = Array.isArray(node.material) ? node.material : [node.material];
      for (const mat of materials) {
        for (const key of Object.keys(mat)) {
          const value = mat[key];
          if (value && value.isTexture) value.dispose();
        }
        mat.dispose();
      }
    }
  });
}

export default function Viewer({
  manifest,
  forcedLevel,
  onStatus,
  wireframe = false,
  showTextures = true,
}) {
  const mountRef = useRef(null);
  const stateRef = useRef(null);
  const forcedRef = useRef(forcedLevel);
  forcedRef.current = forcedLevel;
  const wireRef = useRef(wireframe);
  wireRef.current = wireframe;
  const texRef = useRef(showTextures);
  texRef.current = showTextures;

  // One-time scene/renderer setup.
  useEffect(() => {
    const mount = mountRef.current;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(mount.clientWidth, mount.clientHeight);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    mount.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x14171c);

    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    const camera = new THREE.PerspectiveCamera(
      50,
      mount.clientWidth / mount.clientHeight,
      0.01,
      2000
    );
    camera.position.set(TARGET_SIZE, TARGET_SIZE * 0.6, TARGET_SIZE);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;

    const key = new THREE.DirectionalLight(0xffffff, 2.0);
    key.position.set(5, 10, 7);
    scene.add(key);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x202028, 0.6));

    const grid = new THREE.GridHelper(TARGET_SIZE * 4, 20, 0x2a3340, 0x20262e);
    grid.position.y = -TARGET_SIZE / 2;
    scene.add(grid);

    let raf = 0;
    let lastReported = -1;

    const animate = () => {
      raf = requestAnimationFrame(animate);
      controls.update();
      const st = stateRef.current;
      if (st && st.lod) {
        const forced = forcedRef.current;
        if (forced === null || forced === undefined) {
          st.lod.update(camera);
        } else {
          st.lod.levels.forEach((lvl, i) => {
            lvl.object.visible = i === forced;
          });
        }
        // Determine the active level by scanning visibility.
        let active = 0;
        st.lod.levels.forEach((lvl, i) => {
          if (lvl.object.visible) active = i;
        });
        const dist = camera.position.distanceTo(st.lod.position);
        if (active !== lastReported) {
          lastReported = active;
          onStatus?.({ activeLevel: active, distance: dist });
        }
      }
      renderer.render(scene, camera);
    };
    animate();

    const onResize = () => {
      const w = mount.clientWidth;
      const h = mount.clientHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener("resize", onResize);

    stateRef.current = { renderer, scene, camera, controls, pmrem, lod: null };

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
      const st = stateRef.current;
      if (st.lod) {
        scene.remove(st.lod);
        disposeObject(st.lod);
      }
      controls.dispose();
      pmrem.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === mount) {
        mount.removeChild(renderer.domElement);
      }
    };
  }, [onStatus]);

  // Load LODs whenever the manifest changes.
  useEffect(() => {
    const st = stateRef.current;
    if (!st || !manifest) return;
    let cancelled = false;
    const loader = new GLTFLoader();

    // Remove any previously loaded model.
    if (st.lod) {
      st.scene.remove(st.lod);
      disposeObject(st.lod);
      st.lod = null;
    }

    (async () => {
      const sorted = [...manifest.lods].sort((a, b) => a.level - b.level);
      const scenes = [];
      for (const entry of sorted) {
        const gltf = await loader.loadAsync(entry.url);
        if (cancelled) {
          disposeObject(gltf.scene);
          return;
        }
        scenes.push(gltf.scene);
      }

      // Normalize using LOD0's bounding box; apply identical transform to all
      // levels so they line up exactly when THREE.LOD swaps between them.
      const box = new THREE.Box3().setFromObject(scenes[0]);
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z) || 1;
      const scale = TARGET_SIZE / maxDim;

      const lod = new THREE.LOD();
      sorted.forEach((entry, i) => {
        const group = new THREE.Group();
        group.scale.setScalar(scale);
        group.position.copy(center).multiplyScalar(-scale);
        group.add(scenes[i]);
        lod.addLevel(group, entry.distance);
      });

      setMaterialState(lod, { wireframe: wireRef.current, textures: texRef.current });
      st.scene.add(lod);
      st.lod = lod;
    })().catch((err) => {
      if (!cancelled) onStatus?.({ error: err.message || String(err) });
    });

    return () => {
      cancelled = true;
    };
  }, [manifest, onStatus]);

  // React to wireframe / texture toggles on the already-loaded model.
  useEffect(() => {
    const st = stateRef.current;
    if (st && st.lod) setMaterialState(st.lod, { wireframe, textures: showTextures });
  }, [wireframe, showTextures]);

  return <div className="viewer-canvas" ref={mountRef} />;
}

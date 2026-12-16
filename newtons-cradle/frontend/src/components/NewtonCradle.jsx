import { useRef, memo, useEffect } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { PHYSICS, FRAME, ballX } from '../constants'

const {
  NUM_BALLS,
  BALL_RADIUS: R,
  STRING_LENGTH: L,
  PIVOT_Y,
  GRAVITY,
  CONTACT_STIFFNESS: K,
  CONTACT_EXPONENT: EXP,
  CONTACT_DISSIPATION: DISS,
  AIR_DAMPING,
  SUBSTEPS,
} = PHYSICS

const G = -GRAVITY // positive magnitude (m/s^2)
const TWO_R = R * 2
const MAX_SWING = 1.4 // rad, clamp for dragging
const MOTION_EPS = 0.02 // rad/s below which a ball counts as "still"

/**
 * Physically faithful Newton's cradle.
 *
 * Each ball is a simple pendulum (one DOF: swing angle θ about its own pivot).
 * Adjacent balls interact through a Hertzian contact spring, F = K·δ^1.5, with
 * Hunt–Crossley dissipation for a near-1 restitution. Integrated with a small
 * fixed sub-step using semi-implicit (symplectic) Euler so energy is well
 * behaved. The nonlinear contact makes the row carry a solitary compression
 * wave, so striking one end ejects exactly one ball on the far end while the
 * middle balls stay put — the genuine mechanism, not a tuned approximation.
 */
function NewtonCradle({ onDraggingChange, motionRef }) {
  const { camera, pointer, gl } = useThree()

  const ballRefs = useRef([])
  const lineFrontRefs = useRef([])
  const lineBackRefs = useRef([])

  const theta = useRef(new Float64Array(NUM_BALLS))
  const omega = useRef(new Float64Array(NUM_BALLS))
  const alpha = useRef(new Float64Array(NUM_BALLS))
  const dragIndex = useRef(null)

  const pivotX = useRef(Array.from({ length: NUM_BALLS }, (_, i) => ballX(i)))
  const raycaster = useRef(new THREE.Raycaster())
  const dragPlane = useRef(new THREE.Plane(new THREE.Vector3(0, 0, 1), 0))
  const hitPoint = useRef(new THREE.Vector3())

  useEffect(() => {
    const onPointerUp = () => {
      if (dragIndex.current != null) {
        dragIndex.current = null
        gl.domElement.style.cursor = 'auto'
        onDraggingChange?.(false)
      }
    }
    window.addEventListener('pointerup', onPointerUp)
    return () => window.removeEventListener('pointerup', onPointerUp)
  }, [gl, onDraggingChange])

  useFrame((_, delta) => {
    const th = theta.current
    const om = omega.current
    const al = alpha.current
    const px = pivotX.current
    const dt = Math.min(delta, 1 / 30) // clamp to avoid blow-ups on frame hitches

    // --- Drag: drive the grabbed ball's angle straight from the pointer ---
    const di = dragIndex.current
    if (di != null) {
      raycaster.current.setFromCamera(pointer, camera)
      if (raycaster.current.ray.intersectPlane(dragPlane.current, hitPoint.current)) {
        let target = Math.atan2(hitPoint.current.x - px[di], PIVOT_Y - hitPoint.current.y)
        target = Math.max(-MAX_SWING, Math.min(MAX_SWING, target))
        om[di] = (target - th[di]) / dt // so a flick imparts velocity on release
        th[di] = target
      }
    }

    // --- Integrate the pendulum chain with stiff Hertzian contacts ---
    const h = dt / SUBSTEPS
    for (let s = 0; s < SUBSTEPS; s++) {
      for (let i = 0; i < NUM_BALLS; i++) {
        al[i] = -(G / L) * Math.sin(th[i]) // gravity (per unit mass; mass cancels)
      }

      for (let i = 0; i < NUM_BALLS - 1; i++) {
        const j = i + 1
        const si = Math.sin(th[i])
        const ci = Math.cos(th[i])
        const sj = Math.sin(th[j])
        const cj = Math.cos(th[j])

        const cix = px[i] + L * si
        const ciy = PIVOT_Y - L * ci
        const cjx = px[j] + L * sj
        const cjy = PIVOT_Y - L * cj

        const dx = cjx - cix
        const dy = cjy - ciy
        const d = Math.hypot(dx, dy)
        if (d < 1e-9) continue

        const pen = TWO_R - d
        if (pen <= 0) continue

        const nx = dx / d
        const ny = dy / d

        // ball-center velocities = ω · L · (cosθ, sinθ)
        const vix = om[i] * L * ci
        const viy = om[i] * L * si
        const vjx = om[j] * L * cj
        const vjy = om[j] * L * sj

        const ddot = (vjx - vix) * nx + (vjy - viy) * ny // rate of change of separation
        const penRate = -ddot

        let F = K * Math.pow(pen, EXP) * (1 + DISS * penRate)
        if (F < 0) F = 0 // contacts only push

        const Fx = F * nx
        const Fy = F * ny

        // torque about each pivot: τ = R×F, R = (L·sinθ, -L·cosθ)
        const tauI = L * si * -Fy - -L * ci * -Fx
        const tauJ = L * sj * Fy - -L * cj * Fx
        al[i] += tauI / (L * L)
        al[j] += tauJ / (L * L)
      }

      for (let i = 0; i < NUM_BALLS; i++) {
        if (i === di) continue // dragged ball is kinematic this frame
        om[i] += al[i] * h
        om[i] -= AIR_DAMPING * om[i] * h
        th[i] += om[i] * h
      }
    }

    // --- Push state to the meshes / strings; report motion ---
    let moving = di != null
    for (let i = 0; i < NUM_BALLS; i++) {
      const si = Math.sin(th[i])
      const ci = Math.cos(th[i])
      const cx = px[i] + L * si
      const cy = PIVOT_Y - L * ci

      const mesh = ballRefs.current[i]
      if (mesh) mesh.position.set(cx, cy, 0)
      if (Math.abs(om[i]) > MOTION_EPS) moving = true

      // string attach point on the ball surface, toward the pivot
      const ddx = px[i] - cx
      const ddy = PIVOT_Y - cy
      const dl = Math.hypot(ddx, ddy) || 1
      const ax = cx + (ddx / dl) * R
      const ay = cy + (ddy / dl) * R

      const front = lineFrontRefs.current[i]
      const back = lineBackRefs.current[i]
      if (front) {
        front.geometry.setFromPoints([
          new THREE.Vector3(px[i], PIVOT_Y, FRAME.RAIL_Z),
          new THREE.Vector3(ax, ay, 0),
        ])
      }
      if (back) {
        back.geometry.setFromPoints([
          new THREE.Vector3(px[i], PIVOT_Y, -FRAME.RAIL_Z),
          new THREE.Vector3(ax, ay, 0),
        ])
      }
    }

    if (motionRef) motionRef.current = moving
  })

  const beginDrag = (index) => (e) => {
    e.stopPropagation()
    dragIndex.current = index
    omega.current[index] = 0
    gl.domElement.style.cursor = 'grabbing'
    onDraggingChange?.(true)
  }

  return (
    <group>
      {Array.from({ length: NUM_BALLS }, (_, i) => (
        <mesh
          key={i}
          ref={(el) => (ballRefs.current[i] = el)}
          position={[ballX(i), PIVOT_Y - L, 0]}
          castShadow
          receiveShadow
          onPointerDown={beginDrag(i)}
          onPointerOver={(e) => {
            e.stopPropagation()
            gl.domElement.style.cursor = 'grab'
          }}
          onPointerOut={() => {
            if (dragIndex.current == null) gl.domElement.style.cursor = 'auto'
          }}
        >
          <sphereGeometry args={[R, 64, 64]} />
          <meshPhysicalMaterial color="#c8ccd4" metalness={1} roughness={0.05} envMapIntensity={1.4} />
        </mesh>
      ))}

      {Array.from({ length: NUM_BALLS }, (_, i) => (
        <group key={`s${i}`}>
          <line ref={(el) => (lineFrontRefs.current[i] = el)}>
            <bufferGeometry />
            <lineBasicMaterial color="#15171c" transparent opacity={0.5} />
          </line>
          <line ref={(el) => (lineBackRefs.current[i] = el)}>
            <bufferGeometry />
            <lineBasicMaterial color="#15171c" transparent opacity={0.5} />
          </line>
        </group>
      ))}
    </group>
  )
}

export default memo(NewtonCradle)

import { Suspense, useState, useRef, useEffect } from 'react'
import { Environment, OrbitControls, ContactShadows, PerspectiveCamera } from '@react-three/drei'
import { Pathtracer, usePathtracer } from '@react-three/gpu-pathtracer'
import { useFrame } from '@react-three/fiber'
import { MOUSE } from 'three'
import NewtonCradle from './NewtonCradle'
import Frame from './Frame'
import { VIEWPORT, groundY } from '../constants'

/**
 * While the cradle is in motion, tell the path tracer the scene changed so it
 * re-traces. Once it settles we stop calling update() and the image accumulates
 * samples and converges to a clean result.
 */
function PathtracerMotionSync({ motionRef }) {
  const { update } = usePathtracer()
  useFrame(() => {
    if (motionRef.current) update()
  })
  return null
}

function SceneContent({ pathTracing }) {
  const [dragging, setDragging] = useState(false)
  const controlsRef = useRef()
  const motionRef = useRef(false)

  useEffect(() => {
    if (!controlsRef.current) return
    controlsRef.current.mouseButtons = {
      LEFT: null,
      MIDDLE: MOUSE.DOLLY,
      RIGHT: MOUSE.ROTATE,
    }
  }, [])

  return (
    <>
      <color attach="background" args={['#0a0c12']} />
      <PerspectiveCamera makeDefault position={VIEWPORT.position} fov={VIEWPORT.fov} />
      <OrbitControls
        ref={controlsRef}
        makeDefault
        enabled={!dragging}
        enablePan={false}
        minDistance={VIEWPORT.minDistance}
        maxDistance={VIEWPORT.maxDistance}
        target={VIEWPORT.target}
        minAzimuthAngle={-Math.PI / 8}
        maxAzimuthAngle={Math.PI / 8}
        minPolarAngle={Math.PI / 2.4}
        maxPolarAngle={Math.PI / 1.9}
      />

      <Pathtracer enabled={pathTracing} samples={1024} bounces={5} tiles={3}>
        <Environment preset="warehouse" environmentIntensity={1.2} />

        <ambientLight intensity={0.15} />
        <directionalLight
          position={[4, 8, 3]}
          intensity={1.2}
          color="#fff0d4"
          castShadow
          shadow-mapSize={[2048, 2048]}
        />

        <NewtonCradle onDraggingChange={setDragging} motionRef={motionRef} />
        <Frame />
        {pathTracing && <PathtracerMotionSync motionRef={motionRef} />}

        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, groundY(), 0]} receiveShadow>
          <planeGeometry args={[6, 6]} />
          <meshPhysicalMaterial color="#101018" roughness={0.85} metalness={0.1} envMapIntensity={0.3} />
        </mesh>

        {!pathTracing && (
          <ContactShadows position={[0, groundY() + 0.002, 0]} opacity={0.5} scale={1.2} blur={2.2} far={0.5} />
        )}
      </Pathtracer>
    </>
  )
}

export default function Scene3D({ pathTracing }) {
  return (
    <Suspense fallback={null}>
      <SceneContent pathTracing={pathTracing} />
    </Suspense>
  )
}

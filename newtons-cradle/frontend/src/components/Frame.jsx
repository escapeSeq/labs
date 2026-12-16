import { useMemo, memo } from 'react'
import * as THREE from 'three'
import { FRAME, railHalfSpanX, railY, baseY } from '../constants'

const _up = new THREE.Vector3(0, 1, 0)

/** A straight length of round chrome tube between two world-space points. */
function Tube({ from, to, radius, material }) {
  const { position, quaternion, length } = useMemo(() => {
    const a = new THREE.Vector3(from[0], from[1], from[2])
    const b = new THREE.Vector3(to[0], to[1], to[2])
    const dir = new THREE.Vector3().subVectors(b, a)
    const len = dir.length()
    const pos = new THREE.Vector3().addVectors(a, b).multiplyScalar(0.5)
    const quat = new THREE.Quaternion().setFromUnitVectors(_up, dir.clone().normalize())
    return { position: pos, quaternion: quat, length: len }
  }, [from, to])

  return (
    <mesh position={position} quaternion={quaternion} material={material} castShadow receiveShadow>
      <cylinderGeometry args={[radius, radius, length, 20]} />
    </mesh>
  )
}

/** Rounded "welded" knuckle where two tubes meet, hides the seam. */
function Knuckle({ at, radius, material }) {
  return (
    <mesh position={at} material={material} castShadow receiveShadow>
      <sphereGeometry args={[radius, 20, 20]} />
    </mesh>
  )
}

function Frame() {
  const material = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: '#dfe3e8',
        metalness: 1,
        roughness: 0.05,
        envMapIntensity: 1.6,
      }),
    [],
  )

  const hx = railHalfSpanX()
  const ry = railY()
  const by = baseY()
  const rz = FRAME.RAIL_Z
  const bz = FRAME.BASE_Z
  const t = FRAME.TUBE_RADIUS
  const knuckle = t * 1.45

  const sides = [-1, 1]

  return (
    <group>
      {/* Two top rails — the strings hang from these */}
      {sides.map((sz) => (
        <Tube
          key={`rail-${sz}`}
          from={[-hx, ry, sz * rz]}
          to={[hx, ry, sz * rz]}
          radius={t}
          material={material}
        />
      ))}

      {/* Four posts angling inward from the wide base up to the rail ends */}
      {sides.map((sx) =>
        sides.map((sz) => (
          <Tube
            key={`post-${sx}-${sz}`}
            from={[sx * hx, by, sz * bz]}
            to={[sx * hx, ry, sz * rz]}
            radius={t}
            material={material}
          />
        )),
      )}

      {/* Rectangular tube base loop */}
      {sides.map((sz) => (
        <Tube
          key={`base-long-${sz}`}
          from={[-hx, by, sz * bz]}
          to={[hx, by, sz * bz]}
          radius={t}
          material={material}
        />
      ))}
      {sides.map((sx) => (
        <Tube
          key={`base-short-${sx}`}
          from={[sx * hx, by, -bz]}
          to={[sx * hx, by, bz]}
          radius={t}
          material={material}
        />
      ))}

      {/* Welded knuckles + feet at every corner */}
      {sides.map((sx) =>
        sides.map((sz) => (
          <group key={`corner-${sx}-${sz}`}>
            <Knuckle at={[sx * hx, ry, sz * rz]} radius={knuckle} material={material} />
            <Knuckle at={[sx * hx, by, sz * bz]} radius={knuckle} material={material} />
            <mesh position={[sx * hx, by - 0.004, sz * bz]} material={material} castShadow>
              <cylinderGeometry args={[t * 1.6, t * 1.9, 0.012, 16]} />
            </mesh>
          </group>
        )),
      )}
    </group>
  )
}

export default memo(Frame)

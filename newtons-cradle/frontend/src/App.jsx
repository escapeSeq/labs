import { useState } from 'react'
import { Canvas } from '@react-three/fiber'
import Scene3D from './components/Scene3D'
import './App.css'

function App() {
  const [pathTracing, setPathTracing] = useState(false)

  const resetSimulation = () => {
    window.location.reload()
  }

  return (
    <div className="app">
      <header className="hud">
        <div>
          <h1>Newton Cradle</h1>
          <p className="subtitle">Rapier rigid-body physics · R3F GPU path tracing</p>
        </div>
        <div className="controls">
          <label className="toggle">
            <input
              type="checkbox"
              checked={pathTracing}
              onChange={(e) => setPathTracing(e.target.checked)}
            />
            Ray tracing
          </label>
          <button type="button" onClick={resetSimulation}>
            Reset
          </button>
        </div>
      </header>

      <Canvas
        shadows
        dpr={[1, 2]}
        gl={{ antialias: true, powerPreference: 'high-performance' }}
      >
        <Scene3D pathTracing={pathTracing} />
      </Canvas>

      <footer className="hint">
        Drag a ball to pull it back and release · Right-drag to orbit
        {pathTracing && ' · Ray tracing converges when the cradle settles'}
      </footer>
    </div>
  )
}

export default App

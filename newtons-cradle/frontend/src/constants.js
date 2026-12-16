export const PHYSICS = {
  BALL_RADIUS: 0.026,
  STRING_LENGTH: 0.34,
  NUM_BALLS: 5,
  PIVOT_Y: 1.5,
  GRAVITY: -9.81,
  /** Balls touch at rest (no gap). The faithful Hertzian contact below carries
   *  a solitary compression wave through the row, so no decoupling gap is
   *  needed — this is the real "one in, one out" mechanism, not a fake. */
  BALL_GAP: 0,
  /** Hertzian sphere-sphere contact stiffness: F = k·δ^EXP. The NONLINEAR
   *  exponent (1.5) is the crucial bit — a nonlinear contact chain propagates a
   *  localized solitary wave (Nesterenko soliton) instead of dispersing the
   *  pulse, which is precisely why a real cradle ejects exactly one ball.
   *  Real steel k is astronomically higher; this is "stiff enough" to be crisp
   *  while remaining stable at the sub-step size below. */
  CONTACT_STIFFNESS: 3.5e6,
  CONTACT_EXPONENT: 1.5,
  /** Hunt–Crossley dissipation: F = k·δ^EXP·(1 + DISS·δ̇). Restitution is
   *  emergent, roughly e ≈ 1 − DISS·v_impact (0 = perfectly elastic). This
   *  near-zero value targets e ≈ 0.99999 — essentially lossless collisions, so
   *  the cradle keeps almost all its energy at each impact. */
  CONTACT_DISSIPATION: 0.00001,
  /** Light air drag on each swing (∝ angular velocity) so the cradle slowly
   *  winds down over many swings, as a real one does. */
  AIR_DAMPING: 0.08,
  /** Fixed sub-steps per rendered frame. The stiff contact + explicit-ish
   *  integration needs a small dt to stay stable and to resolve the short
   *  collision and its wave; ~160 keeps it crisp without taxing the CPU. */
  SUBSTEPS: 160,
}

/** Classic chrome tube-frame dimensions (round bent tubing). */
export const FRAME = {
  TUBE_RADIUS: 0.0065,
  RAIL_Z: 0.16,
  BASE_Z: 0.215,
  OVERHANG_X: 0.055,
  BASE_DROP: 0.07,
}

export function ballSpacing() {
  return PHYSICS.BALL_RADIUS * 2 + PHYSICS.BALL_GAP
}

/** Half-length of the top rails / base along X (extends past the outer balls). */
export function railHalfSpanX() {
  return ((PHYSICS.NUM_BALLS - 1) * ballSpacing()) / 2 + FRAME.OVERHANG_X
}

/** Top-rail height — equals the swing pivot so the V-strings pivot correctly. */
export function railY() {
  return PHYSICS.PIVOT_Y
}

export function baseY() {
  return PHYSICS.PIVOT_Y - PHYSICS.STRING_LENGTH - PHYSICS.BALL_RADIUS - FRAME.BASE_DROP
}

/** Floor level — aligned with the underside of the frame's feet. */
export function groundY() {
  return baseY() - 0.01
}

export function ballX(index) {
  const spacing = ballSpacing()
  const center = (PHYSICS.NUM_BALLS - 1) / 2
  return (index - center) * spacing
}

export function restingBallPosition(index) {
  return [ballX(index), PHYSICS.PIVOT_Y - PHYSICS.STRING_LENGTH, 0]
}

/** Resting ball-row height — good orbit target for a head-on cradle view */
export function cradleCenterY() {
  return PHYSICS.PIVOT_Y - PHYSICS.STRING_LENGTH
}

export const VIEWPORT = {
  target: [0, PHYSICS.PIVOT_Y - PHYSICS.STRING_LENGTH * 0.55, 0],
  position: [0.16, PHYSICS.PIVOT_Y - PHYSICS.STRING_LENGTH * 0.42, 0.98],
  fov: 38,
  minDistance: 0.5,
  maxDistance: 1.9,
}

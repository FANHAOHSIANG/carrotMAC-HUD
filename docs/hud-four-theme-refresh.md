# Mac HUD visual refresh: four-theme implementation track

User-approved visual concept directions, not yet four implemented presets:

- Premium OEM: restrained dark glass, prominent speed/limit, clear typography.
- Technology AR: angular accents and stronger route/scene distinction without adding sensed geometry.
- Information clarity: high-contrast hierarchy and readable genuine telemetry.
- Balanced: OEM structure, subtle technology accents and practical status cards.

Keep the seven existing themes and all native warning, P/R, camera and navigation modes.
Use only valid live data, with no invented detection, speed, FPS, battery or lane values.
The first polish patch restores pre-theme font candidate order, replaces the tiled
background with a single native gradient, and feathers the existing local Hyundai photo
texture without changing its configured opacity or the source photo.
Actual Chinese glyph rendering and GPU output still require stationary Mac confirmation.
The four new presets remain pending; do not label the current branch a finished release.

Acceptance: offline 1920x462 preview for each style, native and legacy mode-7 installer
check/install/reinstall/remove, live telemetry labels, route/no-route, P/R and camera
regressions; no changes to C4 control or model behavior.

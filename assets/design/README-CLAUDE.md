# Slipstream design handoff / v2

Start with START-HERE.md and INTEGRATION.md. They supersede the v1 layout and motion values.

Revision 2 replaces the three-line logo with an editable glass blossom and swept central ribbon. It removes the wide voice input, shrinks the text bar to 298 × 42 DIP, positions content-fitted pills beneath the control, and uses short anchored notes. The generated logo-render.png is included as an optional high-detail interpretation. The SVG mark is the canonical compact brand and motion source.

preview.html contains the motion-lab controls. everyday.html uses the same interface source without lab widgets or sample budget figures. Both pages are offline simulations, not desktop-control tools. No microphone request, network request or installation occurs.

Files: brand.json (name), tokens.json (design values), assets/brand (logo sources), assets/icons (controls), assets/motion (animated SVG samples), src/ (implementation reference and WPF starters), exports/ (SVG board, PNGs, ICO), tools/ (regeneration and packaging helpers).

Preserve the original harness state machine, desktop lock, policy gate and cancellation channel. Native integration details and motion limits are in INTEGRATION.md; verification evidence is in VALIDATION.md.

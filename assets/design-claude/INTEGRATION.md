# Claude integration / revision 3

## Visual structure

| Element | Size / behavior |
|---|---|
| Text composer | 298 × 42 DIP, 23 radius, warm ivory #F4F3EE; no logo inside the bar |
| Voice mode | 56 DIP Claude spark, 64 DIP hit area; composer hidden and inert |
| Task pill | Fit content, 32 DIP height, max 280 DIP; below text bar or bloom |
| Optional usage | Fit content, 30 DIP height; display only real harness usage |
| Notes | Fit content, max 224 DIP, 8 × 11 DIP padding, 12 radius |
| Compact controls | 32 DIP minimum; touch mode 44 DIP; visible stop glyph has a larger native hit region |
| Placement | 24 DIP work-area margin; notes 12 DIP from subject, never over protected targets |

The primary mark is the Claude starburst in Clay #D97757. The base editable geometry is in assets/brand/claude-spark.svg (24 × 24); mark.svg adds symmetric padding for a 64-unit voice-control canvas. Use the white-on-terracotta app icon exports for Windows packaging. Name text stays separate in brand.json. See BRAND-SOURCES.md for provenance; this is a third-party Claude integration theme, not a newly authored Slipstream symbol.

## Native wiring

1. Copy selected design assets into the existing ui/ tree. Keep Python harness, scheduler and drivers unchanged. Merge OverlayResources.xaml; build the native controls around its geometry and tokens.json. CSS/JS provide the executable visual reference; they are not a new harness.
2. Consume authenticated local IPC events. Track **mode**, **micEnabled** and **task phase** independently. Voice can remain active while the task is observing, acting or verifying. Voice mode must remove the text input from hit testing and focus traversal, not merely lower its opacity. Text mode must hide the spark control.
3. Emit UiIntent values. Always retain visible Stop in the text bar, or the task pill in voice mode. Pause/Resume and Clear notes appear from the task-label menu. Resume requests a fresh observation. The demo stops locally; production displays Stopping until the driver confirms cancellation and held-input release. Never animate delayed input cancellation.
4. Approval notes show the exact action, target, consequence and Approve once / Cancel. Carry taskId + proposalId; changed observations invalidate approval. No timer grants approval. Hide stale overlays on task change; ignore out-of-order sequence numbers. Done requires verification.
5. Render virtual cursors only from validated positions; only the lock owner is acting. Waiting agents stay still and labeled. Observe again after acquiring the desktop lock. Physical-to-DIP position = (position − monitor origin) × 96 / monitor DPI. Support negative origins and clamp visual notes to each monitor's work area.
6. Notes measure before placement. Try right, left, below, above with a 12 DIP gap; reject overlap with field/button rectangles and the control dock. If no safe location exists, keep the explanation in the task detail view rather than covering the work. Use a click-through annotation window and a separate interactive control window. Avoid focus stealing; typing focus is explicit. Exclude the overlay from captures where supported or mask it.

## Motion

All values are adjustable in tokens.json; config.js is the generated browser translation. The lab duration slider changes entrance, morph, pointer and stroke durations for inspection. No motion-lab widgets belong in the everyday interface.

| Trigger | Motion | Default |
|---|---|---|
| Logo opens | Fade, rise 5 DIP, scale .92 → 1, no overshoot | 380 ms |
| Text ↔ voice | Container width/height interpolate; crossfade children, focus updates immediately | 340 ms, ease .22,1,.36,1 |
| Speech | RMS 0–1, smoothed attack/release; whole spark scales uniformly by at most 4.5%; no ray distortion, rotation or color cycling | 65 ms attack / 180 ms release |
| Speech stalls | Target amplitude falls to zero; no invented idle voice pulse | 240 ms stale threshold |
| Status changes | Short crossfade, content-fitted pill | 140 ms |
| Note appears | Fade / rise 5 DIP; fit background to copy | 380 ms |
| Pointer moves | Interpolate newest validated position; labeled trail-free cursor | 220 ms |
| Confirmed click | One restrained expanding ring | 340 ms |
| Annotation | Arc-length reveal of a round-ended path | 720 ms |
| Stop / human takeover | Cancel scheduled motion; freeze pointer and clear rings immediately | no delay |

For WPF render SS.Bloom (the Claude spark path) in a 24 × 24 Viewbox, using the Clay brush. Scale its containing visual uniformly; do not transform individual rays. The web wrapper adds 6 units of padding and a 2.1667 scale inside a 64-unit SVG. Update transform scalars on CompositionTarget.Rendering with exponential smoothing: level += (target − level) × (1 − exp(−dt/tau)). tau is attack when rising, release when falling. Clamp voice values; only derive them from explicitly enabled speech input. The demo exposes Slipstream.setVoiceLevel(level), setMode, setPhase and setMotionScale. Speech simulation remains in preview code only.

Respect Windows animation settings plus an app Reduce motion preference: static spark, immediate final positions, no ring, no interpolation. Keep state feedback. Use UI Automation names, visible focus and keyboard access to the task menu. Do not announce every animation frame. Increase hit areas in touch mode without inflating the optical mark.

## References and boundaries

The user supplied Skydive text/voice screenshots to guide compact proportions and control placement, then requested Claude branding. Revision 3 replaces the former custom bloom with the recognizable Claude starburst and warm Claude-like surfaces. https://openai.com/index/meet-skydive/ was consulted for interaction behavior. Screenshots do not establish duration, easing or audio response; the timing above is authored, not measured or an exact Apple/Skydive match.

This package installs nothing and grants no persistent access. Show Slipstream's real data sharing and retention policy at setup; do not copy Skydive's privacy claims. Native WPF compilation, IPC and desktop safety checks remain in Claude's build.

## Agent colors and glass composer

The text composer keeps frosted glass: warm ivory at 78% opacity, 24 DIP backdrop blur, a fine translucent edge and a restrained inner highlight. Use an opaque ivory fallback when transparency is disabled or unsupported. WPF requires a host-native backdrop implementation; these browser styles are the visual reference.

Agent identities stay distinct from Claude branding: A blue #5686C4, B red #C76560, C orange #D97757, D purple #9277B2, E teal #4A9588, F gold #B49045. IDs retain their colors across phases; labels show acting/waiting/paused. Only the scheduler lock holder may be acting. The preview exposes Slipstream.setAgents([{id,color,status,x,y}]) and shows B waiting and C paused beside the primary blue cursor. Pass monitor-mapped positions from the harness; the demo adds no desktop input. Stop hides all cursors.

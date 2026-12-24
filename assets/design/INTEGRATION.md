# Claude integration / revision 2

## Visual structure

| Element | Size / behavior |
|---|---|
| Text composer | 298 × 42 DIP, 23 radius, gray #3C3F41; no logo inside the bar |
| Voice mode | 56 DIP glass bloom, 64 DIP hit area; composer hidden and inert |
| Task pill | Fit content, 32 DIP height, max 280 DIP; below text bar or bloom |
| Optional usage | Fit content, 30 DIP height; display only real harness usage |
| Notes | Fit content, max 224 DIP, 8 × 11 DIP padding, 12 radius |
| Compact controls | 32 DIP minimum; touch mode 44 DIP; visible stop glyph has a larger native hit region |
| Placement | 24 DIP work-area margin; notes 12 DIP from subject, never over protected targets |

The primary mark is the original five-lobed glass bloom with a swept S-like center. Use mark.svg for full-color UI, mark-mono.svg for flat contexts, app-icon.svg / app.ico for desktop packaging. logo-render.png is a high-detail alternate; its transparent margins and optical weight differ. Do not swap it into the compact control without sizing it optically. The SVG is the canonical editable animation source.

## Native wiring

1. Copy selected design assets into the existing ui/ tree. Keep Python harness, scheduler and drivers unchanged. Merge OverlayResources.xaml; build the native controls around its geometry and tokens.json. CSS/JS provide the executable visual reference; they are not a new harness.
2. Consume authenticated local IPC events. Track **mode**, **micEnabled** and **task phase** independently. Voice can remain active while the task is observing, acting or verifying. Voice mode must remove the text input from hit testing and focus traversal, not merely lower its opacity. Text mode must hide the bloom control.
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
| Speech | RMS 0–1, smoothed attack/release; bloom stretches ≤4.5%, compresses ≤1.8%, rotates ≤1.4°; core shifts <1 DIP | 65 ms attack / 180 ms release |
| Speech stalls | Target amplitude falls to zero; no invented idle voice pulse | 240 ms stale threshold |
| Status changes | Short crossfade, content-fitted pill | 140 ms |
| Note appears | Fade / rise 5 DIP; fit background to copy | 380 ms |
| Pointer moves | Interpolate newest validated position; labeled trail-free cursor | 220 ms |
| Confirmed click | One restrained expanding ring | 340 ms |
| Annotation | Arc-length reveal of a round-ended path | 720 ms |
| Stop / human takeover | Cancel scheduled motion; freeze pointer and clear rings immediately | no delay |

For WPF use the supplied paths and gradient brushes; layer an inner light wash for glass. Update transform scalars on CompositionTarget.Rendering with exponential smoothing: level += (target − level) × (1 − exp(−dt/tau)). tau is attack when rising, release when falling. Clamp voice values; only derive them from explicitly enabled speech input. The demo exposes Slipstream.setVoiceLevel(level), setMode, setPhase and setMotionScale. Speech simulation remains in preview code only.

Respect Windows animation settings plus an app Reduce motion preference: static bloom, immediate final positions, no ring, no interpolation. Keep state feedback. Use UI Automation names, visible focus and keyboard access to the task menu. Do not announce every animation frame. Increase hit areas in touch mode without inflating the optical mark.

## References and boundaries

The user supplied the Skydive launch logo graphic and screenshots of its compact text composer and collapsed voice blossom with pills. These informed proportions, glass material and placement. Slipstream retains its own swept center and editable silhouette. https://openai.com/index/meet-skydive/ was consulted for interaction behavior. Screenshots do not establish duration, easing or audio response; the timing above is authored, not measured or an exact Apple/Skydive match.

This package installs nothing and grants no persistent access. Show Slipstream's real data sharing and retention policy at setup; do not copy Skydive's privacy claims. Native WPF compilation, IPC and desktop safety checks remain in Claude's build.

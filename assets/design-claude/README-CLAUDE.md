# Slipstream for Claude / v3

Start with START-HERE.md and INTEGRATION.md. Revision 3 replaces the custom blue glass logo and cool palette with the Claude starburst, terracotta accents, ivory controls and warm charcoal neutrals. The compact layout, independent input/task states and smooth motion remain.

preview.html contains the motion lab; everyday.html contains only the everyday interface. Both are offline simulations. Voice motion gently scales the entire Claude mark without changing its geometry. Tokens, SVG sources, browser code, WPF starter resources, PNGs and Windows ICO exports are included.

Name: brand.json. Palette/motion: tokens.json. Logo source and credit: BRAND-SOURCES.md. Native wiring: INTEGRATION.md. Checks: VALIDATION.md. No software or extension was installed and the existing app was not changed.

## Agent colors and glass composer

The text composer keeps frosted glass: warm ivory at 78% opacity, 24 DIP backdrop blur, a fine translucent edge and a restrained inner highlight. Use an opaque ivory fallback when transparency is disabled or unsupported. WPF requires a host-native backdrop implementation; these browser styles are the visual reference.

Agent identities stay distinct from Claude branding: A blue #5686C4, B red #C76560, C orange #D97757, D purple #9277B2, E teal #4A9588, F gold #B49045. IDs retain their colors across phases; labels show acting/waiting/paused. Only the scheduler lock holder may be acting. The preview exposes Slipstream.setAgents([{id,color,status,x,y}]) and shows B waiting and C paused beside the primary blue cursor. Pass monitor-mapped positions from the harness; the demo adds no desktop input. Stop hides all cursors.

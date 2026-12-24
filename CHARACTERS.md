# Make your own Slipstream characters

Slipstream plays a small pixel scene above each reply. Any PNG that follows this page and sits in this folder joins the shuffled mix. One or a few added while the bar is open play on the next replies:

`C:\Users\<you>\.skydive-harness\characters`   (make the folder if it is not there)

## Size

| | |
|---|---|
| One frame | **144 wide x 36 tall**, in art pixels |
| File | One PNG, frames stacked **top to bottom**, no gaps or borders |
| Whole sheet | 144 x (36 x number of frames). 48 frames = **144 x 1728** |
| Speed | 12 frames a second. End the file name in `15fps` to change it, such as `dash-15fps.png` (1 to 30) |
| Frames | 24 to 60 works best (2 to 5 seconds). At most 120 |
| On screen | Each art pixel is a 2 x 2 block, so 288 x 72 at normal size |
| Lower size | 145 wide x 24 tall per frame also works, such as 145 x 1152 for 48 frames |
| Bigger files | Exact enlargements are fine: 288 x 72, 576 x 144 or 1152 x 288 per frame (290 x 48 for the lower size). Up to 8 MB and 24 million pixels |

A sheet of any other size is skipped. `assets/characters/example-dash.png` in the project is a working sample.

## Look

- **Background fully transparent.** Not white, not black, not a checkerboard.
- **Hard pixel edges.** No blur, no smoothing, no half-see-through pixels, no gradients.
- **Bottom row is the floor**: the top edge of the reply. Feet stand there.
- A standing character reads best 16 to 28 pixels tall, 12 to 24 wide. Use the rest of the width for movement, beams and effects.
- The bar can be light or dark behind it. Give pale parts a dark outline.
- Make the last frame lead back into the first, because it loops. A short slide in and out is added for you.
- No text and no watermark.

Slipstream's own colours, if you want it to match: orange `#D97757`, dark orange `#94513B`, cream `#FBF1E4`, dark `#2C221E`, blue `#6FAECC`.

## Prompt to paste into another AI

Image makers usually get exact sizes and frame-to-frame movement wrong. An AI that can **write and run Python** does much better.

> Write and run Python (Pillow) that draws an animated pixel-art sprite sheet and saves it as a PNG.
> Each frame is exactly 144 x 36 pixels. Make 48 frames, stacked top to bottom with no gaps, so the file is exactly 144 x 1728, RGBA.
> The background is fully transparent (alpha 0); every drawn pixel is fully opaque (alpha 255). No anti-aliasing, blur, gradients, text or watermark.
> It plays at 12 frames a second and loops, so frame 48 leads into frame 1. The bottom row of each frame is the floor.
> Characters are 16 to 28 pixels tall with a 1-pixel dark outline and a palette of at most 16 colours.
> Scene: **[describe it: who, what they do, how it builds up, the big moment, how it ends]**
> Use big, readable poses and one clear idea: a short build-up, one fun moment held for a few frames, then a settle.
> Before you finish, check in code that the size is 144 x 1728 and that the corners are transparent, and show me an 8x enlarged preview of six frames.

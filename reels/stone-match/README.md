# Stone Match reels

A template for the Grampone Stone Atelier "Stone Match" Instagram Reel series:
a cabinet swatch, the stone that goes with it, and a pencil sketch of a kitchen
that fills in with both.

## Render an episode

    pip install numpy opencv-python-headless pillow scipy   # once; ffmpeg must be installed
    python3 render.py episodes/01.json
    python3 verify.py episodes/01.json

`render.py` writes `out/<output>.mp4` (1080x1920, 30 fps, H.264 + AAC) and
`out/<output>_cover.png`. `verify.py` writes stills, a contact sheet and a
safe-zone frame to `out/check/` and prints the checks.

Useful while adjusting:

    python3 render.py episodes/01.json --still 0 --still 9      # single frames
    python3 render.py episodes/01.json --still 11 --safe         # with the safe-zone overlay

## Make a new episode

1. Copy `episodes/01.json` to `episodes/02.json` and put the new images in `assets/ep02/`.
2. Change the values:

| Key | What it is |
| --- | --- |
| `episode` | Number shown in the "Stone Match No. 02" corner label |
| `hookText` | First-frame text, e.g. `"white oak cabinets?"` |
| `answerText` | Written in when the slab arrives |
| `cabinetName`, `hardware` | Label next to the cabinet swatch ("walnut", "+ brass") |
| `cabinetSwatch` | Photo of the cabinet door, upright |
| `stoneName`, `stoneType` | Label next to the stone swatch |
| `stoneImage` | Photo of the slab, landscape |
| `kitchenRender` | The finished kitchen on the paper background, 953x1517 or the same shape |
| `kitchenSketch` | The same kitchen as line art: dark lines on white, same size as the render |
| `tagline` | Closing line; it breaks after the first comma |
| `music` | Music bed, any format ffmpeg reads |
| `output` | File name for the mp4 and cover |

3. Optional keys. Leave them out and the renderer works them out itself:

| Key | What it is | If left out |
| --- | --- | --- |
| `kitchenFillMask` | White where the render is coloured in, black where it stays line art | Taken from the render: anything clearly coloured or darker than paper |
| `lineTiming` | 16-bit image: when each line pixel is drawn (0 = first, 65000 = last, 65535 = never) | Strokes are drawn one after another, top-left first |
| `fillTiming` | 16-bit image: when each filled pixel appears | Each region fills in turn, top to bottom, as a soft wipe |

The automatic versions have not been tried on a second kitchen yet, so look at
the first render of a new episode before posting it.

## What is fixed across the series

Timing and layout are constants at the top of `render.py` (`T_*`, `KITCHEN_*`,
text sizes, safe zones). Text and the logo stay out of the top 220 px, the
bottom 420 px and the right 140 px of the lower half; `verify.py` checks every
frame.

## Audio

`make_audio.py` synthesises the music bed (`assets/audio/bed.wav`) and all the
sound effects from sine tones and filtered noise. Nothing is sampled, so there
is nothing to license. The bed is set to about -18 LUFS. To use other music,
point `music` at the file; you can also replace the sound inside the Instagram
app when posting.

## Where episode 01's images came from

No source project or original images existed for episode 01, only the exported
MP4. The swatches, pencil, wordmark, line art, finished kitchen and the
draw/fill timing were recovered from that video's frames, so they are at video
quality. Original photos and the original kitchen render would look sharper;
drop them into `assets/ep01/` under the same names to use them.

The handwriting font is Reenie Beanie (SIL Open Font License), in `assets/fonts/`.

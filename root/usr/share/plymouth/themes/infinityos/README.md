# Infinity OS Horizon

## Plymouth

The six-second intro uses the website's `public/horizon-intro.mp4` (SHA-256
`1ba8c191540024dbe60c4efbbd5c0df2ce7b7b465af63a4c4e66ca6f85323983`).
From the OS repository, regenerate the indexed PNGs with FFmpeg using
`scripts/render-plymouth-intro ../www/public/horizon-intro.mp4`.

Plymouth loads `boot-0.png` through `boot-179.png` before playback, runs at
30 fps and holds the last frame. The first 60 frames contain the horizontal
flare in a 700×32 strip. The remaining 120 use a 700×240 strip. Both crops
share the same centre and width. The script follows the website's preloader
sizing in logical pixels, up to 700 pixels wide. Boot needs no video decoder.

The infinity-updater RPM ships the frames with the script and regenerates
the initramfs after installation.

## GTK Live welcome

User-provided Horizon animation, supplied 2026-11-08 as
`infinityos-boot-horizon-frames.zip` (1280×720, 180 frames at 30 fps).
The GTK Live welcome page uses separate 480×270 RGBA frames.
Playback is 15 fps, once, holding frame 89.

Conversion from the supplied PNG sequence:

```sh
ffmpeg -framerate 30 -i input/frame-%03d.png -vf "$(cat horizon-filter.txt)" output/frame-%03d.png
```

Use separate input/output directories, then rename output frames 001–090 to
`horizon-0.png`–`horizon-89.png`. Alpha is the maximum RGB channel; RGB is unpremultiplied by that alpha.
This preserves the glow on black without dark fringes on light backgrounds.
The black background becomes transparent so
that the logo blends with the welcome page.

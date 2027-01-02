# Infinity OS Horizon

## Plymouth

The three-second boot animation uses the website's six-second `public/horizon-intro.mp4` (SHA-256
`c73841cafabb41a4387fcd6479ad5e9006d39ef372d44dbc7e658835f83f0dac`).
From the OS repository, regenerate the indexed PNGs with FFmpeg using
`scripts/render-plymouth-intro ../www/public/horizon-intro.mp4`.

Plymouth loads `boot-0.png` through `boot-179.png` before playback, targets
60 fps and holds the last frame. It catches up to the elapsed boot time if
rendering falls behind. The first 60 frames contain the horizontal
flare in a 700×32 strip. The remaining 120 use a 700×240 strip. Both crops
share the same centre and width. The script follows the website's preloader
sizing in logical pixels, up to 560 pixels wide. Boot needs no video decoder.

The infinity-updater RPM ships the frames with the script and regenerates
the initramfs after installation. On installed EFI systems it then refreshes
the matching `/boot/efi/os` copies used by rEFInd and the signed GRUB menu.
On a tight EFI partition, the updater and kernel install hook reclaim room for
the next kernel by trimming older verified duplicates. The newest kernel and
one fallback stay on EFI, including the running kernel. All installed kernels
and their images stay in `/boot`.

## Live welcome

Chroma draws its own light trails and logo in `installer/beta/welcome.py`.
The retired GTK welcome used frames derived from the user-supplied
`infinityos-boot-horizon-frames.zip` (2026-11-08). The conversion recipe
and filter are preserved with that implementation in Git history.

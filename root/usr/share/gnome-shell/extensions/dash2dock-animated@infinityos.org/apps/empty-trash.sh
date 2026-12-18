#!/usr/bin/sh
# Use the same confirmation and mounted-volume handling as GNOME Files.
exec gdbus call --session --dest org.gnome.Nautilus \
    --object-path /org/gnome/Nautilus/FileOperations2 \
    --method org.gnome.Nautilus.FileOperations2.EmptyTrash true '{}'

// Return the files for the dock popup, or open an empty folder in the file manager.
export async function folderItemsOrOpen({ items, prepare, refresh, open }) {
  if (!items()) await prepare();
  let files = [...(items() || [])];
  if (!files.length && refresh) {
    await refresh();
    files = [...(items() || [])];
  }
  if (!files.length) {
    await open();
    return null;
  }
  return files;
}

// Items are returned in the order the fan opens, starting at the dock.
export function downloadsFan(files, openFolder, iconSize, scale, roomForSteps) {
  const step = iconSize + Math.max(8 * scale, iconSize * 0.35);
  const fileCount = Math.max(0, Math.floor(roomForSteps / step));
  // Keep the newest files when space is tight, with their existing visual order.
  const visibleFiles = [...files].sort((a, b) => a.index - b.index).slice(0, fileCount);
  return { items: [openFolder, ...visibleFiles.reverse()], step };
}

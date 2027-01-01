// The RPM publisher offsets the stable release and appends the run number
// again for beta builds. The original image may predate many desktop updates.
export function desktopBuild(release) {
    const beta = release.match(/\.infinityos\.(\d+)\.beta\.\d+$/);
    if (beta)
        return {number: beta[1], channel: 'Beta'};
    const stable = release.match(/^(\d+)\.fc\d+$/);
    if (stable && Number(stable[1]) > 10000000)
        return {number: String(Number(stable[1]) - 10000000), channel: 'Stable'};
    return {number: release, channel: ''};
}

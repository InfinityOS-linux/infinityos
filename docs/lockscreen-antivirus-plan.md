# InfinityOS lock-screen antivirus scheduling

Automatic scans run in an installed user session. Manual scans remain available on demand, including on battery. Signature updates keep their own schedule.

## Scheduling rules

| Event | Automatic scan behavior |
| --- | --- |
| Locked on battery or power status unknown | Wait. No file discovery, engine startup, spinner or sleep inhibition. |
| Locked on external power with work due | Wait 60 seconds of uninterrupted eligibility, then begin one incremental pass. Short locks cost no directory walk. |
| Unlock, unplug, lose power information or suspend | Stop immediately, including during preparation. Preserve progress, release sleep inhibitors and restore normal dimming. |
| Lock again on external power, or plug in while still locked | Resume unfinished work after 10 seconds of stable eligibility. New work still uses the 60-second delay. |
| Finish successfully | Record completion and wait at least 24 hours before another automatic pass. Repeated locks, reboots and signature updates do not reset this interval. |
| Stay locked beyond the deadline | Recheck eligibility at the deadline. Never wake the computer for a scan. |
| Manual scan requested | Save automatic progress, then give the manual scan exclusive use of the engines. A successful manual scan with both engines covering the full automatic scope can satisfy the daily schedule. Quick or custom scans cannot. |
| Automatic scans disabled | Stop work and timers. Retain the checkpoint until re-enabled. An explicit Cancel discards the pending pass and suppresses restart during the same lock. |
| Scanner unavailable, scan failure or incomplete coverage | Save unfinished work. Retry after 15 minutes, then 1 hour, then at most once every 6 hours while eligible. Never report success for a failed pass. |

The interval is measured from successful completion, including an incremental check that finds no work. A completed scan with detections also starts the interval. Keep the threat alert visible until reviewed. The trade-off is that files added just after completion may wait until the next eligible daily scan. This feature does not provide real-time protection.

## Implementation

1. **Centralize eligibility in the monitor.** Reconcile the current session’s lock state, user preference, suspend state, power source, active job and deadline in one place. Read [UPower OnBattery](https://upower.freedesktop.org/docs/UPower.html) at startup, watch changes and service restarts, and refresh after wake. Use [logind’s session state](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.login1.html) and GNOME lock events for this session only. Ignore duplicate events. Invalidate pending timers immediately on a disqualifying change. Check eligibility again before opening directories, starting engines or resuming workers. Never allow a UI Resume command to bypass these rules.
2. **Own the job before preparation begins.** Allocate a distinct job object before starting the background thread. Make target discovery interruptible and save its pending directories. Guard progress and completion callbacks by job identity so an old worker cannot overwrite a newer scan. Keep the existing paths, exclusions, low priority and automatic file-size limit.
3. **Save real progress.** Extend the per-user SQLite index with one pending automatic job, its discovery queue, targets, per-engine results and last successful coverage time. Stop the engine process on pause and flush completed verdicts to disk. A partial YARA batch of up to 128 files may need to run again. After a restart, continue from the saved queue. Repeat only unfinished work or work invalidated by file changes, exclusions or updated signatures. Revalidate each pending target before use. Store the engine versions actually used and never mark a failed, missing or interrupted check as verified. Keep threat records separate from clean cache entries.
4. **Schedule the next pass.** Persist a dedicated UTC completion timestamp. Do not infer full coverage from the old generic last-scan field. Use monotonic time for short delays. At each due pass reuse valid cache entries, prioritize the existing high-risk locations and process only files requiring checks. Keep incomplete passes resumable across the daily deadline. Check engine exit status and coverage before recording success.
5. **Explain the state.** In [InfinityConfig Security](../packages/infinity-config/root/usr/share/infinityos/config_security_page.py), keep one toggle, show the last successful automatic scan and next eligibility, and distinguish waiting for power, paused, scanning, complete, and incomplete. In the [lock-screen widget](../root/usr/share/gnome-shell/extensions/infinity-security@infinityos.org/extension.js), animate only during actual work and prioritize unresolved threats. Release both the session and logind inhibitors when inactive. Provide English and Polish text. Never display file paths on the lock screen.

## Acceptance checks

- With a simulated clock and power service, lock on battery, unplug during the delay, during discovery and during each engine, and plug back in while locked and unlocked. Confirm no automatic file work on battery and no stale sleep inhibitors.
- Unlock at 35%, lock again and verify the same pending targets and completed engine results. Repeat after two hours, memory pressure, logout, reboot and a monitor restart. With unchanged files and signatures, completed work must not repeat.
- Complete at 14:00, lock repeatedly before 14:00 tomorrow and verify zero directory walks or engine launches. Verify exactly one eligible run after the deadline, even with duplicate GNOME and logind events.
- Change a file, an exclusion and one engine’s rules while paused. Verify only affected work is invalidated and detections remain visible. Exercise missing engines, nonzero error exits, manual scans, cancellation and rapid lock/unlock cycles.
- Confirm behavior on a laptop with real AC transitions and on a desktop. Check suspend, wake, dimming, status text and CPU/disk inactivity after pause. Run the existing backend, Security page and GNOME extension suites with the new regression cases.

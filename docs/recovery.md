# Infinity OS recovery

System package updates are downloaded during the normal session. Restart when ready:
DNF installs the prepared transaction before the desktop and ordinary services start.
A required Btrfs recovery point is created immediately before installation. If the
backup fails, installation does not start. InfinityUpdater shows failures and their
log, and allows another attempt after reboot.

A complete recovery point contains the root filesystem and `/var`, either as one
root snapshot or as a matched pair when `/var` is a separate subvolume. `/home`
must be mounted separately; unsupported layouts stop the backup before updating. It does not
include `/home`, EFI firmware, device firmware or the EFI system partition. It is
not a substitute for an external backup against disk failure.

## Desktop management

Open **InfinityConfig → Backups** to list recovery points with their dates,
descriptions and completeness. Refresh requires administrator authentication.
Delete asks for confirmation and removes both the root snapshot and its `/var`
companion. Active/default boot snapshots are protected; incomplete leftovers from
a failed deletion remain listed so deletion can be retried. Creating and restoring
backups remain offline through the boot menu.

## Restore

1. Restart and select **Backups** in the Infinity OS boot menu.
2. Find a snapshot whose description begins **System + /var**.
3. Choose **r**, enter its number and type **RESTORE**.
4. The tool first saves the current system and `/var`. It prepares writable copies
   of the selected root and `/var`, then switches the default Btrfs root. The new
   root's mount table refers to its matching `/var`; `/home` remains unchanged.
5. Press Enter to restart. The previous root and service data are retained.

Older root-only snapshots cannot restore `/var`, so the new restore command refuses
them. A snapshot is also refused if its required `/var` companion is missing or writable.
Nested subvolumes below `/var`, including systemd machines and portables, are saved
as read-only companions and restored with their original subvolume layout. They
are deleted together with their recovery point. Interrupted captures are marked
incomplete. Separate filesystems mounted below `/var` must still be handled before
creating a complete backup.

## Automatic retention

InfinityOS checks available Btrfs space before and after each capture, five
minutes after boot, and every 15 minutes while running. InfinityConfig shows
the current limit and available space. This is a count policy, not a byte
quota. Btrfs shares data until files change.

| Available space | Automatic recovery points |
| --- | --- |
| Below 10 GiB | 1 |
| 10 to below 25 GiB | 2 |
| 25 to below 50 GiB | 3 |
| 50 GiB or more | 5 |

Cleanup recognizes automatic pre-update and pre-restore descriptions from
older installations too. It deletes the oldest eligible complete pairs first,
including nested companions, waits for Btrfs and rechecks available space.
It preserves the latest complete automatic point, the selected restore source,
manual captures, important snapshots, active and default roots and writable
restored roots. Protected points can temporarily exceed the limit. New
captures use paired cleanup instead of Snapper's independent number policy.
If less than 5% of the filesystem or 2 GiB (whichever is smaller) remains
after cleanup, capture stops and reports the shortfall. No offline transaction
is installed without a new recovery point.

## Tests

Run `tests/test_recovery_btrfs.sh` only in a disposable privileged Fedora container
with `snapper` and `rpm-build`. It creates a sparse temporary Btrfs disk, installs
and updates a real fixture RPM through DNF offline mode, executes the production
restore function, and checks system data, `/var`, and preserved `/home` data.
The service manager is stubbed to prevent rebooting the container host. This test
does not verify a real EFI boot, physical storage failures, or application-specific
migration of databases between versions.

## Polski

Aktualizacje pakietów systemowych są pobierane w działającej sesji i instalowane po
restarcie, przed uruchomieniem pulpitu. Przed instalacją powstaje obowiązkowa kopia
systemu i `/var`. Błąd kopii zatrzymuje aktualizację.

Aby przywrócić: w menu rozruchowym wybierz **Backups**, znajdź kopię **System + /var**,
naciśnij **r**, podaj numer i wpisz **RESTORE**. Następnie uruchom ponownie komputer.
Przywrócone zostają system i dane usług w `/var`; pliki w `/home` zostają zachowane.
Stare kopie obejmujące tylko system nie nadają się do takiego przywracania. Kopia na
tym samym dysku nie chroni przed awarią dysku — ważne pliki kopiuj także poza komputer.

W **InfinityConfig → Kopie zapasowe** możesz odświeżać listę migawek, sprawdzać
ich daty, opisy i kompletność oraz usuwać je po potwierdzeniu. Operacje wymagają
uwierzytelnienia administratora. Usunięcie obejmuje system i przypisaną kopię `/var`;
aktywne migawki są chronione. Tworzenie i przywracanie pozostają w menu rozruchowym.


System sprawdza miejsce przed i po utworzeniu kopii, pięć minut po starcie
i następnie co 15 minut. Poniżej 10 GiB utrzymuje jedną automatyczną kopię,
od 10 GiB dwie, od 25 GiB trzy, a od 50 GiB pięć. Kopie ręczne i chronione
są poza limitem. Jeśli po sprzątaniu pozostaje mniej niż 5% miejsca lub 2 GiB
(obowiązuje mniejsza wartość), tworzenie kopii zatrzymuje się i system podaje,
ile miejsca trzeba zwolnić. Limit liczby kopii nie gwarantuje stałego zużycia
miejsca na dysku.

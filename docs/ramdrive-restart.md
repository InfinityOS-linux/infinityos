# RAMDrive power-off and restart choices

When RAMDrive contains files, GNOME's Power Off and Restart confirmations appear in the center of the active monitor with two actions.

- **Remove & Power Off** or **Remove & Restart** removes the current user's RAMDrive contents, then resumes the requested power action.
- **Save files** moves the contents to **Saved Files** on the user's configured Desktop, then resumes the requested power action.

Existing saved files are retained. Colliding names receive numeric suffixes. Hidden files, nested directories, and symbolic links are included. The protected RAMDrive folder and desktop shortcut remain in place. A failed operation or remaining files stops confirmation and displays an error. The countdown pauses while a choice is pending. Escape cancels before an operation starts. Closing the request or disabling the extension during an operation prevents the pending power action from continuing afterward.

The dialog retains GNOME's update checkbox, application inhibitors, and other-session information. The prompt applies to GNOME power-off and restart requests for a RAMDrive that contains files. The session guard displays a warning when desktop extensions are disabled.

The file operation runs as the current user. Saved Files must be outside RAMDrive and cannot be a symbolic link. On partial failure, already moved files stay in Saved Files and remaining files stay in RAMDrive. The power action stays blocked.

Validation covers filesystem moves and failures in temporary directories, restart ordering and teardown in JavaScript tests, and the real GNOME 51 dialog in the disposable Shell smoke session. Native tests replace the final reboot callback and file operation so they never reboot the runner or touch user files.

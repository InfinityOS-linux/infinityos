# AI in InfinityConfig

The **AI** section has two pages. **Local models** manages on-device models.
**Online models** shows hosted accounts installed through InfinityApps. It
checks for provider changes every two seconds. If no provider is installed,
the page offers to open InfinityApps and keeps the current selection.

Account controls use the provider CLI, without reading or storing credentials.
Login opens Infinity Terminal; Refresh retrieves the resulting account status.
Logout asks for confirmation. Model selection for hosted providers opens their
terminal, where `/model` lists the models available to that account.

Codex uses the documented app-server account, rate-limit and usage endpoints.
Quota percentages are remaining portions of the provider's time windows, not
invented token balances. Older clients can omit usage data. Claude exposes auth
status through its CLI; its usage link opens the provider's account page because
there is no documented equivalent quota endpoint in its CLI.

### Codex filesystem access

In **AI > Online models > Codex > Filesystem access**, choose a project folder or a mounted
drive. Review the list, then choose **Save and restart InfinityTerminal**.
This closes every terminal tab and stops running commands. The user service
starts in the background with the pinned Codex tab selected. InfinityConfig
waits for the launcher to read the settings. Sign-in and workspace trust
prompts still apply. Normal terminal starts keep their usual default tab.

The per-user list lives in `$XDG_CONFIG_HOME/infinityos/codex-folders.json`
(default `~/.config/infinityos`). The launcher passes each available directory
as a separate `--add-dir` argument. It skips read-only or missing folders,
changed filesystem IDs and redirected paths. After mounting a disconnected
drive, save and restart again. If its filesystem ID changed, select it again.
Removing a folder revokes the extra grant on restart. Existing workspace
permissions, Linux permissions and Codex policies still apply. Running
`codex` directly in a shell uses the CLI's own configuration.

### Local models

Use **Download Center** to browse the featured models or search public Hugging
Face repositories. Select a single GGUF file. Recommendations use approximate
RAM and GPU memory budgets. Architecture support depends on Ollama.

Switch freely between **My Models** and **Download Center** during a download.
The Download Center tab shows progress. Return to it to pause or cancel without
losing your search. Only one download runs at a time. When the import finishes,
your library updates automatically and you stay on the tab you chose. With
Local Models open, changes made in Ollama appear within a few seconds.

**Download folder** defaults to a temporary cache. Choosing a custom folder
keeps the original GGUF there after import. Changing the folder applies to new
downloads. Paused downloads resume in their original folder after an app restart.
Reset returns to temporary downloads and leaves existing files alone. Allow
space for both the file and Ollama's imported copy. Downloads use pinned
revisions, check the file size and SHA-256, and never run repository code.

**My Models** reads the local Ollama inventory. Importing or downloading leaves
the selection alone. Choose **Set active** to validate the model with OpenCode
and select it for new sessions. Adjust context, response length and temperature
under **Settings**. Deactivate keeps files. Removing a model affects all users
of that Ollama service. Quit sessions using it first.

#### Inference engine

Choose **Ollama** (default) or **llama.cpp** above the model list. This choice
applies to your next local tabs, including the pinned tab. Open tabs keep running
on their current engine. When switching to llama.cpp, InfinityConfig checks the
active model before saving the change. You can always switch back to Ollama.

Both engines use the Ollama library for downloads, import, removal and storage.
The Ollama service must be running to look up models. llama.cpp reads the same
GGUF directly from the current library. It requires a readable, single-file text
model and uses its embedded chat template. Ollama-specific prompts, adapters and
vision projectors are not applied. The launcher looks for a local `llama-server`
or the server bundled with Ollama. If none is installed, InfinityConfig offers
to update the runtime with administrator approval.

In **Settings**, each engine keeps its own context, output and temperature.
llama.cpp also offers CPU threads (zero uses the runtime default) and GPU offload
(automatic, CPU only or all layers). GPU acceleration requires compatible
hardware and a supporting build. The model can cap the actual context size.
Leave room for OpenCode's instructions and tools. Small contexts may fail even
if the model loads. llama.cpp settings follow the GGUF digest across moves.

Tabs using the same model, path and llama.cpp settings share a local server.
It listens on loopback with a temporary API key and exits about five seconds
after the last tab closes. Different settings or engines can require separate
memory while earlier tabs remain open.

#### InfinityTerminal and permissions

**Open in Terminal** loads the model on that row with the selected engine, then opens a new
InfinityTerminal tab with OpenCode using that exact model. You can try another
download without changing the active model or pinning preference. If the
model fails to load, the launcher stops and reports the error.

The existing pinned selection lives in `~/.config/infinityos/local-ai-model`.
Turning pinning off renames the marker to `local-ai-manual`. InfinityTerminal
then offers manual launch through **Open in Terminal**. The pinned tab starts
the agent on first focus. Existing sessions keep their selection.

InfinityOS checks npm for stable OpenCode 1.x updates shortly after desktop
login and every 12 hours while signed in. The per-user service updates the
copy installed by InfinityOS in `~/.local`, including the previous 1.19.5
install with a local model selected. It checks the new executable before
swapping it in. Existing tabs keep running and new tabs pick up the update
without an upgrade prompt. If the check or download fails, the current
version stays in place. To stop automatic checks for your account, run
`systemctl --user mask --now infinity-opencode-update.timer`.

Under **Launcher → OpenCode permissions → Manage**, choose **Ask**, **Allow**
or **Deny** for editing files, shell commands, access outside the project,
fetching pages and searching the web. **Ask for everything** resets the five
controls. Use **Save permissions** to apply them to new local sessions,
including EDIT tabs. The rules are per user and shared by all local models.
Until you save rules, normal tabs ask for each of these actions and the explicit
EDIT shortcut allows edits and access outside the project. A damaged permission
file disables all five actions until you save valid rules.

These are OpenCode tool settings. Shell commands can also read and change files
and use the network. Keep shell commands on **Ask** or **Deny** if you want to
review or block them. Your hosted accounts are unaffected.

When Local Models opens, after settings changes, and before InfinityUpdater
prepares system package updates, the current user’s obsolete InfinityConfig
presets are checked against the retained Ollama definition. Cleanup requires
matching weights and matching model instructions apart from the three tuning
parameters. Active, running and open terminal models are kept. Originals and
imports are never automatically deleted. Older updaters first gain this check
after installing the new packages.

Storage changes copy **all** Ollama models to an empty folder owned by the desktop
user and accessible to the `ollama` service account. A folder on a mounted data
disk is suitable; a private home directory may block service access. Administrator
authentication is required. Finish any prompts first. The service stops during
the copy, which interrupts in-flight requests. The switched service must report
the same model names and digests before the move succeeds. Your active selection,
tuning and pinning are kept. Models load into memory again on the next request.
Original files stay in place. A failed switch restores the previous service
override. This action requires the standard system service running as `ollama`.
The selected folder is shared with the Ollama service group.

All new controls have English and Polish text selected by the system locale.

## Verification

Run `xvfb-run -a dbus-run-session -- scripts/test-infinity-delta source` in Fedora
with GTK4 and PyGObject installed. Tests use simulated provider replies, temporary
model selections and mocked service operations; they do not log out real accounts,
download weights or move the host's model directory.

Protocol references:
- https://developers.openai.com/codex/app-server
- https://code.claude.com/docs/en/cli-reference
- https://docs.ollama.com/api/create
- https://docs.ollama.com/faq
- https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md

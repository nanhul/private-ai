# Local AI for private email

This Windows deployment connects a local Ollama model to Thunderbird through an authenticated MCP server. The companion interface provides chat, permissions, action review and execution. Open WebUI is optional.

## Project layout

Runtime modules live in `private_ai/`. Evaluation and maintenance commands live
in `tools/evaluation/` and `tools/maintenance/`. Run these commands from the
project root with `python -m tools.<group>.<command>`. Windows launch scripts
and their Python entry points remain at the root.

## Start

From this directory, run:

```powershell
.\start-all.ps1 --webui
```

For a one-click Windows launch, create the desktop shortcut with
`.\install-desktop-shortcut.ps1`. If you installed an earlier shortcut, run
the installer again to update it to the visible console launcher. Double-click
**Private AI** on your desktop to start the services and open the companion.
The console shows the current startup step, elapsed time and a progress bar.
The bar tracks startup steps, and the time limit shown is a maximum wait for
that step. The browser opens only after the
listener is linked to the newly started supervisor. If port 8765 is occupied,
the launcher offers an alternate loopback port. Choose it only if you intend
to start another instance. Open WebUI is also started when its `.webui-venv`
installation is present.
Keep the console open while Private AI is running. Press Ctrl+C to stop the
services this launcher started. If startup fails, the console shows the
reason and waits for Enter before closing. Use `-WhatIf` on the installer to
preview its destination.

Omit `--webui` for the companion interface alone. Open [the companion](http://127.0.0.1:8765) or [Open WebUI](http://127.0.0.1:8088). Use the admin token to unlock the companion. Credentials are protected with Windows DPAPI for the current Windows user. If needed, `python -m tools.maintenance.credentials --show` displays the three setup tokens in your local terminal without creating a plaintext file. Create the first local Open WebUI administrator account if using WebUI. Select the local model and Private AI tool server in WebUI. Review staged actions in the companion.

Press Ctrl+C in the launcher to stop the services it started. Existing healthy
Ollama services are reused. The dedicated Ollama instance uses port 11435 and
leaves the usual port 11434 alone. For a terminal launch, use
`.\start-all.ps1 --assistant-port 8767` to select an assistant port explicitly.
When using an alternate port, set the same port in Thunderbird's bridge options
and in any external MCP client configuration. Restore 8765 there when returning
to the default.

## Connect Thunderbird

1. Generate `private-ai-bridge-<version>.xpi` with `python -m tools.maintenance.package_extension`. The version comes from `thunderbird/manifest.json`. In Thunderbird open Add-ons and Themes, then the gear menu and Install Add-on From File. Select the generated XPI and review the requested permissions before accepting. Regenerate and reinstall it after updating the extension source.
   If Windows prevents replacement, close the program holding the file and retry. The existing XPI is preserved on failure.
   Install the path it prints. Use `--output <path>` to choose another destination.
2. Open the extension options and enter the bridge token from your password manager or the explicit local `python -m tools.maintenance.credentials --show` command. Set the assistant port to match the launcher.
   Use **Test connection** to verify the authenticated local connection. If it
   fails, check that Private AI is running, the port matches, and the saved
   token is the bridge token. After protocol updates, rebuild and reinstall
   the XPI before testing.
3. Keep the optional provider retrieval setting off to prevent the bridge from requesting message bodies from the provider. Thunderbird cannot reliably establish whether a body is cached. Enabling this setting permits Thunderbird to contact the provider and is unsuitable for strictly local operation.
4. Ask the companion to list folders or search messages. Tag changes are staged for review. Approval locks the action and immediately attempts execution. Failed actions remain visible in the queue. If a category tag is missing, the agent can stage creation of the Thunderbird tag definition for approval. Create definitions before assigning their returned keys to messages.

New browser tabs start a fresh chat. Use **Chatverlauf** to reopen a retained
conversation, or **Neuer Chat** to start another without deleting history.
The chat shows tool activity and keeps failed turns in the conversation.
Follow-up messages sent while an answer is running wait in the browser until
the current request finishes. Review pending actions in the approval queue.
The local runtime status panel shows available hardware and model metrics.
Context headroom is an estimate based on the last reported generation;
unavailable metrics are shown as such.
The settings control for deleting all chats also deletes completed actions and
requests Open WebUI history cleanup.

The bridge uses Thunderbird APIs and the existing Thunderbird profile. Search can use metadata without reading bodies. For locally stored mbox mail, map each Thunderbird folder ID to its existing absolute mbox file path in MCP administration. Folder IDs and paths are available through the list folders tool and Thunderbird's local profile storage respectively. Only unique Message-ID matches are read, and files are opened read-only. Network drives, junctions and symlinks are rejected. This adapter currently supports mbox storage; Maildir and uncached messages remain unavailable for body reads. Do not guess paths or use a live mailbox copy as a backup.

On Windows, `python -m tools.maintenance.discover_mboxes` can match profile mbox files to bridge folders using a sample Message-ID. Run it without arguments for counts, or with `--apply` to save unique verified matches locally. The scan can take several minutes. `python -m tools.maintenance.verify_thunderbird` checks the connection and a small sample without printing mail contents.

Missing category definitions can be staged using `python -m tools.maintenance.stage_category_tags`. Review and approve them in the companion before assigning tags to messages.

For body-based searches, configure the local mbox mapping and build the local index in the companion. The index contains plaintext message content and is cleared on server restart to avoid stale references. Rebuild it when mail changes. Delete it from the companion when finished.

## Local operation and privacy

Services bind to loopback. Python services have an additional loopback-only socket guard. Ollama cloud access, WebUI cloud APIs, web search, code execution and telemetry are disabled in the launcher configuration. Browser and native-library traffic is outside the Python guard. Use an operating-system firewall for a stronger network boundary. Thunderbird continues its normal account synchronization independently.

On Windows, `python -m tools.maintenance.audit_network` samples TCP endpoints of the service process trees while running a synthetic inference benchmark. Results are saved in `data/network-audit.json`. This check excludes browser traffic, UDP and connections between samples. It cannot certify machine-wide isolation.

The SQLite database, logs, WebUI data, model files and credentials live under `data`. Restrict access to this directory and protect backups. Use disk encryption where appropriate. Avoid exposing the ports to the network. Mail content can contain instructions intended to manipulate an agent. The server validates tool arguments and requires approval for tag changes, while the model may still make mistakes.

## Models and evaluation

The default is the locally downloaded Qwen 3.5 9B Q4 model. Quantized and higher-precision candidates were tested on synthetic German and tool-use examples. The small test set is a starting point and does not establish accuracy on your mail. Benchmark scripts are included. The optional local decision classifier is disabled by default and can be enabled in the companion. Its scores are not calibrated.

```powershell
.\.venv\Scripts\python.exe -m tools.evaluation.benchmark --help
.\.venv\Scripts\python.exe -m tools.evaluation.decision_benchmark --help
```

Model downloads require network access during setup. Runtime inference uses local files. The model pull script and decision model download script are available for deliberate setup or updates. Keep model selection configurable and rerun benchmarks after upgrades.

Benchmark reports include sampled total GPU memory and summed Ollama process working sets. These measurements include other GPU activity and can miss short peaks.

Run `python -m tools.evaluation.compare_categories` to compare the reasoning model and optional classifier on the same six synthetic German examples. The report is written to `data/category-comparison.json`. This small comparison is insufficient for selecting a classifier for real mail.

## Rebuild and test

The environments and models are already present on this machine. For a fresh installation, install Python 3.12 and Ollama, then run from this directory.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
py -3.12 -m venv .webui-venv
.\.webui-venv\Scripts\python.exe -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
.\.webui-venv\Scripts\python.exe -m pip install open-webui==0.14.3
.\.venv\Scripts\python.exe -m tools.maintenance.package_extension
```

Start the launcher to make the dedicated Ollama endpoint available before pulling models with `python -m tools.maintenance.pull_models`. The optional decision model can be downloaded with `python -m tools.maintenance.download_decision` after installing its dependencies as described in that script.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --test tests/bridge.test.cjs
.\.venv\Scripts\python.exe -m tools.maintenance.smoke
.\.venv\Scripts\python.exe -m tools.maintenance.bridge_smoke
```

The smoke test uses synthetic mail and real local inference. Actual Thunderbird pairing and end-to-end testing against your accounts require installing and authorizing the extension.


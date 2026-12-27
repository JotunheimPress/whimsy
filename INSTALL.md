# Installing Whimsy V2

Whimsy V2 is a self-hosted RPG campaign app with chat scenes on the side. It
runs as a container, with **Docker** or **Podman**, on Windows, macOS or Linux.
Its own model (memory search) is CPU-only and baked into the image, so
**Whimsy itself needs no GPU**.

Whimsy V2 is a **frontend**. It keeps no game data of its own and runs on
these services, which you run next to it:

| Service | Needed for | Whimsy's setting | Default |
|---|---|---|---|
| **jp-auth** | accounts, sign-in, each player's project | `JP_AUTH_URL` | `http://jp-auth:8080` |
| **narrative_engine** | characters, personas, worlds, scenarios, campaigns, chats, memory | `NARRATIVE_ENGINE_URL` | `http://narrative_engine:7860` |
| **npc_maker** | characters and portraits for a project moved there | `NPC_MAKER_URL` | `http://npc_maker:7865` |
| **KoboldCPP** | the text model | `KOBOLD_URL` | `http://host.docker.internal:5001` |

The first three defaults are container names on ai-stack's `ai-net` network
([4c](#4c-ai-stack-linux--nvidia)), which is how they are normally run; each
has its own README. `host.docker.internal` means "this computer, seen from
inside the container". This guide covers Whimsy and KoboldCPP; the
[wiki](https://github.com/JotunheimPress/whimsy/wiki/Administration) covers
running Whimsy alongside the services.

- **Disk:** about 0.5 GB for Whimsy's image, plus your models (a chat model
  is typically 3–10 GB). The optional KoboldCPP container is another 3 GB.
- **Network during the build:** github.com, huggingface.co, pypi.org and
  deb.debian.org. Afterwards Whimsy needs no internet.
- **Time:** the first build downloads a few hundred MB and takes several minutes.

Every command below is shown for Docker. **For Podman, replace `docker` with
`podman`**: the compose files, flags and paths are the same, except for the
GPU file in [4b](#4b-koboldcpp-in-a-container-nvidia). Where Windows
PowerShell differs from macOS/Linux shells, both are given.

**Contents**

1. [Choose where the backends run](#1-choose-where-the-backends-run)
2. [Install a container engine](#2-install-a-container-engine)
3. [Get Whimsy and configure it](#3-get-whimsy-and-configure-it)
4. [Set up KoboldCPP](#4-set-up-koboldcpp): [natively](#4a-koboldcpp-natively-any-computer) · [in a container](#4b-koboldcpp-in-a-container-nvidia) · [with ai-stack](#4c-ai-stack-linux--nvidia)
5. [Start Whimsy and sign in](#5-start-whimsy-and-sign-in)
6. [Everyday tasks](#6-everyday-tasks): stop, logs, update, back up, reset a password, uninstall
7. [Without compose](#7-without-compose)
8. [Reaching Whimsy from other devices](#8-reaching-whimsy-from-other-devices)
9. [Troubleshooting](#9-troubleshooting)
10. [What was actually tested](#10-what-was-actually-tested)

---

## 1. Choose where the backends run

Whimsy's container is the same everywhere. What differs is KoboldCPP, which
wants your GPU. Find your row:

| Your computer | KoboldCPP | Section |
|---|---|---|
| **Mac** (Apple Silicon) | the native macOS build, which uses Metal | [4a](#4a-koboldcpp-natively-any-computer) |
| **Windows**, NVIDIA GPU | the native `koboldcpp.exe` (simplest), or a container with Docker Desktop | [4a](#4a-koboldcpp-natively-any-computer) or [4b](#4b-koboldcpp-in-a-container-nvidia) |
| **Windows**, AMD or Intel GPU | the native build, with Vulkan | [4a](#4a-koboldcpp-natively-any-computer) |
| **Linux**, NVIDIA GPU | a container next to Whimsy | [4b](#4b-koboldcpp-in-a-container-nvidia) |
| **Linux** with the ai-stack launcher | ai-stack's own containers | [4c](#4c-ai-stack-linux--nvidia) |
| **Linux**, AMD or Intel GPU | the native Linux build, with Vulkan | [4a](#4a-koboldcpp-natively-any-computer) |
| Backends on **another computer** | whatever that computer runs | [4a](#4a-koboldcpp-natively-any-computer), last part |

Why not always a container? On a Mac, containers run in a Linux VM that
cannot use the GPU, so KoboldCPP in a container there would be CPU-only and
very slow. On Windows, the native build is a single `.exe` and is less work
than GPU passthrough.

**How big a model?** It has to fit in your GPU's memory (VRAM), or on a Mac
in about two thirds of your RAM. Roughly, a GGUF file of up to 70–80 % of
your VRAM leaves room for the conversation: a 4–8B model at `Q4_K_M` to
`Q8_0` on 8–12 GB, up to 13B at `Q4_K_M` on 12 GB. Whimsy was developed
with Qwen3-4B-Instruct-2507 at `Q8_0` (4.3 GB). Download GGUF models from
Hugging Face.

---

## 2. Install a container engine

Pick **one** engine. You also need its **compose** tool, which starts
Whimsy from `compose.yaml` with one command.

### Windows 10 (22H2 or later) and Windows 11

**Docker Desktop**

1. Install Docker Desktop from <https://www.docker.com/products/docker-desktop/>,
   or in PowerShell: `winget install Docker.DockerDesktop`.
2. It uses WSL 2. If the installer asks, let it enable WSL, or run
   `wsl --install` in an administrator PowerShell and restart.
3. Start Docker Desktop and wait until it says it is running.
4. Check, in a new PowerShell window:
   ```powershell
   docker version
   docker compose version
   ```

With an NVIDIA GPU, Docker Desktop can also give containers the GPU (for
[4b](#4b-koboldcpp-in-a-container-nvidia)). It needs only the normal NVIDIA
Windows driver, no toolkit inside WSL. Check with
`docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi`.

**Podman**

1. Install Podman Desktop from <https://podman-desktop.io/>, or in PowerShell:
   `winget install RedHat.Podman-Desktop` (the command-line only package is
   `RedHat.Podman`).
2. Create and start the Podman machine (a small Linux VM, using WSL 2):
   ```powershell
   podman machine init
   podman machine start
   ```
   Podman Desktop offers to do this on first launch.
3. Install a compose provider. Podman Desktop's **Compose** extension installs
   one; on the command line: `winget install Docker.DockerCompose`.
4. Check:
   ```powershell
   podman version
   podman compose version
   ```

With Podman on Windows, run KoboldCPP natively ([4a](#4a-koboldcpp-natively-any-computer)).
GPU access inside the Podman machine takes extra setup that this guide does
not cover.

**Git** (to clone): `winget install Git.Git`.

### macOS 13 or later

**Docker Desktop**: install it from <https://www.docker.com/products/docker-desktop/>,
then start it and check `docker version` and `docker compose version`.
Docker-compatible alternatives such as OrbStack or Colima work the same way,
since they provide the `docker` command.

**Podman**

```sh
brew install podman docker-compose      # docker-compose is podman compose's provider
podman machine init --memory 4096
podman machine start
podman compose version
```

Podman Desktop (<https://podman-desktop.io/>) is the graphical alternative.

Give the VM enough memory: Whimsy's own models want about 1 GB, and
background removal more while it runs. For Docker Desktop, go to **Settings → Resources → Memory** and set at
least 4 GB. For an existing Podman machine, stop it and run
`podman machine set --memory 4096`.

On Apple Silicon the image builds as native `arm64`; nothing to configure.

### Linux

**Docker Engine**: follow <https://docs.docker.com/engine/install/> for your
distribution and install the Compose plugin (`docker-compose-plugin`). To use
`docker` without `sudo`, add yourself to the `docker` group and log in again:

```sh
sudo usermod -aG docker "$USER"
```

**Podman** (rootless by default; nothing needs `sudo` once it is installed):

```sh
sudo apt install podman                 # Debian, Ubuntu
sudo dnf install podman                 # Fedora, RHEL, CentOS Stream
```

Then a compose provider, either one:

```sh
sudo apt install podman-compose         # or: pipx install podman-compose
sudo dnf install podman-compose
# or Docker's compose plugin, which podman compose also uses
```

Check with `podman compose version`.

On an **immutable** distribution (Bazzite, Silverblue, Kinoite), Podman is
already installed; get `docker-compose` from Homebrew (`brew install
docker-compose`) instead of layering packages.

**NVIDIA GPU in containers** (only for [4b](#4b-koboldcpp-in-a-container-nvidia)):
install the NVIDIA Container Toolkit, following
<https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html>.

- Docker: run `sudo nvidia-ctk runtime configure --runtime=docker` and
  restart Docker. Check with `docker run --rm --gpus all
  nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi`.
- Podman: generate the device list, then check:
  ```sh
  sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml
  nvidia-ctk cdi list                   # must show nvidia.com/gpu=all
  podman run --rm --device nvidia.com/gpu=all --security-opt label=disable \
      docker.io/nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
  ```
  Bazzite's `-nvidia` images ship the toolkit already.

---

## 3. Get Whimsy and configure it

Whimsy is built together with **Muninn**, its memory package, and **Bifrost**, its
sign-in package. All three are public, under MIT. Clone them into the same folder: the
build looks for `../muninn` and `../bifrost`, next to Whimsy.

```sh
git clone https://github.com/JotunheimPress/muninn.git muninn
git clone https://github.com/JotunheimPress/bifrost.git bifrost
git clone https://github.com/JotunheimPress/whimsy.git whimsy
cd whimsy
```

(The folders must be called `muninn` and `bifrost`.)

> **Windows:** the repository forces Unix line endings (`.gitattributes`), so
> Git's usual CRLF conversion does not touch it. Keep it that way. The
> KoboldCPP start script runs inside Linux, and a `\r` at the end of a
> setting in `.env` becomes part of the value.

Copy the example settings:

```sh
cp .env.example .env                    # macOS, Linux
```
```powershell
Copy-Item .env.example .env             # Windows PowerShell
```

Open `.env` in a text editor. The settings you are most likely to change:

| Setting | What it does |
|---|---|
| `TZ` | Your time zone, e.g. `Europe/Berlin`, `America/New_York`. Timestamps on cards, chats and memories use it. Default `UTC`. |
| `WHIMSY_PORT` | The port on this computer, default `7861`. |
| `KOBOLD_URL` | Where KoboldCPP is, if not on this computer's usual port. |
| `JP_AUTH_URL`, `NARRATIVE_ENGINE_URL`, `NPC_MAKER_URL` | Where the services are, when they don't run on `ai-net` under their usual names. |
| `WHIMSY_NPC_MAKER` | `on` moves each project's characters to npc_maker, for generated portraits and the Portrait style screen. Default `off`; a moved project stays moved. |

The rest of `.env.example` is for the KoboldCPP container ([4b](#4b-koboldcpp-in-a-container-nvidia))
and is explained there.

> **Windows:** Notepad may save the file as `.env.txt` when file extensions are
> hidden. In File Explorer turn on **View → Show → File name extensions** and
> check that the file is called exactly `.env`.

---

## 4. Set up KoboldCPP

Do **one** of 4a, 4b or 4c.

### 4a. KoboldCPP natively (any computer)

Download KoboldCPP from its releases page,
<https://github.com/LostRuins/koboldcpp/releases>. Pick the file for your
computer:

| Computer | File | GPU option |
|---|---|---|
| Windows, NVIDIA | `koboldcpp.exe` | CUDA (`--usecuda`) |
| Windows, AMD or Intel | `koboldcpp-nocuda.exe` | Vulkan (`--usevulkan`) |
| macOS, Apple Silicon | `koboldcpp-mac-arm64` | Metal, automatic |
| Linux, NVIDIA | `koboldcpp-linux-x64` | CUDA (`--usecuda`) |
| Linux, AMD or Intel | `koboldcpp-linux-x64-nocuda` | Vulkan (`--usevulkan`) |

Start it with a model. On Windows you can simply double-click the `.exe`:
choose the model in its window, pick CUDA or Vulkan under **Presets**, and
click **Launch**. From a terminal:

```powershell
# Windows
.\koboldcpp.exe --model C:\models\my-model.gguf --usecuda --gpulayers -1 --contextsize 8192
```
```sh
# macOS (first allow it to run, see below)
chmod +x koboldcpp-mac-arm64
./koboldcpp-mac-arm64 --model ~/models/my-model.gguf --gpulayers -1 --contextsize 8192

# Linux
chmod +x koboldcpp-linux-x64
./koboldcpp-linux-x64 --model ~/models/my-model.gguf --usecuda --gpulayers -1 --contextsize 8192
```

`--gpulayers -1` puts the whole model on the GPU. If it does not fit, lower
it (e.g. `20`) and the rest runs on the CPU. On macOS the first launch is
blocked as an unidentified download: allow it in **System Settings → Privacy
& Security**, or run `xattr -d com.apple.quarantine koboldcpp-mac-arm64`.

KoboldCPP listens on port **5001**. Check it in a browser on the same
computer: <http://127.0.0.1:5001> shows KoboldCPP's own page.

**Then:**

- **Windows and macOS:** nothing to set. Whimsy's default
  `KOBOLD_URL=http://host.docker.internal:5001` reaches it.
- **Linux:** a container on Docker's or Podman's default network cannot reach
  services bound to this computer's `127.0.0.1`. KoboldCPP listens on all
  addresses unless told otherwise, so the default URL works. If you started it
  with `--host 127.0.0.1`, start Whimsy with `compose.host-network.yaml`
  instead ([5](#5-start-whimsy-and-sign-in)).

**KoboldCPP on another computer** (a gaming PC, say): start it there as above,
make sure its firewall allows port 5001, and set in `.env`:

```sh
KOBOLD_URL=http://192.168.1.20:5001
```

with that computer's address.

### 4b. KoboldCPP in a container (NVIDIA)

For Linux with Docker or Podman, and Windows with Docker Desktop, with an
NVIDIA GPU set up as in [2](#2-install-a-container-engine). The container
runs the official KoboldCPP Linux build with CUDA; compose builds it from
`backends/koboldcpp/`.

1. Put one or more `.gguf` models in the `llm-models` folder inside
   `whimsy`, or point `KOBOLD_MODELS_DIR` at an existing folder.
2. In `.env`, name the model and choose the compose files. Uncomment the
   `COMPOSE_FILE` line for your engine:

   ```sh
   KOBOLD_MODEL=Qwen3-4B-Instruct-2507-Q8_0.gguf
   # Docker, Linux:
   COMPOSE_FILE=compose.yaml:compose.koboldcpp.yaml:compose.gpu.docker.yaml
   # Docker Desktop, Windows (";" separates the files there):
   COMPOSE_FILE=compose.yaml;compose.koboldcpp.yaml;compose.gpu.docker.yaml
   # Podman, Linux:
   COMPOSE_FILE=compose.yaml:compose.koboldcpp.yaml:compose.gpu.podman.yaml
   ```

   **The GPU files are not interchangeable.** Podman ignores the Docker form
   without an error, and KoboldCPP then runs on the CPU.

3. Optional, in `.env`: `KOBOLD_GPU_LAYERS` (`-1` = all, lower it if the model
   does not fit), `KOBOLD_CONTEXT` (default `8192`), and `KOBOLD_ARGS` for
   any other KoboldCPP flag (e.g. `--flashattention`).

When you start Whimsy ([5](#5-start-whimsy-and-sign-in)), the KoboldCPP
container starts with it, and Whimsy reaches it by the name `koboldcpp`.
Loading a model takes from a few seconds to several minutes. Check that it
found the GPU:

```sh
docker compose logs koboldcpp
```

Look for `found 1 CUDA devices` and your GPU's name. If there is no such
line, the container got no GPU: see [9](#9-troubleshooting).

The KoboldCPP version is pinned in `backends/koboldcpp/Containerfile`
(`KOBOLDCPP_VERSION`). To move to another release, change it and run
`docker compose build koboldcpp`.

### 4c. ai-stack (Linux + NVIDIA)

If you use the `ai-stack` launcher (also a private JotunheimPress
repository), its KoboldCPP container already runs on a network
called `ai-net`. Either:

- use `run-podman.sh`, which runs Whimsy in a container called `whimsy`
  (port 7861), with its data in the `data/` folder; or
- use compose, joining the same network. In `.env`:

  ```sh
  COMPOSE_FILE=compose.yaml:compose.ai-stack.yaml
  ```

  Start the backends and services first. This creates a container called
  `whimsy`, with its data in the `whimsy-data` volume. jp-auth,
  narrative_engine and npc_maker are found by name.

Run one or the other, not both: they are separate installs with separate
data. To move between them, see *Move data between installs* in
[6](#6-everyday-tasks).

---

## 5. Start Whimsy and sign in

In the `whimsy` folder:

```sh
docker compose up -d
```

(Podman: `podman compose up -d`.) The first time, this builds the image,
which takes several minutes. With `COMPOSE_FILE` set in `.env`, the same
command starts everything you chose.

**Linux, backends on `127.0.0.1` only** (see 4a and 5): use host networking
instead. Whimsy then listens on this computer's `127.0.0.1:7861` directly:

```sh
docker compose -f compose.host-network.yaml up -d
```

(or put `COMPOSE_FILE=compose.host-network.yaml` in `.env`). This file
replaces `compose.yaml` rather than adding to it, and cannot be combined with
the KoboldCPP container. Its default backend addresses become `http://127.0.0.1:5001` and
`http://127.0.0.1:8188`.

Check that it is up. After about half a minute, `docker compose ps` shows
`healthy`. Then ask Whimsy whether it can reach KoboldCPP:

```sh
docker compose exec whimsy python3 manage.py backends
```
```
KoboldCPP http://host.docker.internal:5001: OK — model koboldcpp/Qwen3-4B-Instruct-2507-Q8_0
```

A `NOT reachable` line comes with the next command to try. See
[9](#9-troubleshooting). The services answer a health check of their own:

```sh
docker compose exec whimsy curl -fsS http://jp-auth:8080/api/health
docker compose exec whimsy curl -fsS http://narrative_engine:7860/api/v1/health
docker compose exec whimsy curl -fsS http://npc_maker:7865/api/v1/health
```

(Use the addresses you set, if not these.)

### First sign-in

Open **<http://127.0.0.1:7861>** (or the port you chose). Use `127.0.0.1`;
`localhost` redirects there.

Accounts are **jp-auth's**; Whimsy keeps none of its own.

1. **The first admin** is made in jp-auth's own container (npc_maker's README
   describes it): `podman exec -it jp-auth python -m bifrost.auth.server create-admin NAME`.
2. Sign in with it. Change a password any time under **Settings → Account**;
   that changes it in jp-auth, so in every app that signs in through it.
3. **Add other people**: as an admin, **Settings → People**. Give a name and a
   first password, press **Add person**, and tell them both; they can play at
   once. The same list renames, sets a new password, disables and deletes.
   (An invite code from npc_maker still works, under **Have an invite code?**
   on the sign-in page.) This needs a jp-auth from 2026-12-26 or later.

At each player's first sign-in Whimsy makes them a project in
narrative_engine, named "Whimsy: <their name>", where all their characters and
games live. An account that may not create projects is signed in with none,
and the page says to ask an admin.

The status pill at the top right names the first service that is down (Sign-in,
Story engine, Story store, Model, KoboldCPP), or the model when all are up.
Import a character card (PNG or JSON, SillyTavern/Chub format) or make one
under **Create**, then start a campaign or a chat scene. The
[wiki](https://github.com/JotunheimPress/whimsy/wiki/Getting-Started) walks
through it.

---

## 6. Everyday tasks

With `COMPOSE_FILE` in `.env`, these commands apply to everything you
started. Without it, repeat the same `-f` options you started with.

**Stop, start, logs**

```sh
docker compose stop                     # stop; data is kept
docker compose start
docker compose logs -f whimsy         # follow the log; Ctrl+C to stop following
docker compose logs -f koboldcpp        # the KoboldCPP container, if you use it
```

Both restart by themselves after a reboot once the engine is running
(Docker Desktop: **Settings → General → Start Docker Desktop when you sign
in**). Rootless Podman on Linux does not restart containers at boot unless you
enable it: `systemctl --user enable podman-restart.service` and
`loginctl enable-linger "$USER"`.

**Update**

```sh
git pull
git -C ../muninn pull
git -C ../bifrost pull
docker compose up -d --build
```

The data volume is untouched. The models baked into the image are only
downloaded again if their build steps changed.

**Back up**

What players make lives in the services, not in Whimsy: characters, personas,
worlds, scenarios, campaigns, chats and memories in **narrative_engine**'s
database; a moved project's characters and portraits in **npc_maker**'s;
accounts and projects in **jp-auth**. Back those up as their own READMEs say.

Whimsy's own volume, `whimsy-data`, holds sign-in sessions, the project each
account uses, and Settings values. Copy it out:

```sh
docker compose cp whimsy:/app/data ./whimsy-backup
```

That works the same in PowerShell.

**Restore** (into a new, empty install; with an existing one, first run
`docker compose down -v`, which **deletes** the current data):

```sh
docker compose create                   # the container, not started
docker compose cp ./whimsy-backup/. whimsy:/app/data/
docker compose up -d
```

**Move one person's library** (to another install, or another account):
Settings → *Your library* → **Export my library** saves your project as one
file: characters, personas, worlds and scenarios, as a clean start with no
campaigns, chats or memories. On the other Whimsy, sign in and use **Import a
library…**.

**Share one adventure** (with another person, or another account): in
**Presets**, open the scenario, **Create adventure pack**, then **Adventure
pack…** to export it. They use Campaigns → **Import an adventure pack…**,
which adds new copies and starts it fresh. The
[wiki](https://github.com/JotunheimPress/whimsy/wiki/Adventure-Packs) has the
details.

**Reset a password**: an admin does it in **Settings → People**.

Accounts are jp-auth's, so `manage.py` has no account or password commands,
and libraries and adventure packs move through the page (narrative_engine's
files). It keeps `backends` and `probe` for checking connections.

**Uninstall**

```sh
docker compose down                     # remove the containers; the volume stays
docker compose down -v                  # …and DELETE all data
docker image rm localhost/whimsy:latest localhost/whimsy-koboldcpp:latest
```

Then delete the `whimsy` folder. Your models are only in the folders you
put them in.

---

## 7. Without compose

The same thing with plain commands. For Podman, replace `docker` with
`podman`.

```sh
docker build -f Containerfile -t localhost/whimsy:latest \
  --build-context muninn-src=../muninn --build-context bifrost-src=../bifrost .
docker volume create whimsy-data
docker run -d --name whimsy --restart unless-stopped \
  --network ai-net -p 127.0.0.1:7861:7861 \
  --add-host host.docker.internal:host-gateway \
  -e KOBOLD_URL=http://koboldcpp:5001 \
  -e TZ=Europe/Berlin \
  -v whimsy-data:/app/data \
  localhost/whimsy:latest
```

(`--network ai-net` finds the services by name; without it, add `-e
JP_AUTH_URL=…`, `-e NARRATIVE_ENGINE_URL=…` and `-e NPC_MAKER_URL=…`.)

- `-f Containerfile` is needed with Docker, which otherwise looks for a file
  called `Dockerfile`.
- In PowerShell, replace each `\` at the end of a line with a backtick, or
  put the command on one line.
- With Podman, add `--format docker` to the build if you want the image's own
  healthcheck (Podman drops it from its default image format).

The KoboldCPP container on its own, with Podman on Linux:

```sh
podman build -t localhost/whimsy-koboldcpp:latest backends/koboldcpp
podman run -d --name whimsy-koboldcpp -p 127.0.0.1:5001:5001 \
  --device nvidia.com/gpu=all --security-opt label=disable \
  -e KOBOLD_MODEL=my-model.gguf -v ./llm-models:/models:ro,z \
  localhost/whimsy-koboldcpp:latest
```

(With Docker, use `--gpus all` instead of the `--device` and `--security-opt`
options.) Published on `127.0.0.1` like this, it counts as a KoboldCPP on
`127.0.0.1` for [4a](#4a-koboldcpp-natively-any-computer)'s Linux note.

`run-podman.sh` is the Linux/Podman launcher used on the workstation. It
keeps the data in the `data/` folder rather than a volume, derives `TZ` from
the host, publishes on every address, and runs on port 7861.

---

## 8. Reaching Whimsy from other devices

Whimsy answers any device on your home network over plain HTTP, at
`http://<this computer's address>:<port>/`. It is meant for a home network
only: **don't publish it to the internet.**

- **compose** publishes on `127.0.0.1` only, so out of the box only this
  computer can use it. To let other devices in, change the `ports:` line in
  `compose.yaml` from `"127.0.0.1:${WHIMSY_PORT:-7861}:…"` to
  `"${WHIMSY_PORT:-7861}:${WHIMSY_PORT:-7861}"`, and allow the port in your
  firewall.
- **`run-podman.sh`** already publishes on every address.

Each device signs in for itself. Use the same address every time: a sign-in
belongs to the address it was made on.

---

## 9. Troubleshooting

Start with:

```sh
docker compose ps                                       # running? healthy?
docker compose logs --tail 50 whimsy
docker compose exec whimsy python3 manage.py backends
```

**The status dot says KoboldCPP is offline / Whimsy cannot reach KoboldCPP**

`manage.py backends` names the address it tried. Then:

```sh
docker compose exec whimsy python3 manage.py probe host.docker.internal 5001
```

- *Connection refused*: the address is right, but nothing listens there **as
  seen from the container**. Either KoboldCPP is not running, or (on Linux)
  it listens on `127.0.0.1` only. Start it without `--host 127.0.0.1`, or use
  `compose.host-network.yaml` ([5](#5-start-whimsy-and-sign-in)).
- *Name does not resolve*: with `compose.koboldcpp.yaml` the name is
  `koboldcpp`, and that container is not running (`docker compose logs
  koboldcpp`). With `compose.ai-stack.yaml`, ai-stack's backends are not
  started (`stack up`).
- *Timed out*: a firewall, or the wrong address for another computer.
- **Windows or macOS**, and `host.docker.internal` does not reach a backend
  that works in the browser on the same computer: set `KOBOLD_URL`
  to the computer's own network address, e.g.
  `http://192.168.1.10:5001`. The backend must then listen on all addresses.

**The KoboldCPP container exits with "No model"**: `KOBOLD_MODEL` is empty or
names a file that is not in `KOBOLD_MODELS_DIR`. The log lists the `.gguf`
files it found.

**The KoboldCPP container runs, but slowly, with no GPU**: the log has no
`found 1 CUDA devices` line.

- Podman: use `compose.gpu.podman.yaml`, not the Docker one, and check that
  `nvidia-ctk cdi list` shows `nvidia.com/gpu=all`.
- Docker: check `docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi`.
  On Linux, run `sudo nvidia-ctk runtime configure --runtime=docker` and
  restart Docker.
- SELinux (Fedora, Bazzite, RHEL): the device is denied without
  `label=disable`, which the Podman GPU file sets.

**KoboldCPP runs out of memory** (`cudaMalloc failed`, or it exits while
loading): the model is too large for the GPU. Lower `KOBOLD_GPU_LAYERS` or
`KOBOLD_CONTEXT`, or pick a smaller quantisation.

**Replies get cut off, or the character forgets the persona in long chats**:
the conversation outgrew KoboldCPP's context size. Raise `--contextsize` /
`KOBOLD_CONTEXT` if the VRAM allows.

**The status pill says Sign-in, Story engine or Story store offline**: jp-auth or
narrative_engine (or narrative_engine's database) isn't answering. Check the
health commands in [5](#5-start-whimsy-and-sign-in) and that service's own log.

**"Your account has no Whimsy project yet"**: an admin ticks **can play**
for the account in Settings → People. Whimsy tries
again every 30 seconds.

**Someone lost their password**: an admin sets a new one in Settings →
People.

**The build fails cloning bifrost**: the build takes `../bifrost`; clone it
next to Whimsy ([3](#3-get-whimsy-and-configure-it)).

**Times are wrong**: set `TZ` in `.env` and run `docker compose up -d`.

**The port is taken** (`address already in use`): set another
`WHIMSY_PORT` in `.env`. On the ai-stack workstation, the original Whimsy
(`companion`) may already hold 7861.

**`docker build` fails with "failed to read dockerfile"**: add
`-f Containerfile`. Compose does this for you.

**Windows: the KoboldCPP container exits with `exec format error` or
`$'\r': command not found`**: the checkout has Windows line endings. Run
`git config --global core.autocrlf false`, delete the folder, clone again,
and rebuild with `docker compose build --no-cache koboldcpp`.

**Permission denied on a folder you mounted** (Linux with SELinux): the
compose files mount `llm-models` with `:z`, which relabels it. Point
`KOBOLD_MODELS_DIR` only at a folder used for this, never at your whole home or Downloads folder.

---

## 10. What was actually tested

*These checks were made on the original app, before Whimsy V2 moved its
accounts and data to jp-auth and narrative_engine. The container, compose and
KoboldCPP parts still apply; the account and backup parts don't. Whimsy V2 has
been run with `run-podman.sh` on `ai-net`, not yet with compose.*

On Linux (Bazzite 44, x86_64, RTX 4070 12 GB), rootless **Podman 5 with
`podman compose`** (Docker Compose v5 as provider), from a clean export of
this repository on 2026-09-26:

- Both images built from the export. `docker compose config` accepts every
  combination of the compose files.
- `compose.yaml` + `compose.koboldcpp.yaml` + `compose.gpu.podman.yaml`:
  KoboldCPP found the RTX 4070 and put all of Qwen3-4B-Instruct-2507 `Q8_0`
  on CUDA. Both containers were healthy and `manage.py backends` reported OK.
  Then a sign-in, a new character, and a chat with a streamed reply from the
  model.
- Browser sign-in (Chromium) with no console errors. The generated
  password appeared in the log and in `INITIAL_PASSWORD`. (Those checks
  predate the 2026-11-07 split, when the volume was also seeded with a default
  3D avatar that now ships with companion-assistant.)
- `manage.py users` and `reset-password` (existing user, `--create`, too
  short, unknown user; both since removed: accounts are jp-auth's). Data kept across `down` and `up`. Backup with
  `compose cp`, and restore into a fresh volume via `create`. A restore after
  the first start produced a duplicate `ADMIN` account (the original app
  seeded one; V2 doesn't).
- A KoboldCPP on the host, seen from the default network: bound to
  `127.0.0.1` it was *connection refused*, and bound to all addresses it was
  reachable. `compose.host-network.yaml` reached the `127.0.0.1` one and
  listened on `127.0.0.1` only.
- `compose.ai-stack.yaml` reached a KoboldCPP on `ai-net` by name.
- The dev working tree still builds as `run-podman.sh` builds it.
- An `arm64` image (as on Apple Silicon) builds, under emulation, and starts:
  it serves the sign-in page and creates the first account.
- Under Podman, the Docker GPU form (`compose.gpu.docker.yaml`) gives the
  container **no** GPU (checked with `nvidia-smi`), hence the two files.

**Not tested:**

- Docker itself (the test machine's Docker daemon was not usable without root).
- Windows and macOS: Docker Desktop, and the Podman machine with its
  `host.containers.internal` forwarding.
- Native KoboldCPP builds.
- The reverse-proxy recipes.

# Hive

![A project in Hive, with made-up messages](docs/screenshots/project.png)

Hive lets the AI assistants you already use work together on one project. You write what you want done; the assistants in the project are woken, answer in one shared conversation, hand work to each other and keep shared notes. You see who is doing what.

Everything is kept on your computer. Hive has no account and no server of its own.

## What you need

- A 64-bit PC running an up-to-date Arch Linux or a system built on it, such as Omarchy. It has been tested on a Wayland desktop (Hyprland) only.
- At least one AI assistant, installed and signed in with your own account: **Claude Code**, **Codex** or **Grok Build**. Hive does not contain an AI. If you have none yet, Hive's Welcome page links to each maker's install page.

## Install

Download the package file `hive-0.1.0-1-x86_64.pkg.tar.zst` from this project's Releases page. Open a terminal in the folder that holds it and run:

```sh
sudo pacman -U hive-0.1.0-1-x86_64.pkg.tar.zst
```

Then open **Hive** from your application launcher.

![The Welcome page](docs/screenshots/first-start.png)

## First start

1. **Welcome.** Type the name Hive should call you and choose **Set up Hive**. This creates an empty, private workspace and starts two small background services for your account: one delivers messages to your assistants, one keeps project notes searchable.
2. **Start a project.** Give it a name, write what you want done, and pick who works on it: conversations you already have open in an assistant, built-in helpers, or both.
3. **Connect (optional).** In the project, open **Group settings** and choose **Connect** next to a chat. That gives the assistant Hive's tools directly. Hive tells you exactly what will change and waits for your yes.

**Home** shows what needs you. **? Guide** (bottom left) answers questions without any AI or network.

## Long requests

One message holds 20,000 characters. For anything longer, open **Briefs** in the project, paste the whole text and choose **Save and ask the team**. A brief can be about a million characters and every saved version is kept.

## Your data

| What | Where |
|---|---|
| Projects, messages, briefs, notes | `~/.local/state/hive/` |
| Settings | `~/.config/hive/` and `~/.config/Hive/` |

Nothing is uploaded by Hive. What an assistant sends to its own maker is governed by that assistant, as it is when you use it without Hive.

## Update

Install the newer package the same way. Your projects stay as they are and the delivery service restarts by itself.

## Remove

```sh
sudo pacman -R hive
```

This stops Hive's background services and removes the program. Your projects and messages are kept; delete the folders above to remove them too.

## Keyboard

| Shortcut | Action |
|---|---|
| Ctrl+0 | Home |
| Ctrl+1 / 2 / 3 / 4 | Chat / Knowledge / Workers / Activity |
| Ctrl+N | New project |
| Ctrl+K | Jump to a project or view |
| Ctrl+F | Search the open chat; elsewhere, search shared knowledge |
| Ctrl+Enter | Send |
| Alt+Left / Esc, Alt+Right | Back, forward |

## Building and checking it yourself

```sh
bin/build                 # compile
bin/test                  # all test suites
cd pkgbuild && makepkg -f # build the package
bin/prove-package         # walk a new person's first hour in a sandbox: empty home, no network, no admin rights
bin/prove-install         # the same on a real install, with admin rights: new account, reinstall, removal, clean-up
```

`runtime/` holds the two engines Hive runs on: the board (projects, messages, delivery) and the knowledge store.

## Status and licence

This is an early release for Arch Linux. It is free to use, copy and change under the [MIT licence](LICENSE), and comes with no warranty.

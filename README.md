# Hive

![A project in Hive, with made-up messages](docs/screenshots/project.png)

Hive lets the AI assistants you already use work together on one project. You write what you want done; the assistants in the project are woken, answer in one shared conversation, hand work to each other and keep shared notes. You see who is doing what.

Everything is kept on your computer. Hive has no account and no server of its own.

## What you need

- A 64-bit PC running an up-to-date Arch Linux or a system built on it, such as Omarchy. It has been tested on a Wayland desktop (Hyprland) only.
- At least one AI assistant, installed and signed in with your own account: **Claude Code**, **Codex** or **Grok Build**. Hive does not contain an AI. If you have none yet, Hive's Welcome page links to each maker's install page.

## Install

Download the package file `hive-0.2.0-1-x86_64.pkg.tar.zst` from this project's Releases page. Open a terminal in the folder that holds it and run:

```sh
sudo pacman -U hive-0.2.0-1-x86_64.pkg.tar.zst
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

## Speaking a message (optional)

If `ffmpeg` and `superwhisper` are installed, a **Mic** button appears inside the message box. Press it (or Ctrl+Shift+M), speak, and stop talking: after a two-second pause Hive finishes by itself and adds your words to the message box. It never sends by itself. You can change the pause, or choose Never and finish with the button, in the row under the message box. Ten seconds without speech stops the recording; two minutes is the limit.

Your recording is handed to Superwhisper on this computer and follows the mode you chose there, which may be an online one. Hive keeps no copy. Without those two programs the button is not shown and nothing else changes.

Reading replies aloud is not included: those controls appear only on a computer that already runs a compatible local voice service on port 47900.

## Hive on your phone

Hive can serve a phone-sized page from your computer, so you can read your projects, message your assistants and
review stuck requests from a phone or tablet. It is off until you turn it on.

1. In Hive, open **App settings**, choose **Hive on your phone…**, and turn phone access on.
2. Choose where phones connect from: only through this computer (for Tailscale or a similar private link), or
   phones on your home network.
3. Choose **Pair a phone**. Open the address shown on the phone (or point its camera at the picture, if `qrencode`
   is installed) and type the six-digit code. A code works once, for ten minutes and five tries.
4. On the phone, use the browser's **Add to Home Screen** to keep it like an app.

The phone is a remote control: chats, files and assistants stay on the computer, which must be on. A paired phone
holds a random key in a cookie; the computer keeps only its hash, and you can remove a phone in the same dialog.
On a home network the page is not encrypted, so use that choice only on a network you trust. Away from home, use a
private link such as Tailscale: `tailscale serve --bg --https=8443 http://127.0.0.1:47930`, then enter
`https://<your-computer>.<tailnet>.ts.net:8443` as the address in the dialog.

In a chat, the picture button beside the message box attaches photos, and a copied photo can be pasted into the box.
Each picture shows whether it is still uploading or ready; ready pictures go with the message when you press Send.
If the optional voice tools are installed on the computer (`ffmpeg` and `superwhisper`), a microphone button inside
the box records on the phone and writes what you said into the draft. It finishes by itself after you stop speaking
(a two-second pause; the length is a choice under the ⋯ menu on the phone's Home page), or tap it again. Speaking
never sends anything by itself, and the microphone needs the `https` address.

Not in this version: notifications on the phone, starting projects or connecting assistants from the phone, and
sending files other than pictures from the phone.

## Your data

| What | Where |
|---|---|
| Projects, messages, briefs, notes | `~/.local/state/hive/` |
| Settings | `~/.config/hive/` and `~/.config/Hive/` |

Hive has no account and no server of its own: everything above stays on this computer. Your assistants are a different matter. When one works on a request, the request and the messages, notes and files it reads go to that assistant's maker, exactly as they do when you use it without Hive. The same holds for the optional Heretic workspace, which sends what you type to the model provider you chose there.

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
| Ctrl+Enter | Post and wake your assistants |
| Ctrl+Shift+Enter | Post only, without waking anyone |
| Ctrl+Shift+M | Start or finish speaking a message (when the Mic button is shown) |
| Alt+Left / Esc, Alt+Right | Back, forward |

## Building and checking it yourself

```sh
bin/build                 # compile
bin/test                  # all test suites
cd pkgbuild && makepkg -f # build the package
bin/prove-package         # walk a new person's first hour in a sandbox: empty home, no network, no admin rights
bin/prove-install         # the same on a real install, with admin rights: new account, reinstall, removal, clean-up
bin/try-fresh             # open the built package on your screen as a new person sees it: sandbox, empty home, your own Hive untouched
```

`runtime/` holds the two engines Hive runs on: the board (projects, messages, delivery) and the knowledge store.

## Status and licence

This is an early release for Arch Linux. It is free to use, copy and change under the [MIT licence](LICENSE), and comes with no warranty.

Known limits of this release:

- Arch Linux only, and tried only on the Hyprland desktop (Omarchy).
- The first walk (setup, a project, a request, an answer, a long brief, shared knowledge) is checked on every build with a stand-in program in place of an assistant. Real assistants are checked by hand and less often.
- Hive wakes an assistant through that assistant's own program. Whether a chat that is open in a desktop app answers by itself depends on that app.
- A shared picture shows in the message. Any other file, a video included, opens in your usual program.
- Everything is on one computer. Working with other people's Hives is not built.

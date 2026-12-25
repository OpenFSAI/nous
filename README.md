# Nous v0.1 (Windows)

Nous is an assistant that can use your Windows PC: see the screen, click, type, open apps, and finish tasks you describe in plain words.

## Install (testers)
Download **Nous-Setup.exe** from the Releases page and run it. Windows may warn that the publisher is unknown, because the installer is not code-signed yet. Choose More info, then Run anyway.

## Start from the zip (developers)
1. Unzip this folder anywhere.
2. Double-click **START-NOUS.bat**. The first run installs what Nous needs (about a minute), runs its own checks, and puts a **Nous** shortcut on your desktop.
3. Paste your Anthropic API key when asked. Nous stores it encrypted for your Windows account.
4. Pick your permissions and type a task.

Emergency stop: the Stop button, or **Ctrl+Alt+Q** anywhere.

## What is real in v0.1
- Connect your own Anthropic key (pay Anthropic directly), encrypted with Windows DPAPI
- Permissions: delete / send / spend are checked by Nous when the AI asks; files and web are instructions to the AI only. Not a guarantee, so watch the first tasks.
- Settings, history, PIN lock, usage estimates, per-task and daily spending limits, voice input (browser speech), activity log
- The AI will not do a student's graded work

## Not built yet
Accounts and sign-in, credit purchases, 2FA, device list, notifications, language, tray/startup.

## Not yet tested on a real Windows PC
Key encryption, window minimize/restore, the hotkey, speech, real API tasks. Report anything odd.

Old console version: START-NOUS-OLD-CONSOLE.bat

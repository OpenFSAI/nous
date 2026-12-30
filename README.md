# Nous

An AI that does tasks on your Windows PC while you watch.

Type what you want done, like "open Notepad and write a shopping list." Nous looks at your screen and uses the mouse and keyboard to do it.

**Public beta opens January 1. Windows only for now.**
Sign up for the beta: https://nous.openfsai.com/join

## See it work

![Choosing what Nous can do](docs/shot-permissions.jpg)

Watch a 22-second demo of a real run on a Windows PC: [nous-demo.mp4](docs/nous-demo.mp4)

## You stay in control

- You choose what Nous is allowed to do (files, web, messages, spending), and it asks before risky actions.
- You can watch every step.
- **Ctrl + Alt + Q** stops it instantly, from anywhere. The Stop button works too.

## Install

1. Sign up at nous.openfsai.com/join.
2. Download **Nous-Setup.exe** from the Releases page and run it.
3. Windows may say it "protected your PC" because the installer isn't code-signed yet. Click **More info**, then **Run anyway**.
4. Sign in, pick your permissions, and type a task.

## Please know before you try it

- This is an early beta. Nous makes mistakes, so watch its first tasks and keep backups of anything important.
- Your task text and screenshots go through OpenFSAI's server to a third-party AI model. Details: nous.openfsai.com/privacy
- Nous runs on credits. Beta testers get free credits.
- Nous won't do a student's graded work.
- Windows only. There is no Mac version yet.

## Built by OpenFSAI

OpenFSAI is a volunteer AI safety research group. Our first experiment, with its null result and limits, is public: github.com/OpenFSAI/goal-persistence-pilot

## For developers

Unzip or clone the repo and double-click START-NOUS.bat. The first run installs what Nous needs.

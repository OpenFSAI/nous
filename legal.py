"""Terms of Use and Privacy Policy shown inside Nous. DRAFT: have a lawyer review before wide release."""

LEGAL_VERSION = "2026-12-25"
CONTACT = "OpenFSAI, openfsai.com"  # put a real contact email here before a wide release

TERMS = f"""Nous Terms of Use
Last updated: December 25, 2026

These terms are between you and OpenFSAI ("we", "us") and cover your use of the Nous desktop app ("Nous"). By using Nous you agree to them. If you do not agree, do not use Nous.

1. What Nous is
Nous is an early version of software that lets an AI model look at your screen and use your mouse and keyboard to carry out tasks you describe. It runs on your computer and uses your own Anthropic account to talk to the AI.

2. Who can use it
You must be at least 13 years old. If you are under 18, you need a parent or guardian to agree to these terms and to set up your Anthropic account for you.

3. You are in control, and responsible
The AI can make mistakes. It can click the wrong thing, type in the wrong place, open, change, move or delete files, send messages, or spend money if you allow it. Nous asks before some risky steps, but those checks depend on the AI asking and are not a guarantee. Watch Nous while it works, start with small tasks, keep backups of anything important, and press Stop (or Ctrl+Alt+Q) if something looks wrong. You are responsible for the tasks you give Nous, the permissions you choose, and everything Nous does on your computer and accounts.

4. Your Anthropic account and costs
Nous needs your own Anthropic API key. Anthropic charges you directly for what Nous uses, under Anthropic's own terms and privacy policy. The cost numbers Nous shows are estimates and can be wrong. Set a spending limit in your Anthropic account as well.

5. What you may not do
Do not use Nous to break the law; to harass, deceive or harm anyone; to get around security, passwords, CAPTCHAs or other protections; to access accounts or data that are not yours; or to do work you are required to do yourself, such as graded schoolwork, exams or assignments, or to cheat. Do not use Nous where a mistake could cause serious harm, such as medical, safety-critical or emergency systems. Nous is designed to refuse some of these things, but you must not try to get around that.

6. Passwords and payment details
Nous is built never to type passwords, security codes or card numbers. It will ask you to do those steps yourself. Do not put secrets in a task description.

7. No warranty
Nous is provided "as is" and "as available", with no promises that it will work, be accurate, be safe, or be available. This is an early research-stage product.

8. Limits on our liability
To the extent the law allows, OpenFSAI and the people who work on it are not liable for any loss or damage from using Nous, including lost or changed files, messages sent, money spent, API charges, or lost data or time. If a court decides we are liable anyway, our total liability to you is limited to the amount you paid us for Nous, which is zero for the free version. Some places do not allow these limits, so they may not apply to you.

9. Changes and ending
We may change Nous or these terms, or stop offering Nous, at any time. We will update the date above when the terms change. You can stop using Nous at any time by uninstalling it.

10. Governing law
These terms are governed by the laws of the State of California, USA, without regard to conflict of law rules.

11. Contact
{CONTACT}
"""

PRIVACY = f"""Nous Privacy Policy
Last updated: December 25, 2026

This explains what Nous does with your information. The short version: Nous runs on your computer, and OpenFSAI does not receive your tasks, screens, files or API key.

What stays on your computer
Your settings, your task history, your PIN (stored only as a salted hash), activity logs, and your Anthropic API key (encrypted with Windows protection tied to your Windows account) are stored in the Nous folder inside your Windows user data folder (%APPDATA%\\Nous). Screenshots taken during a task are deleted when the task ends unless you turn on "Keep screenshots". You can clear your history in Settings, or delete the whole folder at any time.

What is sent to Anthropic
When you run a task, Nous sends Anthropic, using your API key: your task text, any "about you" text and name you saved, a recap of earlier tasks in the same tab, and screenshots of your screen while Nous works, along with a record of the actions Nous takes. Screenshots can show anything visible on your screen, including private messages, documents and account pages. Close or hide anything you do not want the AI to see before you start a task. Anthropic's terms and privacy policy govern what happens to that data; see anthropic.com.

Voice input
If you use the microphone button, the speech-to-text feature of the browser engine inside the Nous window turns your voice into text. That engine may send your audio to the browser maker's speech service. Turn voice off in Settings if you do not want that.

Other connections
Nous may check GitHub for a newer version when it opens, which shares your IP address with GitHub. Nous has no analytics, no tracking, and no accounts. Opening the billing or key pages opens Anthropic's website in your browser.

What we collect
OpenFSAI does not collect your personal information through Nous. If you contact us, we will receive what you send us.

Children
Nous is not for children under 13. People aged 13 to 17 should use it only with a parent or guardian's permission and help setting up the Anthropic account.

Your choices
You can change permissions, turn off history, clear history, remove your key, or delete all Nous data at any time. Uninstalling Nous and deleting the Nous folder removes it from your computer. Data already sent to Anthropic is handled under Anthropic's policies.

Changes
If we change this policy we will update the date above.

Contact
{CONTACT}
"""

DOCS = {"terms": TERMS, "privacy": PRIVACY}

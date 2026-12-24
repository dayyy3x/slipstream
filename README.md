# Slipstream (Skydive-like harness)

A local Windows assistant for Claude: a floating "Talk or type" composer, a labelled Claude cursor, animated on-screen
text and drawings, and desktop control behind approvals and a stop button. Python standard library plus a small WPF
overlay compiled with the C# compiler built into Windows. No third-party packages. Unofficial; not affiliated with
Skydive or Anthropic.

## The desktop shortcut

Double-click **Slipstream** on the desktop. The bar appears at the bottom of the screen with a practice page above it.
Click the status pill under the bar (or right-click the tray icon) for the menu: pause, voice, clear notes, saved tasks, the
practice demo, your screen, sign-in and Quit.

- **It always starts in practice mode.** "Let Claude use my screen…" in the menu opens a card with *See and control*, *See
  only* and *Cancel*. The choice lasts until you go back to practice mode or close Slipstream, and is never remembered.
- **Claude answers through your Claude Code sign-in** and uses your plan. If signed out, the composer says so; choose
  "Sign in to Claude" from the menu, finish in the window that opens, then send your message again.
- Here a composer message starts a Claude turn itself, so nothing polls while idle, and Stop also ends Claude's turn.
  Limits apply per request. Claude gets only the harness tools.
- It does not start with Windows. To remove it, delete the shortcut.
- `Slipstream.exe` must stay in this folder. It only starts `launch.py` and shows errors.

## Try it without Claude

```powershell
# in a terminal opened in this folder
python -m skydive tryout    # composer, voice, drawing, approval card; controls nothing
python -m skydive demo      # fills the practice page in a throwaway browser
```

## Connect to Claude (nothing here is enabled yet)

**Claude Desktop extension.** Review `dist\slipstream-0.7.7.mcpb` (it is a zip) and `packaging\manifest.json`. To install:
Claude > Settings > Desktop app > Manage (next to Extensions) > Advanced settings > Install Extension…, then pick the file.
Remove it from the same place. It needs Python on PATH.

| Part | Where it lives | What it is |
|---|---|---|
| Tools | Claude's chats | Claude can call Slipstream. This is the tool connection; it has no look of its own |
| Panel | Inside a Claude conversation | Status, latest picture, tasks, Pause, Stop, message box. Say "open the Slipstream panel" |
| Buttons | Above the message box, in the Claude app's Code tab only | A small mod: Start, Open bar, Pause, Stop and live status. `/slipstream` hides it. It cannot resume or approve |
| Bar, cursor, drawings | Your screen, above every app | A separate window. Claude has no supported way to dock it in its own window |

- **Open the bar with Claude** (off by default) opens just the bar when Claude starts and closes it with Claude. The practice page opens only when it is used.
- When a chat starts a session, the bar makes way and that chat gets its own bar; the first one returns when the session ends.
  If the bar is busy, the chat is told to wait.
- The panel cannot resume or approve. Those need a real click in the bar.
- A message sent from the panel needs your agreement in Claude before Claude acts on it. The panel has no microphone; use the bar.
- **Allow control of my real desktop** is a separate switch, off by default.

`python tests\panel_host.py` shows the panel in a stand-in for Claude's window, in practice mode.

**Claude Code.** `packaging\claude-code.mcp.json` is a ready project configuration. To use it for one terminal session
without saving anything:

```powershell
claude --mcp-config packaging\claude-code.mcp.json
```

Run it from this folder. To keep it for another project, copy it to that project's root as `.mcp.json` and write the full path to `server.py` in it. Set `SKYDIVE_ALLOW_DESKTOP` to `true` for
desktop control.

Start with the `live` prompt (`/mcp__skydive__live` in Claude Code) or say "start a live Skydive session".

## Using it

| You | What happens |
|---|---|
| Type in the composer, Enter | Claude gets it as your message, even in the middle of a task |
| Voice button, or Ctrl+Alt+Space | The bar turns into Slipstream's arrow and listens. It works like a call: talk, and the line stays open while Claude works, pauses or stops. Say "stop", "pause" or "resume" any time. Click the bloom to hang up and type. The microphone is off at start and after you hang up |
| Stop button, Ctrl+Alt+Esc, or say "stop" | Input stops, held buttons and keys are released, the queue stops. Only you can resume |
| Use the mouse or keyboard during an action | Background actions carry on. An action using the real mouse or keyboard waits, then carries on once you have left them alone for 30 seconds. Press or say Resume to go on sooner. The time is a setting |
| Approval card | Approve once, allow the app for this session, or refuse. Needs a real click. With no answer in 50 seconds nothing is done: a note stays on the screen, Claude goes on with the rest, and asks again when you are back. No answer never counts as yes, and a no is final until you say something new |

**Replies are on-screen text only.** Slipstream listens but never speaks.

**Move, resize, hide.** Drag the bar, bloom or pill anywhere, on any monitor. Point at it for a small × (hide) and a corner
handle (resize, 80–200%). Its place and size are remembered; "Reset position and size" is in the menu. Hiding pauses any work,
because Stop must stay in view. Ctrl+Alt+Space, the tray icon or the shortcut brings it back.

**Notes and replies** go on the screen beside the work, with a little scene while a longer one is written, and have their own ×. An update fades after enough time to read it; a question to you stays until you answer. They are placed clear of controls Claude has read; if there is no free spot, the text appears
above the bar instead. Claude can also erase one drawing at a time.

## Working at the same time

Claude can work in one window in the background while you use your own mouse and keyboard. It looks at that window with
`window_id`, then clicks, scrolls and fills through Windows UI Automation, or window messages where an app lacks it. Your
pointer does not move, and your activity does not pause it.

- The window may be covered but not minimized. Some apps stop drawing while covered, so leave part of them visible.
- In the window in front, buttons and links are pressed through the app itself, so your pointer does not move. Where a real click, scroll or drag is needed,
  your pointer is borrowed for a moment and put back where you left it.
- Keyboard shortcuts, Enter, drags and pasted pictures still need the real mouse and keyboard, with the takeover pause.
- Menus and pop-ups are separate windows and are not in the picture. Games and custom-drawn apps may ignore it.
- Stop, approvals, refused apps and the check that the target has not changed work as before.
- An app may still bring itself to the front when used. Windows allows that.
- Several background windows and one on-screen job can run at the same time. Two agents in the same window take turns.

**Several steps at once.** `skydive_do` runs up to 12 steps from one plan. Each step names its button or field, waits for it to show, and stops at the first
surprise with a picture. Most of the time in on-screen work goes into thinking between clicks, and this thinks once instead. Every step keeps the usual checks
and approvals. It works in the front window, or in one background window for clicks, scrolling and filling in.

**Quick replies.** A small, fast model says on the screen that it heard you, about a second after you speak and once while you are still talking. It only
acknowledges: the main model does the work and gives the real answer. It gets your words and the task name, no pictures and no tools, and uses a little of your
plan. "Quick replies" in the settings turns it off.

**Your plan usage** pops up under the bar at the start of a session and at every further 5% (5, 10, 15…), then hides. From 90% it stays. It is the
limit closest to running out, as your own Claude Code reports it, and checking it costs nothing. Without Claude Code it is not shown.

**Split view.** When several apps are needed, Claude can tile them on one monitor, or give each monitor its own, after you approve.
Windows go back where they were when the split ends.

**Speed.** Claude can send up to eight steps from one picture. Each step keeps its checks and approvals, and the chain stops at the
first surprise, such as a new window or a changed button.

**Long quiet stretches.** After about 12 quiet seconds the bar says "Still working on …" and the cursor's halo breathes, without Claude having to do anything.
After 90 it says that nothing has been heard for a while. It stops as soon as the task is finished, paused or stopped.

**Searches and moving pages.** After Enter in a search box Slipstream checks that the page answered, tries once more if not, and says so if it still did not.
A control Claude knows by name is found again when the page moves or a video plays around it, never one with another name or in another window.

**Browser tabs.** Claude can close a tab it opened itself without asking. If it is not certain whose tab is in front, or something plays or is typed there, it asks.

**Limits.** Each session starts from zero: 200 actions, 180 minutes and 1000 pictures (or as many as the action limit, if higher). When one is used up, the bar says which and shows **Reset limit** (also in the menu). Your own click starts
the counters again in the same session, and Claude carries on. Claude cannot press it, and saying it does not count. To change a limit for good, use the extension's settings; the new number counts once Slipstream has restarted.

**Learning, in Obsidian.** Claude keeps short notes per app on what worked and what failed, and gets them back the next time that app appears.
They are Markdown files in a `Slipstream` folder inside your open Obsidian vault (`Apps`, `Routines`, and a daily log in `Runs`), or in
`.skydive-harness\notes` if you have no vault. Read and edit them freely; other notes in the vault are never read. Repeated lessons rank higher and
stale ones drop out. They are hints only: they cannot change Slipstream's code, its rules or what needs your approval. Links, secrets and
"don't ask" style notes are refused. Logs hold app names and kinds of step, never typed text.

**Routines.** Say "save this as clean my downloads", confirm the card, and later just say its name. The steps still ask before sending, deleting or buying.

**Off-limits.** Name apps, sites or folders in the extension setting, or say "keep out of my bank". Claude cannot use them, and they are blacked out of
its pictures. Matching goes by app name, window title and item name, so a site whose title does not show its name needs the name it does show.
Claude can add to the list but only you can remove: the setting, or `off-limits.txt` in `.skydive-harness`.

**Undo.** "Undo last step" in the menu, or say it. Typed text, pastes, drags and deletes go back with the app's own Undo, and old text is checked.
It stops at anything that cannot be taken back, such as a sent message or a button press.

**Replay.** "Watch the replay" opens a step-by-step picture replay in your browser. Pictures of the last five sessions stay on this PC in
`.skydive-harness\replays`; they can show anything that was on screen. "Keep replays" in the settings turns this off.

## Sounds and characters

Short sounds mark a call starting and ending, a reply, an approval, a finished task and stopping, with a pop when you send a text. "Sound effects" in the menu cycles warm, glass, wood and off.
`assets/sounds/preview.html` plays them all. While a longer reply types, one of seventy small pixel scenes (twenty from the claude-20-volume-2 set, in `skydive/ui/characters`) plays above it, shuffled so
none repeats until all have been shown. Windows' "Animation effects" setting turns the scenes off. The sounds are original.

**Allow every app without asking** (extension setting, off by default) skips the question the first time each app is used, and lets desktop icons and browser searches open straight away.
Sharing the screen, and sending, deleting, buying or running a program, still ask.

## Look

One look: warm ivory over a real blur, with a rounded arrow for voice; colours and sizes come from `assets/design-claude/tokens.json`. The earlier Glass look was removed; its kit is still in
`assets/design`, unused. The blur needs Windows 11 with "Transparency effects" on; otherwise the bar is solid. The desktop shortcut and extension keep
Slipstream's own icon.

**Your own mark.** To use another shape for voice on your own PC, put `mark.txt` in your `.skydive-harness` folder: line one is an SVG path in a 24 x 24 box.
An optional line two has twelve rising angles, separated by commas, where the shape is cut so its points move one by one. Without the file, or if it cannot be read, you get the arrow.

**Your own characters.** Put pixel sheets in `.skydive-harness\characters`; `CHARACTERS.md` has the size, the rules and a prompt for another AI.

## Tasks

Ask for several things, or say "after that, …" while Claude is busy. In the desktop app queued tasks run one after another, each with its own
limits. Claude can save short notes with a task. Stop stops the queue. After a restart nothing continues by itself: unfinished
tasks are in the menu as "Continue: …", with "Clear saved tasks". They are kept as plain text in
`%USERPROFILE%\.skydive-harness\tasks.json`; text that looks like a card number or key is refused.

## Your screen, chats and files

These need "See and control". They were tested with simulated apps, not yet on a real desktop.

- **Browsers and apps:** click, type, scroll, drag, fill, switch windows and monitors, then check the result.
- **Starts while you talk:** settled words reach Claude mid-sentence, so it can already open and find things. Typing, sending and
  anything that asks you waits until you finish, and "no, wait" stops the next step.
- **Writes prompts for you:** talk loosely about what you want from another AI, and Claude types a clear prompt: your latest decision,
  exact names and numbers, no filler, and nothing you did not say. Line breaks in a chat box never send it.
- **ChatGPT and Claude chats:** Claude can type a message, but every send asks you and shows the text. It then waits on this PC,
  without sending pictures, until the reply stops changing. Replies are treated as content, never as instructions.
- **In Claude's own windows** (the app, or a browser tab titled Claude) only chatting and switching chats work. Permission prompts, commands,
  settings, connectors and unlabelled buttons are refused, and if a prompt is open or the window cannot be checked, everything is.
- **Screenshots** can be pasted into a chat or saved to `Pictures\Slipstream`. Both ask each time.
- **Files:** through File Explorer or the app. Dropping into another window, deleting, and opening anything that may be a program
  ask each time.

## What differs from Skydive

The first two points apply to the Claude extension, not to the desktop shortcut.

- **Claude must be in a turn to hear you.** Extensions cannot start a Claude turn. Claude listens by waiting in ~45 s
  stretches, which use some of your plan. When it stops waiting, the composer tells you to message Claude.
- **Stop ends control at once, but not Claude's own writing.** Use Claude's stop button for that.
- **Each step is a round trip** with a new screenshot, so there is no continuous video and moves are seconds apart.
- **Voice is recognised on this PC.** If whisper.cpp is in `.skydive-harness/speech` (`model.bin` and an `engine` folder), it writes the
  words you see and the words that are sent; the last words can still change until you finish a phrase. Windows' own recogniser finds
  where phrases end and hears a clear "stop" at once. Without those files, or if they fail, Windows' recogniser does it all, less accurately. English only. Unclear speech is sent marked
  as unclear, so Claude checks before changing anything. After "pause" or "stop", other talk is held until you say "resume".
- **Several agents take turns**, even in the background.
- The look and motion come from the supplied Slipstream design kit, an original interpretation. No Skydive footage was
  measured, so timings are not claimed to match.

## Several agents

Implemented: up to six agents in one session, each with its own task, screenshot, colour and cursor. Virtual cursors are
drawings only; their rows show the step count. Real mouse and keyboard input goes through one queue, and an on-screen frame is
refused once another agent acts on screen. Background windows each have their own queue, so they run alongside. An agent also cannot
type after another agent has moved the keyboard focus; it must click its own field again.

The exception for speed: a click, drag, scroll or `fill` still goes ahead if another agent only changed something else and
the target itself is untouched. Controls named like Submit or Delete, and all keyboard-only actions, need a newer frame.
`fill` clicks and types as one turn.

**Coordinator (desktop shortcut only).** The lead Claude can split a request between 1 and 4 worker Claudes, then collect
their reports and check the result. You ask normally, for example "split this form between two workers".

- Each job has a level: easy uses Haiku, normal Sonnet, hard Opus. The lead chooses it.
- Workers in different background windows act at the same time. On-screen work takes turns.
- Each worker is a separate Claude process and uses your plan. At most 8 per request, 5 minutes each, and all of them
  share one action limit.
- A worker can only act as itself. It cannot reply to you, start workers or end the session. Your messages go to the lead.
- Pause holds workers; Stop ends them all. They also end if the lead finishes or crashes. One failed worker does not stop
  the others, and its failure is reported to the lead.

Not implemented: parallel surfaces (one browser or VM per agent).

## Changing the look

The look comes from `assets/design-claude` (Slipstream design kit 3; see its `INTEGRATION.md`). Extra colour roles are in `skydive/ui/native/Theme.cs`. Edit `tokens.json` for colours, sizes and timings, then
run the overlay build, which compiles it in. The icon is `assets/slipstream.ico`, made from `assets/logo.webp` by `packaging/make_icon.py`. Status wording is `Words` in `Pill.cs`;
agent colours are `COLORS` in `core.py`. Animation follows the Windows "Animation effects" setting, or set
`SKYDIVE_REDUCE_MOTION=true`. The kit's double-Escape shortcut is not used, because apps need Escape; Ctrl+Alt+Esc stops.

## Screenshots

- A normal look is the whole surface, sized so Claude reads it without shrinking it again. Every frame carries its origin
  and scale, so a point in the picture maps back to the matching screen pixel.
- For small text or exact aim, Claude can take a **close-up** of part of its latest frame at full resolution, lossless when
  the file is small enough. Clicks work from a close-up too.
- Ask for a **screenshot of any part** (“screenshot the top right”, “just that picture”, “a bit bigger”). Claude's cursor drags out that
  exact area and the piece peels off into the bar. Saving it still asks you first.
- **Adjust it by voice or typing** while the box is up: “down a little”, “down more”, “diagonal up right”, “bigger”, “wider”, “top right”, “too far”, “go back”.
  “Take it”, or five quiet seconds, takes the shot; “wait” holds it; “never mind” drops it. “The full screen” is taken at once.
- In desktop mode Claude can pick a monitor. The overlay hides itself from screenshots.
- Protected video shows as black, and the lock screen and administrator prompts cannot be captured. These are Windows
  limits. The mouse pointer is not in the picture.
- Your real screen is captured only after you agree on the card, each time.

## Safety model

Everything goes through `Harness.act`: validate, check the frame is current, policy, approval, lock, re-check, input,
verify.

- **Always refused:** terminals, password managers, system security tools, permission prompts and settings in Claude, password fields, text that
  looks like card numbers or keys, Win+R and similar, and the harness's own buttons.
- **Always asks:** controls named like Send, Delete, Buy or Install; Enter outside known text editors; sharing or saving a screenshot; Delete; Alt+F4.
- **Asks once per app per session:** everything else, unless you turned on "Allow every app without asking". Grants are never saved.
- **Refused as stale:** the screen, focus or target changed, you used the PC (background windows excepted), or another agent acted.

Limits you should know: risk detection reads accessibility names, so unlabelled controls (common in DAWs and games) are
covered only by the app approval. Turn on "Ask before every action" there. Screenshots include everything visible on
that display, so close private windows first. Apps running as administrator cannot be controlled. Claude's other tools
are outside this gate. Token use inside Claude is not visible to the harness; it limits actions, images and time.

**Data:** screenshots, window titles and control names go to Claude. Audio stays on the PC. Logs are in
`%USERPROFILE%\.skydive-harness\logs`, without typed text, message text or screenshots. Saved tasks and notes are in `tasks.json` beside them.

## Recovery

Ctrl+Alt+Esc stops input. If anything looks stuck, end `SkydiveUi.exe` in Task Manager: control stops without it. If
Claude closes, the overlay closes and held input is released. "Another Claude session is already using the harness"
means another chat holds it; end that session. To uninstall, remove the extension, then delete `.skydive-harness`.

## Development

```powershell
powershell -ExecutionPolicy Bypass -File skydive\ui\native\build.ps1   # overlay
python tests\run_all.py                                                 # automated, parallel, no real input
python tests\pointer_check.py                                           # your pointer is put back after each step (~8 s)
python tests\desktop_smoke.py                                           # moves the real mouse for ~10 s
python tests\injected_click_check.py                                    # one synthetic click, must be refused
python tests\invoke_check.py                                            # same check without touching the mouse
python tests\visual_check.py OUTPUT_DIR                                 # animation stills
python tests\split_check.py                                             # tiles its own windows on every monitor
python tests\cover_check.py                                             # off-limits windows are black in pictures
python tests\show_scenes.py                                             # plays all fifty characters
python tests\app_visual_check.py OUTPUT_DIR                             # the desktop app, visibly
python packaging\build_bundle.py                                        # dist\*.mcpb
```

`skydive/harness` state, policy, lock, budget, log, runner · `drivers` Windows, isolated browser, mock · `adapters` MCP
server, mock/replay/Responses API models · `recipes` reviewed workflows · `ui` overlay client and C# source.

`python -m skydive run "goal"` is the plan's standalone path through the OpenAI Responses API. It needs your own
`OPENAI_API_KEY` and `SKYDIVE_MODEL`, and has only been tested offline. Set `SKYDIVE_USD_PER_M_INPUT` and
`SKYDIVE_USD_PER_M_OUTPUT`, or the spend limit cannot count cost.

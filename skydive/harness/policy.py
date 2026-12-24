"""The policy gate. Decides allow / ask / block from what the driver reports.

Nothing the model says (including `intent`) and nothing on screen can widen it:
only a human answer in the overlay adds a grant, and grants last one session.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Action, HarnessError, Target

BLOCKED_APPS = {
    # shells: typing here would be arbitrary code execution
    "cmd", "powershell", "powershell_ise", "pwsh", "windowsterminal", "wt", "openconsole",
    "conhost", "bash", "mintty", "wsl", "ubuntu", "python", "pythonw",
    # security, credentials and system administration
    "consent", "credentialuibroker", "logonui", "lsass", "securityhealthsystray", "sechealthui",
    "regedit", "mmc", "taskmgr", "gpedit", "1password", "bitwarden", "keepass", "keepassxc",
    "lastpass", "dashlane",
}
# Claude's own windows get chat typing only. Anything that could answer a permission prompt, change a
# setting or run a command there stays with the person.
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "iexplore"}
CLAUDE_TITLE = re.compile(r"(^|[-–—|·] )Claude( [-–—|·]|$)")
CLAUDE_OFF = re.compile(
    r"\b(allow|approve|accept|deny|reject|permissions?|bypass|auto|always|yes|trust|grant|confirm|enable|disable|connect|"
    r"connectors?|settings|preferences|customi[sz]e|plugins?|extensions?|install|sign|log ?(in|out)|upgrade|billing|delete|"
    r"archive|share|run|mode|remote|terminal|commit|push|merge|undo|revert|attach|upload)\b", re.I)
CLAUDE_PROMPT = re.compile(r"^\s*(always )?(allow|approve|deny|reject|don.t allow|yes\b|no\b)", re.I)
CLAUDE_KEYS = {"enter", "shift+enter", "backspace", "left", "right", "up", "down", "home", "end", "ctrl+a"}
# Message boxes of AI chats. There a new line is typed with Shift+Enter, which never sends; Enter itself still asks.
CHAT_APPS = {"claude", "chatgpt"}
CHAT_TITLE = re.compile(r"(^|[-–—|·] )(ChatGPT|Google Gemini|Gemini|Microsoft Copilot|Perplexity|Grok|DeepSeek)( [-–—|·]|$)")
CHAT_BOX = re.compile(r"^(ask anything|message chatgpt|chat with chatgpt|write your prompt to claude|reply to claude|enter a prompt( for gemini| here)?|ask gemini|message copilot)\b", re.I)
TEXT_ROLES = ("edit", "document", "textarea")
# Only here is Enter just a new line. Everywhere else, chats included, it can send.
EDITORS = {"notepad", "winword", "wordpad", "notepad++", "onenote", "obsidian", "soffice", "code"}
SAFE_FILE = re.compile(r"\.(txt|md|pdf|docx?|xlsx?|pptx?|csv|png|jpe?g|gif|webp|bmp|mp[34]|wav|flac|mov|flp|als|zip)$", re.I)
PROGRAM_FILE = re.compile(r"\b(setup|installer|patch|crack|keygen)\b|\.(exe|msi|msix|bat|cmd|com|ps1|vbs|js|jar|scr|reg|hta|lnk|url)\b", re.I)
SEARCH_BOX = re.compile(r"^(address and search bar|search|search or enter .*|search or ask .*|search the web|google search|search with .*|search (youtube|bing|reddit|soundcloud|pixabay|transcript|beat|videos?|music))$", re.I)
BLOCKED_KEYS = {"win+r", "win+x", "win+l", "ctrl+alt+delete", "ctrl+shift+escape", "win+s", "win"}
RISKY_KEYS = {"alt+f4", "delete", "shift+delete", "ctrl+enter", "ctrl+w", "ctrl+shift+delete"}
RISKY_NAME = re.compile(
    r"\b(send|submit|post|publish|tweet|reply|delete|remove|erase|format|discard|overwrite|replace|"
    r"buy|pay|purchase|order|checkout|subscribe|transfer|donate|confirm|install|uninstall|"
    r"sign ?in|log ?in|sign ?up|register|allow|accept|agree|authori[sz]e|grant|share|invite|"
    r"empty|reset|shut ?down|restart|run|execute)\b", re.I)
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_TOKEN = re.compile(r"\b(?:sk|pk|rk|ghp|gho|xox[abp])[-_][A-Za-z0-9_\-]{12,}")


def _luhn(s: str) -> bool:
    d = [int(c) for c in s if c.isdigit()][::-1]
    return sum(d[0::2]) + sum(sum(divmod(2 * x, 10)) for x in d[1::2]) and \
        (sum(d[0::2]) + sum(sum(divmod(2 * x, 10)) for x in d[1::2])) % 10 == 0


def looks_secret(text: str) -> bool:
    return bool(_TOKEN.search(text)) or any(_luhn(m.group()) for m in _CARD.finditer(text))


class OffLimits:
    """Apps, sites and folders the user has put out of bounds: a setting plus a text file, one name per line.
    Claude can add a name when asked to. Only the user can take one away."""

    def __init__(self, setting: str = "", file=None):
        self.setting, self.file = setting, file

    def terms(self) -> list[str]:
        try:
            lines = self.file.read_text(encoding="utf-8-sig").splitlines() if self.file else []
        except (OSError, ValueError):
            lines = []
        found = [" ".join(x.lower().split()) for x in re.split(r"[,;\n]", self.setting) + [x for x in lines if not x.startswith("#")]]
        return list(dict.fromkeys(re.sub(r"\.exe$", "", x) for x in found if len(x) > 1))

    def hit(self, *texts) -> str:
        """The listed name found in any of these texts, or ''."""
        hay = "\n".join(str(t or "").lower() for t in texts)
        if "off-limits.txt" in hay:              # the list itself
            return "off-limits.txt"
        return next((t for t in self.terms() if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", hay)), "")

    def add(self, name: str) -> list[str]:
        name = " ".join(str(name or "").lower().split())[:80]
        if len(name) < 2 or not self.file:
            raise HarnessError("bad_params", "Give the name of an app, site or folder.")
        if name not in self.terms():
            old = self.file.read_text(encoding="utf-8-sig") if self.file.exists() else "# Slipstream stays out of these apps, sites and folders. One name per line.\n"
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(old.rstrip("\n") + f"\n{name}\n", encoding="utf-8")
        return self.terms()


@dataclass
class Decision:
    verdict: str           # allow | ask | block
    reason: str = ""
    grant: str = ""        # app that a "this session" approval would cover


class Policy:
    def __init__(self, surface: str, level: str = "risky", practice_host: str = "127.0.0.1",
                 all_apps: bool = False, off=None):
        if level not in ("risky", "every"):
            raise HarnessError("bad_config", "approval level must be 'risky' or 'every'")
        self.surface = surface
        self.level = level
        self.all_apps = all_apps         # the human's setting, never a tool argument
        self.practice_host = practice_host
        self.off = off or (lambda *texts: "")
        self.grants: set[str] = set()

    def grant(self, app: str) -> None:
        self.grants.add(app)

    def evaluate(self, a: Action, t: Target) -> Decision:
        app = (t.app or "").lower()
        if t.is_harness_ui:
            return Decision("block", "The harness controls (composer, approvals, stop) are for the human only.")
        for end in filter(None, (t, t.drop)):
            if hit := self.off(end.app, end.title, end.name if a.kind not in ("type_text", "press_keys") else ""):
                return Decision("block", f"'{hit}' is on the user's off-limits list. Leave it alone; only they can take it off.")
        if a.kind in ("type_text", "fill") and app in BROWSERS | {"explorer"} and re.search(r"address|search|location", t.name, re.I) and self.off(a.text):
            return Decision("block", "That address is on the user's off-limits list.")
        if t.is_password and a.kind in ("type_text", "press_keys", "fill"):
            return Decision("block", "Password fields are off limits. Ask the user to type it.")
        if a.kind == "paste_image" and t.is_password:
            return Decision("block", "Password fields are off limits.")
        if a.kind in ("type_text", "fill") and looks_secret(a.text):
            return Decision("block", "That text looks like a card number or access key. Ask the user to enter it.")
        if a.kind == "press_keys" and a.keys in BLOCKED_KEYS:
            return Decision("block", f"The shortcut {a.keys} is not allowed.")
        if self.surface == "practice":
            if app != self.practice_host:
                return Decision("block", "Practice mode only controls the built-in practice page.")
            return Decision("allow")
        for end in filter(None, (t, t.drop)):
            if end.is_harness_ui:
                return Decision("block", "The harness controls are for the human only.")
            if not end.app:
                return Decision("block", "The target app could not be identified.")
            if end.app.lower() in BLOCKED_APPS:
                return Decision("block", f"Controlling '{end.app.lower()}' is not allowed.")
        if self.is_claude(t) or (t.drop and self.is_claude(t.drop)):
            why = self._claude(a, t)
            if why:
                return Decision("block", why + " Ask the user to do it.")
        reason = self._risk(a, t, self.chat_box(t))
        if reason and self.all_apps and self.level != "every" and self._routine(a, t):
            reason = ""
        if app not in self.grants and not self.all_apps:
            # A risky first action must not smuggle in a session-wide grant.
            return Decision("ask", reason or f"First action in {app}.", "" if reason else app)
        if reason:
            return Decision("ask", reason)
        if self.level == "every" and a.kind != "move":
            return Decision("ask", "Every action needs approval.")
        return Decision("allow")

    @staticmethod
    def _routine(a: Action, t: Target) -> bool:
        """Everyday steps the user's "every app" setting also covers: opening an icon on their own desktop, and Enter in a
        browser's address or search box. Anything named like an installer, a script or a consequential button still asks."""
        app, name = (t.app or "").lower(), t.name or ""
        if t.drop or RISKY_NAME.search(name):
            return False
        if app == "explorer" and t.title == "Program Manager" and (a.kind == "double_click" or a.keys == "enter"):
            return bool(name) and not PROGRAM_FILE.search(name)
        return a.kind == "press_keys" and a.keys == "enter" and Policy.is_search(t)

    @staticmethod
    def is_search(t: Target) -> bool:
        """The address bar or a site's search box in a browser. Nothing else: message boxes and forms are not searches."""
        return (t.app or "").lower() in BROWSERS and not t.is_password and t.role.lower() in ("edit", "combobox") and bool(SEARCH_BOX.search(t.name or ""))

    def chat_box(self, t: Target) -> bool:
        app = (t.app or "").lower()
        return self.surface == "desktop" and not t.is_password and t.role.lower() in TEXT_ROLES and (
            self.is_claude(t) or app in CHAT_APPS or app in BROWSERS and bool(CHAT_TITLE.search(t.title or "") or CHAT_BOX.search(t.name or "")))

    def is_claude(self, t: Target) -> bool:
        app = (t.app or "").lower()
        return self.surface == "desktop" and (app == "claude" or app in BROWSERS and bool(CLAUDE_TITLE.search(t.title or "")))

    @staticmethod
    def _claude(a: Action, t: Target) -> str:
        """Why this is not allowed in a Claude window, or '' if it is plain chatting or navigating."""
        if a.kind in ("focus_window", "move", "scroll"):
            return ""
        if t.buttons is None:
            return "Claude's window could not be checked for permission prompts."
        if any(CLAUDE_PROMPT.search(b) for b in t.buttons):
            return "A permission prompt may be open in Claude, and only the user may answer it."
        if a.kind in ("drag", "right_click", "double_click"):
            return f"{a.kind.replace('_', ' ')} is not allowed in Claude's window."
        typing = a.kind in ("type_text", "press_keys", "fill", "paste_image")
        if typing and t.role.lower() not in TEXT_ROLES:
            return "In Claude, typing is only allowed in a message box."
        if a.kind in ("type_text", "fill") and a.text.lstrip()[:1] in ("/", "!", "#"):
            return "Commands cannot be typed into Claude, only messages."
        if a.kind == "press_keys" and a.keys not in CLAUDE_KEYS:
            return f"{a.keys} is not allowed in Claude's window."
        if a.keys == "enter" and (t.value or "").lstrip()[:1] in ("/", "!", "#"):
            return "Commands cannot be sent to Claude, only messages."
        if a.kind == "click" and t.role.lower() not in TEXT_ROLES and (not t.name or CLAUDE_OFF.search(t.name)):
            return f"'{t.name[:60] or 'That unlabelled control'}' is off limits in Claude's window."
        return ""

    @staticmethod
    def _risk(a: Action, t: Target, chat: bool = False) -> str:
        app = t.app.lower()
        if a.kind == "paste_image":
            return "This shares a screenshot with that app. A copied picture or file on the clipboard is replaced; copied text is put back."
        if t.drop:
            return f"This drops something into {t.drop.app} ({t.drop.title[:40]})."
        if app == "explorer" and (a.kind == "double_click" or a.keys == "enter") and not SAFE_FILE.search(t.name or ""):
            return f"'{t.name[:60]}' may be a program. Opening it could run it."
        if a.kind in ("click", "double_click", "right_click", "drag", "fill") and RISKY_NAME.search(t.name or ""):
            return f"'{t.name[:60]}' looks consequential."
        if a.kind == "press_keys" and a.keys in RISKY_KEYS and not (a.keys == "ctrl+w" and a.own_tab):
            return f"{a.keys} can delete, send or close something."
        multiline = app in EDITORS and t.role.lower() in ("document", "textarea")
        if not multiline and (a.keys == "enter" or (a.kind in ("type_text", "fill") and "\n" in a.text and not chat)):
            return "Enter may submit or send."
        return ""

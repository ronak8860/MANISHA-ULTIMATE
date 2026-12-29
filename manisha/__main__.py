"""MANISHA desktop application entry point."""
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

from manisha.core.config import APP_DIR, DB_PATH
from manisha.core.tasks import TaskStore
from manisha.core.settings import SettingsStore
from manisha.core.ai import chat_completion, ProviderError
from manisha.core.app_launcher import launch_app, parse_launch_command, AppLaunchError

BG = "#10141d"
PANEL = "#171e2b"
PANEL_ALT = "#1d2635"
TEXT = "#eef3fb"
MUTED = "#9aa9bd"
ACCENT = "#6c8cff"
GREEN = "#35c99a"

class App:
    NAV = ("Dashboard", "AI Chat", "Mission Control", "Skills", "Settings", "Diagnostics")

    def __init__(self, root):
        APP_DIR.mkdir(parents=True, exist_ok=True)
        self.store = TaskStore(DB_PATH)
        self.settings = SettingsStore(APP_DIR)
        self.root = root
        self.history = []
        self.busy = False
        root.title("MANISHA ULTIMATE")
        root.geometry("1180x760")
        root.minsize(900, 620)
        root.configure(bg=BG)
        self._style()
        self._shell()
        self.show("Dashboard")

    def _style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background=PANEL, foreground=TEXT, fieldbackground=PANEL, rowheight=34, borderwidth=0)
        style.configure("Treeview.Heading", background=PANEL_ALT, foreground=MUTED, font=("Segoe UI", 9, "bold"))
        style.map("Treeview", background=[("selected", "#2b3c62")], foreground=[("selected", TEXT)])
        style.configure("TEntry", padding=10, fieldbackground=PANEL_ALT, foreground=TEXT)
        style.configure("TButton", padding=9, font=("Segoe UI", 9, "bold"))

    def _label(self, parent, text, size=10, color=TEXT, bold=False):
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color,
                        font=("Segoe UI", size, "bold" if bold else "normal"), anchor="w")

    def _button(self, parent, text, command, active=False):
        return tk.Button(parent, text=text, command=command, bg=ACCENT if active else PANEL_ALT,
                         fg="white" if active else TEXT, activebackground="#829cff",
                         activeforeground="white", relief="flat", bd=0, padx=14, pady=10,
                         font=("Segoe UI", 9, "bold"), cursor="hand2")

    def _shell(self):
        header = tk.Frame(self.root, bg=BG, padx=24, pady=18)
        header.pack(fill="x")
        tk.Label(header, text="MANISHA", bg=BG, fg=TEXT, font=("Segoe UI", 22, "bold")).pack(side="left")
        tk.Label(header, text="  ULTIMATE  /  PERSONAL WORK ASSISTANT", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=10, pady=(9, 0))
        self.status = tk.Label(header, text="● LOCAL APP READY", bg=BG, fg=GREEN, font=("Segoe UI", 9, "bold"))
        self.status.pack(side="right", pady=10)
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        self.sidebar = tk.Frame(body, bg=PANEL, width=210, padx=12, pady=16)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._label(self.sidebar, "WORKSPACE", 9, MUTED, True).pack(fill="x", padx=10, pady=(3, 14))
        self.nav_buttons = {}
        for name in self.NAV:
            btn = tk.Button(self.sidebar, text="  " + name, anchor="w", command=lambda n=name: self.show(n),
                            bg=PANEL, fg=TEXT, activebackground=PANEL_ALT, activeforeground=TEXT,
                            relief="flat", bd=0, padx=12, pady=12, font=("Segoe UI", 10), cursor="hand2")
            btn.pack(fill="x", pady=2)
            self.nav_buttons[name] = btn
        tk.Frame(self.sidebar, bg="#2b3546", height=1).pack(fill="x", pady=18)
        self._label(self.sidebar, "SECURE BY DEFAULT", 9, GREEN, True).pack(fill="x", padx=10)
        self._label(self.sidebar, "API keys stay in Windows Credential Manager.\nNo cloud connection until configured.",
                    9, MUTED).pack(fill="x", padx=10, pady=8)
        self.content = tk.Frame(body, bg=BG, padx=22, pady=10)
        self.content.pack(side="left", fill="both", expand=True)

    def _clear(self):
        for child in self.content.winfo_children():
            child.destroy()

    def _heading(self, title, subtitle):
        self._label(self.content, title, 22, TEXT, True).pack(anchor="w")
        self._label(self.content, subtitle, 10, MUTED).pack(anchor="w", pady=(5, 20))

    def _card(self, parent, title, detail):
        card = tk.Frame(parent, bg=PANEL, padx=18, pady=16)
        self._label(card, title, 11, MUTED, True).pack(anchor="w")
        self._label(card, detail, 18, TEXT, True).pack(anchor="w", pady=(10, 0))
        return card

    def show(self, page):
        self.page = page
        self._clear()
        for name, button in self.nav_buttons.items():
            button.configure(bg="#263654" if name == page else PANEL, fg=TEXT)
        if page == "Dashboard": self._dashboard()
        elif page == "AI Chat": self._chat_page()
        elif page == "Mission Control": self._mission_page()
        elif page == "Skills": self._skills_page()
        elif page == "Settings": self._settings_page()
        elif page == "Diagnostics": self._diagnostics_page()

    def _dashboard(self):
        self._heading("Good day. I'm MANISHA.", "Your workspace for conversations, tasks and assisted workflows.")
        row = tk.Frame(self.content, bg=BG); row.pack(fill="x")
        tasks = self.store.list()
        pending = sum(1 for _, _, state in tasks if state != "completed")
        for title, value in (("TOTAL TASKS", str(len(tasks))), ("OPEN TASKS", str(pending)),
                             ("AI PROVIDER", "Configured" if self.settings.get_api_key() and self.settings.load()["model"] else "Not set")):
            self._card(row, title, value).pack(side="left", fill="x", expand=True, padx=(0, 12))
        panel = tk.Frame(self.content, bg=PANEL, padx=20, pady=20); panel.pack(fill="x", pady=20)
        self._label(panel, "QUICK ACTIONS", 10, MUTED, True).pack(anchor="w")
        actions = tk.Frame(panel, bg=PANEL); actions.pack(fill="x", pady=(14, 0))
        self._button(actions, "Open AI Chat", lambda: self.show("AI Chat"), True).pack(side="left", padx=(0, 8))
        self._button(actions, "Add a task", lambda: self.show("Mission Control")).pack(side="left", padx=8)
        self._button(actions, "Configure provider", lambda: self.show("Settings")).pack(side="left", padx=8)
        self._heading_spacer = tk.Frame(self.content, bg=BG)
        self._label(self.content, "RECENT TASKS", 10, MUTED, True).pack(anchor="w", pady=(5, 8))
        for task_id, title, state in tasks[:5]:
            self._label(self.content, f"  #{task_id}   {title}   ·   {state}", 10, TEXT).pack(anchor="w", pady=5)

    def _chat_page(self):
        self._heading("AI Chat", "Connect an OpenAI-compatible provider in Settings to enable cloud responses.")
        self.chat_log = tk.Text(self.content, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                                wrap="word", padx=16, pady=14, font=("Segoe UI", 10), state="disabled")
        self.chat_log.pack(fill="both", expand=True)
        self._chat_write("MANISHA", "Namaste! I am ready. Configure your provider and API key in Settings to start.")
        bar = tk.Frame(self.content, bg=BG); bar.pack(fill="x", pady=(12, 0))
        self.chat_entry = tk.Entry(bar, bg=PANEL_ALT, fg=TEXT, insertbackground=TEXT, relief="flat",
                                   font=("Segoe UI", 10))
        self.chat_entry.pack(side="left", fill="x", expand=True, ipady=12, padx=(0, 10))
        self.chat_entry.bind("<Return>", lambda event: self.send())
        self._button(bar, "Send message", self.send, True).pack(side="right")

    def _chat_write(self, who, message):
        self.chat_log.configure(state="normal")
        self.chat_log.insert("end", f"{who}\n{message}\n\n")
        self.chat_log.configure(state="disabled")
        self.chat_log.see("end")

    def send(self):
        message = self.chat_entry.get().strip()
        if not message or self.busy: return
        self.chat_entry.delete(0, "end")
        self._chat_write("YOU", message)
        self.history.append({"role": "user", "content": message})

        # Handle explicit, allowlisted desktop-app requests locally.
        app_key = parse_launch_command(message)
        if app_key:
            try:
                app_name = launch_app(app_key)
                reply = f"Opening {app_name} on this computer."
                self.status.configure(text="● LOCAL APP OPENED", fg=GREEN)
            except AppLaunchError as exc:
                reply = str(exc)
                self.status.configure(text="● APP LAUNCH FAILED", fg="#ff9b8f")
            self.history.append({"role": "assistant", "content": reply})
            self._chat_write("MANISHA", reply)
            return

        config = self.settings.load()
        key = self.settings.get_api_key()
        if not config["model"] or not key:
            self._chat_write("MANISHA", "AI provider is not configured. Open Settings, enter your model and API key, then save.")
            return
        self.busy = True
        self.status.configure(text="● CONNECTING TO AI", fg=ACCENT)
        threading.Thread(target=self._ask_provider, args=(config, key, list(self.history)), daemon=True).start()

    def _ask_provider(self, config, key, history):
        try:
            answer = chat_completion(config, key, history)
            self.root.after(0, lambda: self._chat_result(answer, None))
        except ProviderError as exc:
            self.root.after(0, lambda error=str(exc): self._chat_result("", error))

    def _chat_result(self, answer, error):
        self.busy = False
        if error:
            self._chat_write("MANISHA · ERROR", error)
            self.status.configure(text="● PROVIDER ERROR", fg="#ff9b8f")
        else:
            self.history.append({"role": "assistant", "content": answer})
            self._chat_write("MANISHA", answer)
            self.status.configure(text="● AI CONNECTED", fg=GREEN)

    def _mission_page(self):
        self._heading("Mission Control", "Create and track your personal work queue.")
        form = tk.Frame(self.content, bg=PANEL, padx=16, pady=16); form.pack(fill="x")
        self.task_entry = tk.Entry(form, bg=PANEL_ALT, fg=TEXT, insertbackground=TEXT, relief="flat")
        self.task_entry.pack(side="left", fill="x", expand=True, ipady=11, padx=(0, 10))
        self.task_entry.bind("<Return>", lambda event: self.add_task())
        self._button(form, "Add task", self.add_task, True).pack(side="right")
        self.task_list = tk.Listbox(self.content, bg=PANEL, fg=TEXT, selectbackground="#2b3c62",
                                    relief="flat", font=("Segoe UI", 10), activestyle="none")
        self.task_list.pack(fill="both", expand=True, pady=14)
        self.refresh_tasks()

    def add_task(self):
        try:
            self.store.add(self.task_entry.get())
            self.task_entry.delete(0, "end")
            self.refresh_tasks()
        except ValueError as exc:
            messagebox.showwarning("MANISHA", str(exc))

    def refresh_tasks(self):
        if not hasattr(self, "task_list") or not self.task_list.winfo_exists(): return
        self.task_list.delete(0, "end")
        for task_id, title, state in self.store.list():
            self.task_list.insert("end", f"#{task_id}   [{state.upper()}]   {title}")

    def _settings_page(self):
        self._heading("Settings", "Provider credentials are stored separately from ordinary app settings.")
        current = self.settings.load()
        form = tk.Frame(self.content, bg=PANEL, padx=20, pady=20); form.pack(fill="x")
        fields = {}
        for label, key, value in (("Provider type", "provider", current["provider"]),
                                  ("API base URL", "base_url", current["base_url"]),
                                  ("Model name", "model", current["model"])):
            self._label(form, label, 9, MUTED, True).pack(anchor="w", pady=(8, 5))
            entry = tk.Entry(form, bg=PANEL_ALT, fg=TEXT, insertbackground=TEXT, relief="flat")
            entry.insert(0, value); entry.pack(fill="x", ipady=9)
            fields[key] = entry
        self._label(form, "API key (leave blank to keep existing key)", 9, MUTED, True).pack(anchor="w", pady=(14, 5))
        secret = tk.Entry(form, bg=PANEL_ALT, fg=TEXT, insertbackground=TEXT, relief="flat", show="•")
        secret.pack(fill="x", ipady=9)
        note = self._label(form, "Key is never written to settings.json or shown after saving.", 9, MUTED)
        note.pack(anchor="w", pady=10)
        def save():
            try:
                data = {key: widget.get() for key, widget in fields.items()}
                self.settings.save(data, secret.get())
                secret.delete(0, "end")
                messagebox.showinfo("MANISHA", "Provider settings saved securely.")
                self.status.configure(text="● SETTINGS SAVED", fg=GREEN)
            except (ValueError, RuntimeError) as exc:
                messagebox.showerror("Settings", str(exc))
        self._button(form, "Save settings", save, True).pack(anchor="w", pady=(8, 0))
        self._label(self.content, "Compatible with providers exposing the OpenAI chat-completions API.", 9, MUTED).pack(anchor="w", pady=12)

    def _skills_page(self):
        self._heading("Skill Library", "Capability status is shown honestly; unavailable skills are not simulated.")
        items = [
            ("Task management", "IMPLEMENTED", GREEN),
            ("Excel formula / fill / chart utilities", "IMPLEMENTED · BASIC", GREEN),
            ("Cloud AI chat", "NEEDS CONFIGURATION", "#e8b86b"),
            ("Voice, browser control, multi-agent workflows", "NOT IMPLEMENTED", MUTED),
            ("Uniware / GeM integrations", "NOT IMPLEMENTED", MUTED),
            ("Native Excel PivotTables", "NOT IMPLEMENTED", MUTED),
        ]
        for name, state, color in items:
            line = tk.Frame(self.content, bg=PANEL, padx=16, pady=14); line.pack(fill="x", pady=4)
            self._label(line, name, 10, TEXT, True).pack(side="left")
            tk.Label(line, text=state, bg=PANEL, fg=color, font=("Segoe UI", 8, "bold")).pack(side="right")

    def _diagnostics_page(self):
        self._heading("Diagnostics", "Local application status and setup guidance.")
        checks = [
            ("Python UI", "Tkinter desktop shell active"),
            ("Task database", str(DB_PATH)),
            ("Provider model", self.settings.load()["model"] or "Not configured"),
            ("Credential store", "Available" if self.settings.secret_backend else "Unavailable"),
        ]
        for label, value in checks:
            card = tk.Frame(self.content, bg=PANEL, padx=16, pady=14); card.pack(fill="x", pady=5)
            self._label(card, label.upper(), 8, MUTED, True).pack(anchor="w")
            self._label(card, value, 10, TEXT).pack(anchor="w", pady=(5, 0))

def main():
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()

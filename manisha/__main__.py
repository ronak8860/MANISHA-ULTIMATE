import threading, tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from manisha.core.config import APP_DIR, DB_PATH
from manisha.core.tasks import TaskStore

class App:
    def __init__(self, root):
        APP_DIR.mkdir(parents=True,exist_ok=True); self.store=TaskStore(DB_PATH); self.root=root
        root.title('MANISHA ULTIMATE'); root.geometry('900x620'); root.minsize(720,480)
        style=ttk.Style(); style.theme_use('clam')
        top=ttk.Frame(root,padding=18); top.pack(fill='x'); ttk.Label(top,text='MANISHA ULTIMATE',font=('Segoe UI',22,'bold')).pack(anchor='w'); ttk.Label(top,text='Your desktop AI and work assistant').pack(anchor='w')
        body=ttk.Panedwindow(root,orient='horizontal'); body.pack(fill='both',expand=True,padx=18,pady=12)
        left=ttk.Frame(body,padding=10); right=ttk.Frame(body,padding=10); body.add(left,weight=1); body.add(right,weight=3)
        ttk.Label(left,text='Mission Control',font=('Segoe UI',14,'bold')).pack(anchor='w')
        self.task=ttk.Entry(left); self.task.pack(fill='x',pady=8); ttk.Button(left,text='Add task',command=self.add_task).pack(fill='x')
        self.tasks=tk.Listbox(left,height=18); self.tasks.pack(fill='both',expand=True,pady=8); ttk.Button(left,text='Refresh tasks',command=self.refresh).pack(fill='x')
        ttk.Label(right,text='Assistant',font=('Segoe UI',14,'bold')).pack(anchor='w')
        self.chat=tk.Text(right,wrap='word',state='disabled'); self.chat.pack(fill='both',expand=True,pady=8)
        self.entry=ttk.Entry(right); self.entry.pack(fill='x'); self.entry.bind('<Return>',lambda e:self.send())
        ttk.Button(right,text='Send',command=self.send).pack(anchor='e',pady=6)
        self.say('Namaste! I am MANISHA. Add tasks in Mission Control. Configure an AI provider in Settings documentation to enable cloud chat.')
        self.refresh()
    def say(self,msg): self.chat.configure(state='normal'); self.chat.insert('end',msg+'\n\n'); self.chat.configure(state='disabled'); self.chat.see('end')
    def add_task(self):
        try: self.store.add(self.task.get()); self.task.delete(0,'end'); self.refresh()
        except ValueError as e: messagebox.showwarning('MANISHA',str(e))
    def refresh(self): self.tasks.delete(0,'end'); [self.tasks.insert('end',f'#{i} [{s}] {t}') for i,t,s in self.store.list()]
    def send(self):
        msg=self.entry.get().strip()
        if msg: self.say('You: '+msg); self.say('MANISHA: Cloud AI provider is not configured yet. See README for secure setup.'); self.entry.delete(0,'end')
def main():
    root=tk.Tk(); App(root); root.mainloop()
if __name__=='__main__': main()

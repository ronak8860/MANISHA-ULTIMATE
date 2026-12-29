import sqlite3
from pathlib import Path

class TaskStore:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path))
        self.db.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending')")
        self.db.commit()
    def add(self, title):
        title = title.strip()
        if not title: raise ValueError('Task title is required')
        cur = self.db.execute('INSERT INTO tasks(title) VALUES (?)', (title,)); self.db.commit()
        return cur.lastrowid
    def list(self):
        return self.db.execute('SELECT id,title,status FROM tasks ORDER BY id DESC').fetchall()
    def set_status(self, task_id, status):
        if status not in {'pending','in_progress','completed'}: raise ValueError('Invalid status')
        cur = self.db.execute('UPDATE tasks SET status=? WHERE id=?', (status, task_id)); self.db.commit()
        if not cur.rowcount: raise KeyError(task_id)

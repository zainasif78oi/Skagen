import sqlite3
import json
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
import pandas as pd
import re
import os

class DatabaseManager:
    def __init__(self, db_path='skagen.db'):
        self.db_path = db_path
        self.init_database()
        print(f"✅ Database ready: {self.db_path}")
    
    def get_connection(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    
    def init_database(self):
        conn = self.get_connection()
        c = conn.cursor()
        
        # Users table
        c.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT DEFAULT 'employee',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            security_questions TEXT,
            security_answers TEXT,
            is_active INTEGER DEFAULT 1
        )''')
        
        # Tasks table
        c.execute('''CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            title TEXT NOT NULL,
            description TEXT,
            start_time DATETIME,
            end_time DATETIME,
            break_time REAL DEFAULT 0,
            status TEXT DEFAULT 'pending',
            productive_time REAL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )''')
        
        # Assigned tasks table
        c.execute('''CREATE TABLE IF NOT EXISTS assigned_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assigned_by INTEGER,
            assigned_to INTEGER,
            title TEXT NOT NULL,
            description TEXT,
            deadline DATETIME,
            status TEXT DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )''')
        
        conn.commit()
        
        # Create default admins
        admins = [
            ('admin1', 'admin1@skagen.com', 'Skagen@123'),
            ('admin2', 'admin2@skagen.com', 'Skagen@123')
        ]
        
        for username, email, password in admins:
            c.execute("SELECT id FROM users WHERE email=?", (email,))
            if not c.fetchone():
                hashed_pw = generate_password_hash(password)
                c.execute("INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, 'admin')",
                         (username, email, hashed_pw))
        
        conn.commit()
        conn.close()
    
    def create_user(self, username, email, password, questions=None, answers=None):
        """Create new employee user"""
        # Validate password
        if not re.match(r'^[a-zA-Z0-9]{8,}$', password):
            return False, "Password must be 8+ chars, letters & numbers only"
        
        if not email.endswith('@gmail.com'):
            return False, "Gmail address required"
        
        conn = self.get_connection()
        try:
            hashed_pw = generate_password_hash(password)
            c = conn.cursor()
            c.execute("""INSERT INTO users (username, email, password, security_questions, security_answers, role) 
                        VALUES (?, ?, ?, ?, ?, 'employee')""",
                     (username, email, hashed_pw, json.dumps(questions or []), json.dumps(answers or [])))
            conn.commit()
            return True, "User created successfully"
        except sqlite3.IntegrityError:
            return False, "Email already exists"
        except Exception as e:
            return False, str(e)
        finally:
            conn.close()
    
    def authenticate(self, email, password):
        """Login user"""
        conn = self.get_connection()
        user = conn.execute('SELECT * FROM users WHERE email = ? AND is_active = 1', (email,)).fetchone()
        conn.close()
        
        if user and check_password_hash(user['password'], password):
            return dict(user)
        return None
    
    def verify_security(self, email, answers):
        """Verify 2/3 security answers"""
        conn = self.get_connection()
        user = conn.execute('SELECT security_answers FROM users WHERE email = ?', (email,)).fetchone()
        conn.close()
        
        if not user:
            return False
        
        stored = json.loads(user['security_answers'])
        correct = sum(a.lower() == s.lower() for a, s in zip(answers[:3], stored))
        return correct >= 2
    
    def reset_password(self, email, new_password):
        """Reset user password"""
        if not re.match(r'^[a-zA-Z0-9]{8,}$', new_password):
            return False
        
        conn = self.get_connection()
        hashed = generate_password_hash(new_password)
        c = conn.cursor()
        c.execute('UPDATE users SET password = ? WHERE email = ?', (hashed, email))
        conn.commit()
        conn.close()
        return c.rowcount > 0
    
    def get_employee_tasks(self, user_id):
        conn = self.get_connection()
        tasks = conn.execute('SELECT * FROM tasks WHERE user_id = ? ORDER BY id DESC LIMIT 20', (user_id,)).fetchall()
        conn.close()
        return [dict(t) for t in tasks]
    
    def get_assigned_tasks(self, user_id):
        conn = self.get_connection()
        tasks = conn.execute('SELECT * FROM assigned_tasks WHERE assigned_to = ? ORDER BY id DESC', (user_id,)).fetchall()
        conn.close()
        return [dict(t) for t in tasks]
    
    def get_employees(self):
        conn = self.get_connection()
        emps = conn.execute("SELECT * FROM users WHERE role = 'employee'").fetchall()
        conn.close()
        return [dict(e) for e in emps]
    
    def get_users(self):
        conn = self.get_connection()
        users = conn.execute('SELECT * FROM users ORDER BY created_at DESC').fetchall()
        conn.close()
        return [dict(u) for u in users]
    
    def get_all_tasks(self):
        conn = self.get_connection()
        tasks = conn.execute('''SELECT t.*, u.username FROM tasks t 
                               JOIN users u ON t.user_id = u.id 
                               ORDER BY t.id DESC LIMIT 50''').fetchall()
        conn.close()
        return [dict(t) for t in tasks]
    
    def start_task(self, user_id, title, description=""):
        conn = self.get_connection()
        c = conn.cursor()
        c.execute('INSERT INTO tasks (user_id, title, description, start_time, status) VALUES (?, ?, ?, ?, ?)',
                 (user_id, title, description, datetime.now(), 'active'))
        conn.commit()
        task_id = c.lastrowid
        conn.close()
        return task_id
    
    def stop_task(self, task_id, user_id):
        conn = self.get_connection()
        c = conn.cursor()
        c.execute('SELECT start_time FROM tasks WHERE id = ? AND user_id = ?', (task_id, user_id))
        task = c.fetchone()
        
        if task:
            start = datetime.fromisoformat(str(task['start_time']))
            end = datetime.now()
            duration = (end - start).total_seconds()
            c.execute('UPDATE tasks SET end_time = ?, status = "completed", productive_time = ? WHERE id = ?',
                     (end, duration, task_id))
            conn.commit()
            conn.close()
            return True
        conn.close()
        return False
    
    def get_report_data(self):
        conn = self.get_connection()
        data = conn.execute('''SELECT u.username, u.email, COUNT(t.id) as tasks, 
                              SUM(t.productive_time) as productive_time 
                              FROM users u LEFT JOIN tasks t ON u.id = t.user_id 
                              WHERE u.role = 'employee' GROUP BY u.id''').fetchall()
        conn.close()
        return [dict(d) for d in data]
    
    def export_excel(self):
        conn = self.get_connection()
        df = pd.read_sql_query('''SELECT u.username, u.email, t.* FROM tasks t 
                                 JOIN users u ON t.user_id = u.id''', conn)
        conn.close()
        filename = 'skagen_report.xlsx'
        df.to_excel(filename, index=False)
        return filename
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import sqlite3, os, json, io
from datetime import datetime, timedelta
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

app = Flask(__name__)
app.secret_key = 'skagen_ultra_secret_2025'
DATABASE = 'skagen.db'

SECURITY_QUESTIONS = [
    "What was the name of your first pet?",
    "What is your mother's maiden name?",
    "What city were you born in?",
    "What was the name of your first school?",
    "What is your favorite childhood movie?"
]

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db(); c = conn.cursor()
    c.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
            role TEXT DEFAULT 'employee', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS security_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            question TEXT NOT NULL, answer TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            title TEXT NOT NULL, description TEXT, notes TEXT,
            start_time TIMESTAMP, end_time TIMESTAMP, break_start TIMESTAMP,
            total_break_seconds INTEGER DEFAULT 0, status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS assigned_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, assigned_by INTEGER NOT NULL,
            assigned_to INTEGER NOT NULL, title TEXT NOT NULL, description TEXT,
            deadline TEXT, status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (assigned_by) REFERENCES users(id),
            FOREIGN KEY (assigned_to) REFERENCES users(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            message TEXT NOT NULL, is_read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE);
    ''')
    for uname, email in [('Admin One','admin1@skagen.com'),('Admin Two','admin2@skagen.com')]:
        c.execute('SELECT id FROM users WHERE email=?',(email,))
        if not c.fetchone():
            c.execute('INSERT INTO users (username,email,password,role) VALUES (?,?,?,?)',
                (uname, email, generate_password_hash('Skagen@123'), 'admin'))
    conn.commit(); conn.close()

def login_required(f):
    @wraps(f)
    def dec(*a,**k):
        if 'user_id' not in session: flash('Please login.','warning'); return redirect(url_for('login'))
        return f(*a,**k)
    return dec

def admin_required(f):
    @wraps(f)
    def dec(*a,**k):
        if 'user_id' not in session or session.get('role')!='admin': flash('Admin only.','danger'); return redirect(url_for('login'))
        return f(*a,**k)
    return dec

def add_notif(uid, msg):
    conn=get_db(); c=conn.cursor()
    c.execute('INSERT INTO notifications (user_id,message) VALUES (?,?)',(uid,msg))
    conn.commit(); conn.close()

def get_unread(uid):
    conn=get_db(); c=conn.cursor()
    c.execute('SELECT COUNT(*) as n FROM notifications WHERE user_id=? AND is_read=0',(uid,))
    r=c.fetchone(); conn.close(); return r['n'] if r else 0

def prod_secs(task):
    if not task['start_time'] or not task['end_time']: return 0
    try:
        s=datetime.strptime(task['start_time'],'%Y-%m-%d %H:%M:%S')
        e=datetime.strptime(task['end_time'],'%Y-%m-%d %H:%M:%S')
        return max(0,(e-s).total_seconds()-(task['total_break_seconds'] or 0))
    except: return 0

def prod_pct(secs): return min(100, round((secs/(8*3600))*100,1))

# ── AUTH ──────────────────────────────────────
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('admin_dashboard' if session.get('role')=='admin' else 'employee_dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET','POST'])
def login():
    if 'user_id' in session: return redirect(url_for('index'))
    if request.method=='POST':
        email=request.form.get('email','').strip().lower()
        pw=request.form.get('password','')
        conn=get_db(); c=conn.cursor()
        c.execute('SELECT * FROM users WHERE email=?',(email,)); u=c.fetchone(); conn.close()
        if u and check_password_hash(u['password'],pw):
            session.update({'user_id':u['id'],'username':u['username'],'email':u['email'],'role':u['role']})
            flash(f'Welcome back, {u["username"]}!','success')
            return redirect(url_for('admin_dashboard' if u['role']=='admin' else 'employee_dashboard'))
        flash('Invalid credentials.','danger')
    return render_template('login.html')

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method=='POST':
        un=request.form.get('username','').strip()
        em=request.form.get('email','').strip().lower()
        pw=request.form.get('password','')
        cp=request.form.get('confirm_password','')
        if pw!=cp: flash('Passwords do not match.','danger'); return render_template('register.html',questions=SECURITY_QUESTIONS)
        qs=[]
        for i in range(1,4):
            q=request.form.get(f'q{i}',''); a=request.form.get(f'a{i}','').strip().lower()
            if not q or not a: flash(f'Fill security question {i}.','danger'); return render_template('register.html',questions=SECURITY_QUESTIONS)
            qs.append((q,a))
        conn=get_db(); c=conn.cursor()
        c.execute('SELECT id FROM users WHERE email=?',(em,))
        if c.fetchone(): conn.close(); flash('Email already exists.','danger'); return render_template('register.html',questions=SECURITY_QUESTIONS)
        c.execute('INSERT INTO users (username,email,password) VALUES (?,?,?)',(un,em,generate_password_hash(pw)))
        uid=c.lastrowid
        for q,a in qs: c.execute('INSERT INTO security_questions (user_id,question,answer) VALUES (?,?,?)',(uid,q,generate_password_hash(a)))
        conn.commit(); conn.close()
        flash('Registered! Please login.','success'); return redirect(url_for('login'))
    return render_template('register.html',questions=SECURITY_QUESTIONS)

@app.route('/forgot', methods=['GET','POST'])
def forgot():
    step=request.form.get('step','1') if request.method=='POST' else '1'
    if request.method=='POST':
        if step=='1':
            em=request.form.get('email','').strip().lower()
            conn=get_db(); c=conn.cursor()
            c.execute('SELECT * FROM users WHERE email=? AND role="employee"',(em,)); u=c.fetchone()
            if not u: conn.close(); flash('Email not found.','danger'); return render_template('forgot.html',step='1')
            c.execute('SELECT * FROM security_questions WHERE user_id=?',(u['id'],)); qs=c.fetchall(); conn.close()
            session['reset_uid']=u['id']
            return render_template('forgot.html',step='2',questions=qs[:3])
        elif step=='2':
            uid=session.get('reset_uid')
            conn=get_db(); c=conn.cursor()
            c.execute('SELECT * FROM security_questions WHERE user_id=?',(uid,)); qs=c.fetchall(); conn.close()
            ok=all(check_password_hash(qs[i]['answer'],request.form.get(f'a{i}','').strip().lower()) for i in range(min(3,len(qs))))
            if not ok: flash('Wrong answers.','danger'); return render_template('forgot.html',step='2',questions=qs[:3])
            return render_template('forgot.html',step='3')
        elif step=='3':
            uid=session.get('reset_uid')
            np=request.form.get('new_password',''); cp=request.form.get('confirm_password','')
            if np!=cp: flash('Passwords do not match.','danger'); return render_template('forgot.html',step='3')
            conn=get_db(); c=conn.cursor()
            c.execute('UPDATE users SET password=? WHERE id=?',(generate_password_hash(np),uid))
            conn.commit(); conn.close()
            session.pop('reset_uid',None); flash('Password reset! Login now.','success'); return redirect(url_for('login'))
    return render_template('forgot.html',step='1')

@app.route('/logout')
def logout():
    session.clear(); flash('Logged out.','info'); return redirect(url_for('login'))

# ── EMPLOYEE ──────────────────────────────────
@app.route('/dashboard')
@login_required
def employee_dashboard():
    if session.get('role')=='admin': return redirect(url_for('admin_dashboard'))
    uid=session['user_id']; conn=get_db(); c=conn.cursor()
    c.execute('SELECT * FROM tasks WHERE user_id=? AND status IN ("active","on_break") LIMIT 1',(uid,)); active=c.fetchone()
    today=datetime.now().strftime('%Y-%m-%d')
    c.execute('SELECT * FROM tasks WHERE user_id=? AND DATE(created_at)=? ORDER BY created_at DESC',(uid,today)); today_tasks=c.fetchall()
    c.execute('SELECT * FROM tasks WHERE user_id=? AND status="completed" ORDER BY created_at DESC LIMIT 10',(uid,)); completed=c.fetchall()
    c.execute('''SELECT at.*,u.username as by_name FROM assigned_tasks at JOIN users u ON at.assigned_by=u.id
                 WHERE at.assigned_to=? AND at.status="pending" ORDER BY at.created_at DESC''',(uid,)); assigned=c.fetchall()
    c.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 15',(uid,)); notifs=c.fetchall()
    total_p=sum(prod_secs(dict(t)) for t in today_tasks)
    wdata=[]
    for i in range(6,-1,-1):
        day=(datetime.now()-timedelta(days=i)).strftime('%Y-%m-%d')
        lbl=(datetime.now()-timedelta(days=i)).strftime('%a')
        c.execute('SELECT * FROM tasks WHERE user_id=? AND DATE(created_at)=? AND status="completed"',(uid,day)); dt=c.fetchall()
        wdata.append({'day':lbl,'hours':round(sum(prod_secs(dict(t)) for t in dt)/3600,2)})
    conn.close()
    return render_template('employee_dashboard.html',
        active_task=active, today_tasks=today_tasks, completed=completed,
        assigned=assigned, productivity=prod_pct(total_p),
        total_hours=round(total_p/3600,2), notifications=notifs,
        unread_count=get_unread(uid), weekly=json.dumps(wdata))

@app.route('/task/start',methods=['POST'])
@login_required
def task_start():
    d=request.get_json(); uid=session['user_id']; now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn=get_db(); c=conn.cursor()
    c.execute('UPDATE tasks SET status="completed",end_time=? WHERE user_id=? AND status="active"',(now,uid))
    c.execute('INSERT INTO tasks (user_id,title,description,start_time,status) VALUES (?,?,?,?,?)',
              (uid,d.get('title','Task'),d.get('description',''),now,'active'))
    tid=c.lastrowid; conn.commit(); conn.close()
    return jsonify({'success':True,'task_id':tid,'start_time':now})

@app.route('/task/stop',methods=['POST'])
@login_required
def task_stop():
    d=request.get_json(); now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn=get_db(); c=conn.cursor()
    c.execute('UPDATE tasks SET status="completed",end_time=?,notes=? WHERE id=? AND user_id=?',
              (now,d.get('notes',''),d.get('task_id'),session['user_id']))
    c.execute('SELECT * FROM tasks WHERE id=?',(d.get('task_id'),)); t=c.fetchone(); conn.commit(); conn.close()
    p=prod_pct(prod_secs(dict(t))) if t else 0
    return jsonify({'success':True,'end_time':now,'productivity':p})

@app.route('/task/break',methods=['POST'])
@login_required
def task_break():
    d=request.get_json(); now=datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn=get_db(); c=conn.cursor()
    c.execute('UPDATE tasks SET status="on_break",break_start=? WHERE id=? AND user_id=?',(now,d.get('task_id'),session['user_id']))
    conn.commit(); conn.close(); return jsonify({'success':True})

@app.route('/task/resume',methods=['POST'])
@login_required
def task_resume():
    d=request.get_json()
    conn=get_db(); c=conn.cursor()
    c.execute('SELECT * FROM tasks WHERE id=? AND user_id=?',(d.get('task_id'),session['user_id'])); t=c.fetchone()
    if t and t['break_start']:
        try:
            bs=datetime.strptime(t['break_start'],'%Y-%m-%d %H:%M:%S')
            dur=(datetime.now()-bs).total_seconds()
            c.execute('UPDATE tasks SET status="active",total_break_seconds=?,break_start=NULL WHERE id=?',
                      ((t['total_break_seconds'] or 0)+int(dur),t['id']))
        except: c.execute('UPDATE tasks SET status="active",break_start=NULL WHERE id=?',(t['id'],))
    conn.commit(); conn.close(); return jsonify({'success':True})

@app.route('/notifications/mark-read',methods=['POST'])
@login_required
def mark_read():
    conn=get_db(); c=conn.cursor()
    c.execute('UPDATE notifications SET is_read=1 WHERE user_id=?',(session['user_id'],))
    conn.commit(); conn.close(); return jsonify({'success':True})

# ── ADMIN ─────────────────────────────────────
@app.route('/admin')
@admin_required
def admin_dashboard():
    conn=get_db(); c=conn.cursor(); today=datetime.now().strftime('%Y-%m-%d')
    c.execute('SELECT COUNT(*) as n FROM users WHERE role="employee"'); te=c.fetchone()['n']
    c.execute('SELECT COUNT(*) as n FROM tasks WHERE DATE(created_at)=?',(today,)); tt=c.fetchone()['n']
    c.execute('SELECT COUNT(*) as n FROM tasks WHERE status="active"'); ta=c.fetchone()['n']
    c.execute('SELECT COUNT(*) as n FROM tasks WHERE status="completed"'); tc=c.fetchone()['n']
    c.execute('''SELECT u.id,u.username,u.email,u.created_at,
                 (SELECT COUNT(*) FROM tasks t WHERE t.user_id=u.id AND t.status="active") as ac,
                 (SELECT COUNT(*) FROM tasks t WHERE t.user_id=u.id AND t.status="completed") as cc,
                 (SELECT COUNT(*) FROM tasks t WHERE t.user_id=u.id AND DATE(t.created_at)=?) as tc
                 FROM users u WHERE u.role="employee" ORDER BY u.created_at DESC''',(today,)); emps=c.fetchall()
    c.execute('''SELECT t.*,u.username,u.email FROM tasks t JOIN users u ON t.user_id=u.id
                 WHERE t.status IN ("active","on_break") ORDER BY t.start_time DESC'''); live=c.fetchall()
    c.execute('''SELECT t.*,u.username FROM tasks t JOIN users u ON t.user_id=u.id
                 ORDER BY t.created_at DESC LIMIT 20'''); recent=c.fetchall()
    wl=[]; wc=[]
    for i in range(6,-1,-1):
        day=(datetime.now()-timedelta(days=i)).strftime('%Y-%m-%d')
        wl.append((datetime.now()-timedelta(days=i)).strftime('%a'))
        c.execute('SELECT COUNT(*) as n FROM tasks WHERE DATE(created_at)=? AND status="completed"',(day,)); wc.append(c.fetchone()['n'])
    c.execute('''SELECT u.username,u.email,COUNT(t.id) as tc,
                 SUM(CASE WHEN t.status="completed" THEN 1 ELSE 0 END) as cc
                 FROM users u LEFT JOIN tasks t ON t.user_id=u.id WHERE u.role="employee"
                 GROUP BY u.id ORDER BY cc DESC LIMIT 5'''); top=c.fetchall()
    c.execute('''SELECT at.*,u1.username as bn,u2.username as tn FROM assigned_tasks at
                 JOIN users u1 ON at.assigned_by=u1.id JOIN users u2 ON at.assigned_to=u2.id
                 ORDER BY at.created_at DESC LIMIT 10'''); ats=c.fetchall()
    c.execute('SELECT id,username,email FROM users WHERE role="employee"'); all_emps=c.fetchall()
    c.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 15',(session['user_id'],)); notifs=c.fetchall()
    conn.close()
    return render_template('admin_dashboard.html',
        te=te,tt=tt,ta=ta,tc=tc,employees=emps,live=live,recent=recent,
        wl=json.dumps(wl),wc=json.dumps(wc),top=top,ats=ats,
        all_emps=all_emps,notifications=notifs,unread_count=get_unread(session['user_id']))

@app.route('/admin/assign',methods=['POST'])
@admin_required
def assign_task():
    d=request.get_json()
    conn=get_db(); c=conn.cursor()
    c.execute('INSERT INTO assigned_tasks (assigned_by,assigned_to,title,description,deadline) VALUES (?,?,?,?,?)',
              (session['user_id'],d['to'],d['title'],d.get('desc',''),d.get('deadline','')))
    conn.commit(); conn.close()
    add_notif(int(d['to']),f'New task assigned: "{d["title"]}" — Deadline: {d.get("deadline","")}')
    return jsonify({'success':True})

@app.route('/admin/task/edit',methods=['POST'])
@admin_required
def admin_edit_task():
    d=request.get_json(); conn=get_db(); c=conn.cursor()
    c.execute('UPDATE tasks SET title=?,description=?,notes=?,status=? WHERE id=?',
              (d.get('title'),d.get('description'),d.get('notes'),d.get('status'),d.get('id')))
    conn.commit(); conn.close(); return jsonify({'success':True})

@app.route('/admin/task/delete',methods=['POST'])
@admin_required
def admin_del_task():
    d=request.get_json(); conn=get_db(); c=conn.cursor()
    c.execute('DELETE FROM tasks WHERE id=?',(d['id'],)); conn.commit(); conn.close(); return jsonify({'success':True})

@app.route('/admin/users')
@admin_required
def user_mgmt():
    conn=get_db(); c=conn.cursor()
    c.execute('''SELECT u.id,u.username,u.email,u.created_at,
                 COUNT(t.id) as total,
                 SUM(CASE WHEN t.status="completed" THEN 1 ELSE 0 END) as done,
                 SUM(CASE WHEN t.status="active" THEN 1 ELSE 0 END) as active
                 FROM users u LEFT JOIN tasks t ON t.user_id=u.id
                 WHERE u.role="employee" GROUP BY u.id ORDER BY u.created_at DESC'''); users=c.fetchall()
    c.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 15',(session['user_id'],)); notifs=c.fetchall()
    conn.close()
    return render_template('user_management.html',users=users,notifications=notifs,unread_count=get_unread(session['user_id']))

@app.route('/admin/user/edit',methods=['POST'])
@admin_required
def edit_user():
    d=request.get_json(); conn=get_db(); c=conn.cursor()
    c.execute('UPDATE users SET username=?,email=? WHERE id=? AND role="employee"',(d['username'],d['email'],d['id']))
    conn.commit(); conn.close(); return jsonify({'success':True})

@app.route('/admin/user/delete',methods=['POST'])
@admin_required
def del_user():
    d=request.get_json(); conn=get_db(); c=conn.cursor()
    c.execute('DELETE FROM users WHERE id=? AND role="employee"',(d['id'],)); conn.commit(); conn.close(); return jsonify({'success':True})

@app.route('/admin/user/<int:uid>/perf')
@admin_required
def user_perf(uid):
    conn=get_db(); c=conn.cursor()
    c.execute('SELECT * FROM users WHERE id=? AND role="employee"',(uid,)); u=c.fetchone()
    if not u: conn.close(); return jsonify({'error':'Not found'})
    c.execute('SELECT * FROM tasks WHERE user_id=? ORDER BY created_at DESC',(uid,)); tasks=c.fetchall()
    daily=[]
    for i in range(6,-1,-1):
        day=(datetime.now()-timedelta(days=i)).strftime('%Y-%m-%d')
        lbl=(datetime.now()-timedelta(days=i)).strftime('%a')
        dt=[dict(t) for t in tasks if t['created_at'] and t['created_at'].startswith(day)]
        daily.append({'day':lbl,'hours':round(sum(prod_secs(t) for t in dt)/3600,2)})
    conn.close()
    return jsonify({'username':u['username'],'email':u['email'],'total':len(tasks),
        'completed':sum(1 for t in tasks if t['status']=='completed'),'daily':daily})

@app.route('/admin/reports')
@admin_required
def reports():
    conn=get_db(); c=conn.cursor()
    c.execute('SELECT id,username,email FROM users WHERE role="employee"'); emps=c.fetchall()
    c.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 15',(session['user_id'],)); notifs=c.fetchall()
    conn.close()
    return render_template('reports.html',employees=emps,notifications=notifs,unread_count=get_unread(session['user_id']))

@app.route('/admin/reports/data')
@admin_required
def report_data():
    rtype=request.args.get('type','daily'); uid=request.args.get('uid','all')
    df=request.args.get('from',''); dt=request.args.get('to','')
    conn=get_db(); c=conn.cursor()
    q='SELECT t.*,u.username,u.email FROM tasks t JOIN users u ON t.user_id=u.id WHERE 1=1'
    p=[]
    if uid!='all': q+=' AND t.user_id=?'; p.append(int(uid))
    today=datetime.now().strftime('%Y-%m-%d')
    if rtype=='daily': q+=' AND DATE(t.created_at)=?'; p.append(today)
    elif rtype=='weekly': q+=' AND DATE(t.created_at)>=?'; p.append((datetime.now()-timedelta(days=7)).strftime('%Y-%m-%d'))
    elif rtype=='custom' and df and dt: q+=' AND DATE(t.created_at) BETWEEN ? AND ?'; p+=[df,dt]
    q+=' ORDER BY t.created_at DESC'
    c.execute(q,p); rows=c.fetchall(); conn.close()
    out=[]
    for r in rows:
        d=dict(r); ps=prod_secs(d); d['prod_hrs']=round(ps/3600,2); d['prod_pct']=prod_pct(ps); out.append(d)
    return jsonify(out)

@app.route('/admin/reports/export')
@admin_required
def export_report():
    rtype=request.args.get('type','daily'); uid=request.args.get('uid','all')
    df=request.args.get('from',''); dt=request.args.get('to','')
    conn=get_db(); c=conn.cursor()
    q='''SELECT t.id,u.username,u.email,t.title,t.description,t.start_time,t.end_time,
         t.total_break_seconds,t.status,t.notes,t.created_at
         FROM tasks t JOIN users u ON t.user_id=u.id WHERE 1=1'''
    p=[]
    if uid!='all': q+=' AND t.user_id=?'; p.append(int(uid))
    today=datetime.now().strftime('%Y-%m-%d')
    if rtype=='daily': q+=' AND DATE(t.created_at)=?'; p.append(today)
    elif rtype=='weekly': q+=' AND DATE(t.created_at)>=?'; p.append((datetime.now()-timedelta(days=7)).strftime('%Y-%m-%d'))
    elif rtype=='custom' and df and dt: q+=' AND DATE(t.created_at) BETWEEN ? AND ?'; p+=[df,dt]
    q+=' ORDER BY t.created_at DESC'
    c.execute(q,p); rows=c.fetchall(); conn.close()
    wb=openpyxl.Workbook(); ws=wb.active; ws.title='SKAGEN Report'
    hfill=PatternFill('solid',fgColor='2E3191'); hfont=Font(bold=True,color='FFF32F',size=11)
    ca=Alignment(horizontal='center',vertical='center')
    ws.merge_cells('A1:L1'); ws['A1']='SKAGEN – Workforce Productivity Report'
    ws['A1'].font=Font(bold=True,color='2E3191',size=14); ws['A1'].alignment=ca
    ws.merge_cells('A2:L2'); ws['A2']=f'Generated: {datetime.now().strftime("%Y-%m-%d %H:%M")} | Type: {rtype}'
    ws['A2'].font=Font(italic=True,size=9); ws['A2'].alignment=ca
    hdrs=['#','Employee','Email','Task Title','Description','Start','End','Break(min)','Status','Prod.Hours','Productivity%','Notes']
    for ci,h in enumerate(hdrs,1):
        cell=ws.cell(row=4,column=ci,value=h); cell.fill=hfill; cell.font=hfont; cell.alignment=ca
    yfill=PatternFill('solid',fgColor='FFFFF0')
    for ri,row in enumerate(rows,5):
        d=dict(row); ps=prod_secs(d); ph=round(ps/3600,2); pp=prod_pct(ps)
        vals=[ri-4,d['username'],d['email'],d['title'],d.get('description',''),d.get('start_time',''),
              d.get('end_time',''),round((d['total_break_seconds'] or 0)/60,1),d['status'],ph,f'{pp}%',d.get('notes','')]
        for ci,v in enumerate(vals,1):
            cell=ws.cell(row=ri,column=ci,value=v)
            if ri%2==0: cell.fill=yfill
    for ci,w in enumerate([5,18,25,25,28,20,20,11,11,13,13,22],1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width=w
    buf=io.BytesIO(); wb.save(buf); buf.seek(0)
    fname=f'skagen_report_{rtype}_{datetime.now().strftime("%Y%m%d_%H%M")}.xlsx'
    return send_file(buf,as_attachment=True,download_name=fname,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@app.route('/api/live')
@admin_required
def api_live():
    conn=get_db(); c=conn.cursor()
    c.execute('''SELECT t.*,u.username FROM tasks t JOIN users u ON t.user_id=u.id
                 WHERE t.status IN ("active","on_break") ORDER BY t.start_time''')
    tasks=[dict(r) for r in c.fetchall()]
    c.execute('SELECT COUNT(*) as n FROM tasks WHERE status="active"'); a=c.fetchone()['n']
    c.execute('SELECT COUNT(*) as n FROM tasks WHERE status="on_break"'); b=c.fetchone()['n']
    conn.close(); return jsonify({'active':a,'on_break':b,'tasks':tasks})

# Jinja2 custom filters
from datetime import datetime as _dt

@app.template_filter('strptime')
def strptime_filter(value, fmt):
    try: return _dt.strptime(str(value), fmt)
    except: return _dt.now()

@app.context_processor
def inject_now():
    return {'now': _dt.now, 'enumerate': enumerate}

@app.route('/assigned-task/start', methods=['POST'])
@login_required
def start_assigned_task_route():
    d=request.get_json()
    at_id=d.get('assigned_task_id')
    conn=get_db(); c=conn.cursor()
    c.execute('SELECT * FROM assigned_tasks WHERE id=? AND assigned_to=?',(at_id,session['user_id'])); at=c.fetchone()
    if not at: conn.close(); return jsonify({'success':False})
    now=_dt.now().strftime('%Y-%m-%d %H:%M:%S')
    c.execute('INSERT INTO tasks (user_id,title,description,start_time,status) VALUES (?,?,?,?,?)',(session['user_id'],at['title'],at['description'],now,'active'))
    tid=c.lastrowid
    c.execute('UPDATE assigned_tasks SET status="in_progress" WHERE id=?',(at_id,))
    conn.commit(); conn.close()
    return jsonify({'success':True,'task_id':tid,'start_time':now})

@app.route('/task/update-notes', methods=['POST'])
@login_required
def update_notes():
    d=request.get_json()
    conn=get_db(); c=conn.cursor()
    c.execute('UPDATE tasks SET notes=? WHERE id=? AND user_id=?',(d.get('notes',''),d.get('task_id'),session['user_id']))
    conn.commit(); conn.close(); return jsonify({'success':True})

if __name__=='__main__':
    init_db()
    app.run(debug=True,host='0.0.0.0',port=5000)

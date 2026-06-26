from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, session, send_file
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3, subprocess, os, datetime, requests, secrets, string, random, base64, io, re, time, json

app = Flask(__name__)
app.secret_key = 'your-secret-key-here'
login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.init_app(app)
DB_PATH = os.path.join(os.path.dirname(__file__), 'clients.db')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE, email TEXT UNIQUE,
        password_hash TEXT, subscription_plan TEXT DEFAULT 'free_trial',
        subscription_expiry DATE, trial_used INTEGER DEFAULT 0,
        phone_number TEXT, max_clients INTEGER DEFAULT 5,
        is_vip INTEGER DEFAULT 0, verified INTEGER DEFAULT 1,
        custom_message TEXT DEFAULT 'تم انتهاء اشتراكك. يرجى تجديد الاشتراك من فضلك.',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        is_active INTEGER DEFAULT 1,
        company TEXT
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, phone TEXT, name TEXT,
        expiry_date TEXT, status TEXT, demo_sent INTEGER DEFAULT 0,
        tags TEXT, last_interaction DATE, notes TEXT
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT, review_text TEXT, rating INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE, plan TEXT, used INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, plan_name TEXT, start_date DATE, end_date DATE,
        clients_limit INTEGER, price REAL, discount REAL DEFAULT 0,
        is_active INTEGER DEFAULT 1
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS instances (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, name TEXT, phone_number TEXT,
        session_path TEXT, is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, name TEXT, subject TEXT,
        content TEXT, variables TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS scheduled_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER, instance_id INTEGER,
        template_id INTEGER, recipients TEXT,
        scheduled_time DATETIME, status TEXT DEFAULT 'pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id),
        FOREIGN KEY(instance_id) REFERENCES instances(id),
        FOREIGN KEY(template_id) REFERENCES templates(id)
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS message_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        phone TEXT,
        customer_name TEXT,
        message TEXT,
        status TEXT,
        error_message TEXT,
        sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')
    try:
        conn.execute('ALTER TABLE customers ADD COLUMN tags TEXT')
        conn.execute('ALTER TABLE customers ADD COLUMN last_interaction DATE')
        conn.execute('ALTER TABLE customers ADD COLUMN notes TEXT')
        conn.execute('ALTER TABLE users ADD COLUMN company TEXT')
    except: pass
    conn.commit(); conn.close()
init_db()

def generate_code(length=8):
    return secrets.token_hex(length).upper()

def get_subscription_plans():
    return {
        'starter': {'name': 'ستارتر', 'clients': 50, 'price_egp': 299, 'price_usd': 10, 'instances': 1, 'features': ['إدارة عملاء', 'تذكيرات أوتوماتيكية', 'باركود']},
        'business': {'name': 'بزنس', 'clients': 200, 'price_egp': 599, 'price_usd': 20, 'instances': 3, 'features': ['كل ميزات ستارتر', '3 أرقام واتساب', 'قوالب مخصصة', 'تقسيم العملاء']},
        'enterprise': {'name': 'مؤسسات', 'clients': 999, 'price_egp': 999, 'price_usd': 35, 'instances': 10, 'features': ['كل ميزات بزنس', '10 أرقام واتساب', 'جدولة الرسائل', 'تقارير متقدمة', 'دعم VIP']}
    }

@login_manager.user_loader
def load_user(user_id):
    conn = get_db()
    user = conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
    conn.close()
    if user:
        class User:
            def __init__(self, row):
                self.id = row['id']; self.username = row['username']; self.email = row['email']
                self.password_hash = row['password_hash']; self.subscription_plan = row['subscription_plan']
                self.subscription_expiry = row['subscription_expiry']; self.trial_used = row['trial_used']
                self.phone_number = row['phone_number']; self.max_clients = row['max_clients']
                self.is_vip = row['is_vip']; self.verified = row['verified']
                self.custom_message = row['custom_message'] if row['custom_message'] else 'تم انتهاء اشتراكك. يرجى تجديد الاشتراك من فضلك.'
                self.is_active = row['is_active']; self.company = row['company'] if row['company'] else ''
            def is_authenticated(self): return True
            def is_active(self): return True if self.is_active else False
            def is_anonymous(self): return False
            def get_id(self): return str(self.id)
            def has_active_subscription(self):
                if self.username == "admin": return True
                if self.subscription_plan == 'free_trial': return False
                if self.subscription_expiry:
                    expiry_date = datetime.datetime.strptime(self.subscription_expiry, '%Y-%m-%d').date()
                    return expiry_date >= datetime.date.today()
                return False
            def can_add_client(self):
                conn = get_db()
                count = conn.execute('SELECT COUNT(*) as count FROM customers WHERE user_id = ?', (self.id,)).fetchone()['count']
                conn.close()
                return count < self.max_clients
        return User(user)
    return None

@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        u, e, p = request.form.get('username'), request.form.get('email'), request.form.get('password')
        if not u or not e or not p: flash('جميع الحقول مطلوبة','error'); return render_template('register.html')
        conn = get_db()
        if conn.execute('SELECT * FROM users WHERE email = ? OR username = ?', (e, u)).fetchone():
            flash('البريد أو اسم المستخدم موجود','error'); conn.close(); return render_template('register.html')
        hashed = generate_password_hash(p)
        conn.execute('INSERT INTO users (username, email, password_hash, subscription_plan, trial_used, verified, max_clients, custom_message) VALUES (?,?,?,?,?,?,?,?)',
                     (u, e, hashed, 'free_trial', 0, 1, 5, 'تم انتهاء اشتراكك. يرجى تجديد الاشتراك من فضلك.'))
        conn.commit(); conn.close()
        flash('✅ تم التسجيل بنجاح. يمكنك تسجيل الدخول الآن.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        e, p = request.form.get('email'), request.form.get('password')
        if not e or not p: flash('يرجى إدخال البريد وكلمة المرور','error'); return render_template('login.html')
        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE email = ?', (e,)).fetchone()
        conn.close()
        if user and check_password_hash(user['password_hash'], p):
            login_user(load_user(user['id'])); session['just_logged_in'] = True; return redirect(url_for('index'))
        else: flash('بيانات دخول غير صحيحة','error')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout(): logout_user(); return redirect(url_for('login'))

@app.route('/')
@login_required
def index():
    if not current_user.has_active_subscription() and current_user.username != 'admin':
        flash('⚠️ اشتراكك منتهي. يرجى الاشتراك.', 'warning'); return redirect(url_for('pricing'))
    conn = get_db()
    customers = conn.execute('SELECT * FROM customers WHERE user_id = ?', (current_user.id,)).fetchall()
    conn.close()
    return render_template('index.html', customers=customers)

@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (current_user.id,)).fetchone()
    if request.method == "POST":
        phone = request.form.get("phone")
        custom_message = request.form.get("custom_message")
        if phone: conn.execute("UPDATE users SET phone_number = ? WHERE id = ?", (phone, current_user.id))
        if custom_message: conn.execute("UPDATE users SET custom_message = ? WHERE id = ?", (custom_message, current_user.id))
        conn.commit(); flash("✅ تم تحديث البيانات", "success")
        try:
            requests.post(f"http://localhost:3000/session/{current_user.id}/start", timeout=5)
            flash("✅ جاري ربط الحساب... انتظر الباركود", "success")
        except:
            flash("❌ سيرفر الواتساب غير متصل", "error")
        conn.close(); return redirect(url_for("profile"))
    conn.close()
    session_status = False
    try:
        r = requests.get(f"http://localhost:3000/session/{current_user.id}/status", timeout=3)
        if r.status_code == 200: session_status = r.json().get("connected", False)
    except: pass
    return render_template("profile.html", user=user, session_status=session_status)

@app.route('/pricing')
def pricing(): return render_template('pricing.html')

@app.route('/instances')
@login_required
def instances():
    conn = get_db()
    instances = conn.execute('SELECT * FROM instances WHERE user_id = ?', (current_user.id,)).fetchall()
    conn.close()
    return render_template('instances.html', instances=instances)

@app.route('/add_instance', methods=['POST'])
@login_required
def add_instance():
    name = request.form.get('name')
    phone = request.form.get('phone')
    if not name or not phone:
        flash('جميع الحقول مطلوبة', 'error'); return redirect(url_for('instances'))
    conn = get_db()
    plan = get_subscription_plans().get(current_user.subscription_plan, get_subscription_plans()['starter'])
    max_instances = plan['instances']
    count = conn.execute('SELECT COUNT(*) as count FROM instances WHERE user_id = ?', (current_user.id,)).fetchone()['count']
    if count >= max_instances:
        flash(f'لا يمكنك إضافة أكثر من {max_instances} أرقام في باقتك الحالية', 'error')
        conn.close(); return redirect(url_for('instances'))
    session_path = f'instances/tenant_{current_user.id}_{phone}'
    try:
        requests.post(f'http://localhost:3000/session/{current_user.id}_{phone}/start', timeout=5)
    except: pass
    conn.execute('INSERT INTO instances (user_id, name, phone_number, session_path) VALUES (?, ?, ?, ?)',
                 (current_user.id, name, phone, session_path))
    conn.commit(); conn.close()
    flash('✅ تم إضافة الرقم بنجاح، امسح الباركود من التيرمينال', 'success')
    return redirect(url_for('instances'))

@app.route('/templates')
@login_required
def templates():
    conn = get_db()
    templates = conn.execute('SELECT * FROM templates WHERE user_id = ?', (current_user.id,)).fetchall()
    conn.close()
    return render_template('templates.html', templates=templates)

@app.route('/add_template', methods=['POST'])
@login_required
def add_template():
    name = request.form.get('name')
    content = request.form.get('content')
    variables = request.form.get('variables', '')
    if not name or not content:
        flash('جميع الحقول مطلوبة', 'error'); return redirect(url_for('templates'))
    conn = get_db()
    conn.execute('INSERT INTO templates (user_id, name, content, variables) VALUES (?, ?, ?, ?)',
                 (current_user.id, name, content, variables))
    conn.commit(); conn.close()
    flash('✅ تم إضافة القالب', 'success')
    return redirect(url_for('templates'))

@app.route('/schedule')
@login_required
def schedule():
    conn = get_db()
    scheduled = conn.execute('SELECT * FROM scheduled_messages WHERE user_id = ? ORDER BY scheduled_time DESC', (current_user.id,)).fetchall()
    conn.close()
    return render_template('schedule.html', scheduled=scheduled)

@app.route('/add_schedule', methods=['POST'])
@login_required
def add_schedule():
    template_id = request.form.get('template_id')
    scheduled_time = request.form.get('scheduled_time')
    recipients = request.form.get('recipients')
    if not template_id or not scheduled_time or not recipients:
        flash('جميع الحقول مطلوبة', 'error'); return redirect(url_for('schedule'))
    conn = get_db()
    conn.execute('''INSERT INTO scheduled_messages (user_id, template_id, recipients, scheduled_time)
                     VALUES (?, ?, ?, ?)''',
                 (current_user.id, template_id, recipients, scheduled_time))
    conn.commit(); conn.close()
    flash('✅ تم جدولة الرسالة', 'success')
    return redirect(url_for('schedule'))

@app.route('/analytics')
@login_required
def analytics():
    conn = get_db()
    total_customers = conn.execute('SELECT COUNT(*) as count FROM customers WHERE user_id = ?', (current_user.id,)).fetchone()['count']
    active_customers = conn.execute('SELECT COUNT(*) as count FROM customers WHERE user_id = ? AND status = "active"', (current_user.id,)).fetchone()['count']
    expired_customers = conn.execute('SELECT COUNT(*) as count FROM customers WHERE user_id = ? AND status = "inactive"', (current_user.id,)).fetchone()['count']
    messages_sent = conn.execute('SELECT COUNT(*) as count FROM customers WHERE user_id = ? AND demo_sent = 1', (current_user.id,)).fetchone()['count']
    conn.close()
    return render_template('analytics.html', 
                           total=total_customers, active=active_customers, 
                           expired=expired_customers, sent=messages_sent)

@app.route('/logs')
@login_required
def view_logs():
    conn = get_db()
    logs = conn.execute("SELECT * FROM message_logs WHERE user_id = ? ORDER BY sent_at DESC LIMIT 100", (current_user.id,)).fetchall()
    conn.close()
    return render_template('logs.html', logs=logs)

@app.route('/add', methods=['POST'])
@login_required
def add_customer():
    if not current_user.has_active_subscription() and current_user.username != 'admin':
        flash('انتهى اشتراكك. يرجى الشحن من صفحة الأسعار', 'error'); return redirect(url_for('pricing'))
    if not current_user.can_add_client():
        flash('وصلت للحد الأقصى لعدد العملاء.', 'error'); return redirect(url_for('pricing'))
    phone, name, expiry = request.form['phone'], request.form['name'], request.form['expiry']
    conn = get_db()
    conn.execute('INSERT INTO customers (user_id, phone, name, expiry_date, status, demo_sent) VALUES (?, ?, ?, ?, ?, ?)',
                 (current_user.id, phone, name, expiry, 'active', 0))
    conn.commit(); conn.close()
    return redirect(url_for('index'))

@app.route('/delete/<int:id>')
@login_required
def delete_customer(id):
    conn = get_db()
    conn.execute('DELETE FROM customers WHERE id = ? AND user_id = ?', (id, current_user.id))
    conn.commit(); conn.close()
    return redirect(url_for('index'))

@app.route('/send_reminder')
@login_required
def send_reminder():
    if not current_user.has_active_subscription() and current_user.username != 'admin':
        return jsonify({'status': 'انتهى اشتراكك.'}), 403
    subprocess.Popen(['python', os.path.join(os.path.dirname(__file__), 'notify_bot.py')])
    return jsonify({'status': 'تم بدء إرسال التذكيرات'})

@app.route('/run_reminder_now')
@login_required
def run_reminder_now():
    if current_user.username != "admin":
        flash("غير مصرح لك", "error")
        return redirect(url_for("index"))
    script_path = os.path.join(os.path.dirname(__file__), "notify_bot.py")
    subprocess.Popen(["python", script_path])
    flash("✅ تم تشغيل التذكيرات فورياً", "success")
    return redirect(url_for("index"))

@app.route('/send_template', methods=['POST'])
@login_required
def send_template():
    template_id = request.form.get('template_id')
    phone = request.form.get('phone')
    if not template_id or not phone:
        flash('جميع الحقول مطلوبة', 'error')
        return redirect(url_for('index'))

    conn = get_db()
    template = conn.execute('SELECT * FROM templates WHERE id = ? AND user_id = ?', (template_id, current_user.id)).fetchone()
    customer = conn.execute('SELECT * FROM customers WHERE phone = ? AND user_id = ?', (phone, current_user.id)).fetchone()

    if not template:
        flash('القالب غير موجود', 'error')
        conn.close()
        return redirect(url_for('index'))

    content = template['content']
    variables = {
        '{name}': customer['name'] if customer else phone,
        '{phone}': phone,
        '{expiry}': customer['expiry_date'] if customer else 'غير محدد',
        '{company}': current_user.company if current_user.company else 'شركتك',
        '{today}': datetime.date.today().isoformat(),
        '{days_left}': str((datetime.datetime.strptime(customer['expiry_date'], '%Y-%m-%d').date() - datetime.date.today()).days) if customer and customer['expiry_date'] else '0'
    }
    for var, value in variables.items():
        content = content.replace(var, str(value))

    try:
        r = requests.post(f'http://localhost:3000/session/{current_user.id}/send',
                          json={'number': phone, 'message': content}, timeout=30)
        if r.status_code == 200:
            flash('✅ تم إرسال الرسالة المخصصة', 'success')
        else:
            flash('❌ فشل الإرسال', 'error')
    except:
        flash('❌ سيرفر الواتساب غير متصل', 'error')
    conn.close()
    return redirect(url_for('index'))

@app.route('/preview_template', methods=['POST'])
@login_required
def preview_template():
    template_id = request.form.get('template_id')
    phone = request.form.get('phone')
    if not template_id or not phone:
        return jsonify({'error': 'جميع الحقول مطلوبة'}), 400

    conn = get_db()
    template = conn.execute('SELECT * FROM templates WHERE id = ? AND user_id = ?', (template_id, current_user.id)).fetchone()
    customer = conn.execute('SELECT * FROM customers WHERE phone = ? AND user_id = ?', (phone, current_user.id)).fetchone()
    conn.close()

    if not template:
        return jsonify({'error': 'القالب غير موجود'}), 404

    content = template['content']
    variables = {
        '{name}': customer['name'] if customer else phone,
        '{phone}': phone,
        '{expiry}': customer['expiry_date'] if customer else 'غير محدد',
        '{company}': current_user.company if current_user.company else 'شركتك',
        '{today}': datetime.date.today().isoformat(),
        '{days_left}': str((datetime.datetime.strptime(customer['expiry_date'], '%Y-%m-%d').date() - datetime.date.today()).days) if customer and customer['expiry_date'] else '0'
    }
    for var, value in variables.items():
        content = content.replace(var, str(value))

    return jsonify({'preview': content})

@app.route('/add_review', methods=['POST'])
def add_review():
    name, text, rating = request.form.get('name', 'زائر'), request.form.get('review_text'), request.form.get('rating', 5)
    if not text: return jsonify({'error': 'نص التعليق مطلوب'}), 400
    conn = get_db()
    conn.execute('INSERT INTO reviews (name, review_text, rating) VALUES (?, ?, ?)', (name, text, rating))
    conn.commit(); conn.close()
    return jsonify({'status': 'تم إضافة تعليقك'})

@app.route('/get_reviews')
def get_reviews():
    conn = get_db()
    reviews = conn.execute('SELECT name, review_text, rating, created_at FROM reviews ORDER BY created_at DESC').fetchall()
    conn.close()
    fake_reviews = [
        {'name': 'أحمد المصري', 'review_text': 'البرنامج ده خيال! بيسهل عليا الشغل أوي.', 'rating': 5, 'created_at': '2026-06-20'},
        {'name': 'سارة محمد', 'review_text': 'بجد البرنامج تحفة، ربنا يبارك في المهندس حسام', 'rating': 5, 'created_at': '2026-06-21'},
        {'name': 'كريم علي', 'review_text': 'أفضل برنامج إدارة عملاء شفته في حياتي', 'rating': 4, 'created_at': '2026-06-22'},
        {'name': 'منى يوسف', 'review_text': 'الشات الذكي بيضحك أوي 😂 البرنامج جامد', 'rating': 5, 'created_at': '2026-06-23'},
        {'name': 'محمد إبراهيم', 'review_text': 'ربنا يكرم المهندس حسام، البرنامج ده غير حياتي', 'rating': 5, 'created_at': '2026-06-23'}
    ]
    all_reviews = list(reviews) + fake_reviews
    random.shuffle(all_reviews)
    return jsonify(all_reviews[:20])

@app.route("/chat")
@login_required
def chat_page():
    return render_template("chat.html")

@app.route('/chat', methods=['POST'])
def chat_api():
    import requests
    import random
    msg = request.json.get('message', '').strip()
    CONTACT = "01099076738"
API_KEY = os.environ.get("GEMINI_API_KEY", "")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={API_KEY}"
    
    try:
        payload = {
            "contents": [{
                "parts": [{"text": f"أنت بوت واتساب مصري ذكي ومرح. أجب على السؤال التالي بشكل مختصر وودود:\n\n{msg}"}]
            }]
        }
        r = requests.post(url, json=payload, timeout=10)
        if r.status_code == 200:
            data = r.json()
            reply = data.get('candidates', [{}])[0].get('content', {}).get('parts', [{}])[0].get('text', 'آسف، مش فاهم قصدك 😅')
            return jsonify({'reply': reply})
        else:
            raise Exception(f"HTTP {r.status_code}")
    except Exception as e:
        print(f"⚠️ Gemini Error: {e}")
        reply = fallback_reply(msg)
        return jsonify({'reply': reply})

def fallback_reply(msg):
    msg = msg.lower()
    responses = {
        'مرحبا': 'أهلاً بك! نورت البرنامج يا كبير 😎',
        'السلام عليكم': 'وعليكم السلام ورحمة الله وبركاته 🌙',
        'عامل ايه': 'أنا زي الفل 😎، وإنت؟',
        'اخبار': 'كل حاجة تمام 😊، وإنت؟',
        'كيف الحال': 'الحمد لله، أنا مبسوط إنك هنا ❤️',
        'شكرا': 'الشكر لله، أنت نورتينا ❤️🌊',
        'مميزات': '📌 المميزات: إدارة عملاء، تذكيرات أوتوماتيكية، باركود، تقارير، اشتراكات مرنة.',
        'اسعار': '💰 الأسعار: أساسي 60$ (20 عميل)، احترافي 120$ (50 عميل)، عمال 200$ (100 عميل)، ممتاز 350$ (200 عميل)، مؤسسات 600$ (500 عميل).',
        'باقات': '💎 الباقات: أساسي، احترافي، عمال، ممتاز، مؤسسات. الأسعار تبدأ من 60$.',
        'مساعدة': f'🛎️ للمساعدة: اتصل بنا على {CONTACT} أو شوف الباقات في صفحة الأسعار.',
        'مصر': '🏛️ مصر أم الدنيا! تحيا مصر 🇪🇬',
        'نكتة': '😂 ليه الفلوس بتخاف مني؟ لأنها عارفة إني هصرفها كلها!',
        'حب': 'أنا كمان بحبك ❤️❤️',
        'حسام': 'المهندس حسام الدين 💎 هو مؤسس بوت واتساب المصري. راجل عظيم ❤️',
        'ربط': '🔗 لربط واتساب: اذهب إلى "حسابي" ← أدخل رقمك ← امسح الباركود من واتساب.',
        'تسجيل': '📝 سجل حسابك من صفحة "إنشاء حساب" ببساطة.',
        'تذكير': '⏰ التذكيرات بتشتغل تلقائياً كل يوم الساعة 9 صباحاً.'
    }
    for key in responses:
        if key in msg:
            return responses[key]
    return 'حلوة أوي 😂، بس أنا لسه متعلمش الكلام ده. قولي حاجة تانية'

@app.route("/admin/dashboard")
@login_required
def admin_dashboard():
    if current_user.username != "admin":
        flash("غير مصرح لك", "error")
        return redirect(url_for("index"))
    conn = get_db()
    total_users = conn.execute("SELECT COUNT(*) as count FROM users").fetchone()["count"]
    active_users = conn.execute("SELECT COUNT(*) as count FROM users WHERE is_active = 1").fetchone()["count"]
    expired_users = conn.execute("SELECT COUNT(*) as count FROM users WHERE subscription_expiry < date('now') AND subscription_plan != 'free_trial'").fetchone()["count"]
    trial_users = conn.execute("SELECT COUNT(*) as count FROM users WHERE subscription_plan == 'free_trial'").fetchone()["count"]
    users = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    codes = conn.execute("SELECT * FROM codes WHERE used = 0 ORDER BY created_at DESC").fetchall()
    subscriptions = conn.execute("""SELECT u.username, s.plan_name, s.start_date, s.end_date, s.clients_limit, s.is_active
                                     FROM subscriptions s JOIN users u ON s.user_id = u.id ORDER BY s.id DESC LIMIT 20""").fetchall()
    conn.close()
    return render_template("admin_dashboard.html",
                           total_users=total_users, active_users=active_users,
                           expired_users=expired_users, trial_users=trial_users,
                           users=users, codes=codes, subscriptions=subscriptions,
                           today=datetime.date.today().isoformat())

@app.route('/admin/generate_codes', methods=['GET','POST'])
@login_required
def admin_generate_codes():
    if current_user.username != 'admin':
        flash('غير مصرح لك', 'error'); return redirect(url_for('index'))
    if request.method == 'POST':
        plan, count = request.form.get('plan', 'basic'), int(request.form.get('count', 5))
        codes = []; conn = get_db()
        for _ in range(count):
            code = generate_code()
            conn.execute('INSERT INTO codes (code, plan, used) VALUES (?, ?, ?)', (code, plan, 0))
            codes.append(code)
        conn.commit(); conn.close()
        flash(f'✅ تم توليد {len(codes)} كود', 'success')
        return render_template('admin_codes.html', codes=codes, plan=plan)
    return render_template('admin_codes.html', codes=None)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5001)

@app.route("/session/qr/<path:tenant_id>")
def get_qr(tenant_id):
    import requests
    try:
        r = requests.get(f"http://localhost:3000/session/{tenant_id}/qr", timeout=5)
        return r.content, 200, {"Content-Type": "image/png"}
    except:
        return "QR not found", 404


import pandas as pd
import io

@app.route("/export_customers")
@login_required
def export_customers():
    conn = get_db()
    customers = conn.execute("SELECT phone, name, expiry_date, status FROM customers WHERE user_id = ?", (current_user.id,)).fetchall()
    conn.close()
    df = pd.DataFrame([dict(row) for row in customers])
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="العملاء")
    output.seek(0)
    return send_file(output, download_name=f"customers_{datetime.date.today()}.xlsx", as_attachment=True)

@app.route("/import_customers", methods=["POST"])
@login_required
def import_customers():
    if "file" not in request.files:
        flash("❌ لم يتم اختيار ملف", "error")
        return redirect(url_for("index"))
    file = request.files["file"]
    if file.filename == "":
        flash("❌ اسم الملف فارغ", "error")
        return redirect(url_for("index"))
    try:
        if file.filename.endswith(".csv"):
            df = pd.read_csv(file)
        else:
            df = pd.read_excel(file, engine="openpyxl")
    except Exception as e:
        flash(f"❌ خطأ في قراءة الملف: {e}", "error")
        return redirect(url_for("index"))
    
    required = ["phone", "name", "expiry_date"]
    if not all(col in df.columns for col in required):
        flash("❌ الملف يجب أن يحتوي على أعمدة: phone, name, expiry_date", "error")
        return redirect(url_for("index"))
    
    conn = get_db()
    added = 0
    for _, row in df.iterrows():
        try:
            conn.execute("INSERT INTO customers (user_id, phone, name, expiry_date, status) VALUES (?, ?, ?, ?, ?)",
                         (current_user.id, str(row["phone"]), str(row["name"]), str(row["expiry_date"]), "active"))
            added += 1
        except:
            pass
    conn.commit()
    conn.close()
    flash(f"✅ تم استيراد {added} عميل بنجاح", "success")
    return redirect(url_for("index"))


@app.route('/start_session')
@login_required
def start_session():
    try:
        requests.post(f"http://localhost:3000/session/{current_user.id}/start", timeout=5)
        flash('✅ جاري تحضير الباركود... امسحه من صفحة الملف الشخصي', 'success')
    except Exception as e:
        flash(f'❌ سيرفر الواتساب غير متصل: {e}', 'error')
    return redirect(url_for('profile'))

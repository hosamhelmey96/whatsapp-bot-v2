const sqlite3 = require('sqlite3');
const path = require('path');

// ========== 1. قاعدة البيانات ==========
const db = new sqlite3.Database(path.join(__dirname, 'saas_data.db'));

db.run(`
  CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenantId TEXT UNIQUE,
    name TEXT,
    phone TEXT,
    expiryDate TEXT,
    status TEXT DEFAULT 'active'
  )
`);

db.run(`
  CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenantId TEXT,
    phone TEXT,
    message TEXT,
    status TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
  )
`);

// ========== 2. دالة التأخير العشوائي (Anti-Ban) ==========
function getRandomDelay() {
  const min = 8000;   // 8 ثواني
  const max = 25000;  // 25 ثانية
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

// ========== 3. استبدال المتغيرات الديناميكية ==========
function replaceVariables(text, client) {
  return text
    .replace(/{name}/g, client.name || 'عميلنا العزيز')
    .replace(/{date}/g, client.expiryDate || 'قريباً');
}

// ========== 4. دالة الإرسال الذكي (مع التأخير والتسجيل) ==========
async function sendSmartMessage(sock, tenantId, phone, rawMessage, client) {
  const finalMessage = replaceVariables(rawMessage, client);
  const jid = phone.includes('@s.whatsapp.net') ? phone : `${phone}@s.whatsapp.net`;
  
  try {
    // محاكاة التأخير البشري
    const waitTime = getRandomDelay();
    console.log(`⏳ [${tenantId}] ننتظر ${(waitTime/1000).toFixed(1)} ثانية قبل الإرسال...`);
    await delay(waitTime);

    // الإرسال الفعلي
    await sock.sendMessage(jid, { text: finalMessage });
    
    // تسجيل النجاح
    db.run('INSERT INTO logs (tenantId, phone, message, status) VALUES (?, ?, ?, ?)', 
      [tenantId, phone, finalMessage, 'success']);
    console.log(`✅ [${tenantId}] تم الإرسال إلى ${phone}`);
    return { success: true };
  } catch (err) {
    // تسجيل الفشل
    db.run('INSERT INTO logs (tenantId, phone, message, status) VALUES (?, ?, ?, ?)', 
      [tenantId, phone, finalMessage, 'failed']);
    console.log(`❌ [${tenantId}] فشل الإرسال إلى ${phone}: ${err.message}`);
    return { success: false, error: err.message };
  }
}

// ========== 5. دالة الجدولة التلقائية (Scheduler) ==========
function startScheduler(sessionsGetter) {
  // تشغيل كل 24 ساعة (أو جرب كل دقيقة للاختبار، لكن هنخليها كل ساعة)
  setInterval(async () => {
    console.log('🔄 [Scheduler] جارٍ فحص الاشتراكات المنتهية...');
    const today = new Date().toISOString().split('T')[0];
    
    db.all('SELECT * FROM clients WHERE expiryDate <= ? AND status = "active"', [today], async (err, rows) => {
      if (err) return console.error(err);
      
      for (const client of rows) {
        const sessions = sessionsGetter();
        const session = sessions[client.tenantId];
        if (session && session.isConnected) {
          const msg = `مرحباً {name}، اشتراكك انتهى بتاريخ {date}. يرجى التجديد للحفاظ على الخدمة.`;
          await sendSmartMessage(session.sock, client.tenantId, client.phone, msg, client);
          // تحديث الحالة في قاعدة البيانات
          db.run('UPDATE clients SET status = "expired" WHERE id = ?', [client.id]);
        }
      }
    });
  }, 60 * 60 * 1000); // كل ساعة (للاختبار)، وفي الإنتاج تخليها 24 ساعة: 24 * 60 * 60 * 1000
  
  console.log('⏰ [Scheduler] بدأ العمل بنجاح (فحص كل ساعة)');
}

// ========== 6. ربط المميزات بالسيرفر (Express) ==========
function initSaaS(app, getSessions) {
  
  // إضافة عميل جديد
  app.post('/api/client', (req, res) => {
    const { tenantId, name, phone, expiryDate } = req.body;
    if (!tenantId || !name || !phone) {
      return res.status(400).json({ error: 'بيانات ناقصة' });
    }
    db.run('INSERT OR REPLACE INTO clients (tenantId, name, phone, expiryDate) VALUES (?, ?, ?, ?)',
      [tenantId, name, phone, expiryDate || '2099-12-31'], 
      function(err) {
        if (err) return res.status(500).json({ error: err.message });
        res.json({ success: true, id: this.lastID });
      });
  });

  // عرض جميع العملاء
  app.get('/api/clients', (req, res) => {
    db.all('SELECT * FROM clients ORDER BY id DESC', (err, rows) => {
      if (err) return res.status(500).json({ error: err.message });
      res.json(rows);
    });
  });

  // إرسال رسالة لعميل واحد (مع التأخير التلقائي)
  app.post('/api/send', async (req, res) => {
    const { tenantId, phone, message } = req.body;
    if (!tenantId || !phone || !message) {
      return res.status(400).json({ error: 'بيانات ناقصة' });
    }

    const sessions = getSessions();
    const session = sessions[tenantId];
    if (!session || !session.isConnected) {
      return res.status(503).json({ error: `الجلسة ${tenantId} غير متصلة` });
    }

    // جلب بيانات العميل من قاعدة البيانات
    db.get('SELECT * FROM clients WHERE tenantId = ?', [tenantId], async (err, client) => {
      if (err) return res.status(500).json({ error: err.message });
      if (!client) {
        // لو مفيش عميل، استخدم بيانات افتراضية
        const defaultClient = { name: 'عميل', expiryDate: 'غير محدد' };
        const result = await sendSmartMessage(session.sock, tenantId, phone, message, defaultClient);
        return res.json(result);
      }
      const result = await sendSmartMessage(session.sock, tenantId, phone, message, client);
      res.json(result);
    });
  });

  // عرض سجلات الإرسال (آخر 100)
  app.get('/logs', (req, res) => {
    db.all('SELECT * FROM logs ORDER BY id DESC LIMIT 100', (err, rows) => {
      if (err) return res.status(500).json({ error: err.message });
      // تحويل الحالة إلى إيموجي
      const formatted = rows.map(row => ({
        ...row,
        statusIcon: row.status === 'success' ? '🟢' : row.status === 'failed' ? '🔴' : '🟡'
      }));
      res.json(formatted);
    });
  });

  // تشغيل الجدولة
  startScheduler(getSessions);

  console.log('🧩 [SaaS Module] تم تحميل جميع المميزات بنجاح!');
  console.log('📌 /api/clients -> عرض العملاء');
  console.log('📌 /api/send -> إرسال رسالة (مع تأخير عشوائي)');
  console.log('📌 /logs -> عرض السجلات');
}

module.exports = { initSaaS, sendSmartMessage, db };

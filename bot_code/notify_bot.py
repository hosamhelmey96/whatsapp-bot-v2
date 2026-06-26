import sqlite3, datetime, requests, time, os, random

DB_FILE = "clients.db"
BASE_API = "http://localhost:3000"

def log_message(user_id, phone, name, message, status, error=""):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("INSERT INTO message_logs (user_id, phone, customer_name, message, status, error_message) VALUES (?, ?, ?, ?, ?, ?)",
              (user_id, phone, name, message, status, error))
    conn.commit()
    conn.close()

def get_user_custom_message(user_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT custom_message FROM users WHERE id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row and row[0] else "تم انتهاء اشتراكك. يرجى تجديد الاشتراك من فضلك."

def send_whatsapp(user_id, phone, name):
    message = get_user_custom_message(user_id).replace("{name}", name)
    if not message:
        message = f"عزيزي {name}، تم انتهاء اشتراكك. يرجى تجديد الاشتراك من فضلك."
    
    url = f"{BASE_API}/session/{user_id}/send"
    try:
        r = requests.post(url, json={"number": phone, "message": message}, timeout=30)
        if r.status_code == 200:
            log_message(user_id, phone, name, message, "✅ تم الإرسال")
            return True
        else:
            log_message(user_id, phone, name, message, "❌ فشل", f"HTTP {r.status_code}")
            return False
    except Exception as e:
        log_message(user_id, phone, name, message, "❌ خطأ", str(e))
        print(f"❌ خطأ: {e}")
        return False

def daily_job():
    print(f"▶️ تشغيل المهمة - {datetime.datetime.now()}")
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    today = datetime.date.today().isoformat()
    c.execute("SELECT user_id, phone, name FROM customers WHERE expiry_date = ? AND status = 'active'", (today,))
    customers = c.fetchall()
    
    if not customers:
        print("📭 لا يوجد عملاء منتهية اشتراكاتهم اليوم.")
        conn.close()
        return

    for user_id, phone, name in customers:
        success = send_whatsapp(user_id, phone, name)
        if success:
            c.execute("UPDATE customers SET status = 'inactive' WHERE phone = ?", (phone,))
            conn.commit()
            print(f"✅ تم الإرسال إلى {name}")
        else:
            print(f"❌ فشل الإرسال إلى {name}")
        delay = random.randint(5, 15)
        time.sleep(delay)
    
    conn.close()
    print("✅ انتهت المهمة.")

if __name__ == "__main__":
    daily_job()

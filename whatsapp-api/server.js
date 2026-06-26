const express = require('express');
const { default: makeWASocket, useMultiFileAuthState, DisconnectReason } = require('@whiskeysockets/baileys');
const qrcode = require('qrcode-terminal');
const path = require('path');
const fs = require('fs');

const app = express();
app.use(express.json());

const sessions = {};
const SESSIONS_DIR = path.join(__dirname, 'sessions');
if (!fs.existsSync(SESSIONS_DIR)) fs.mkdirSync(SESSIONS_DIR, { recursive: true });

async function startBot(tenantId) {
    const authFolder = path.join(SESSIONS_DIR, `tenant_${tenantId}`);
    const { state, saveCreds } = await useMultiFileAuthState(authFolder);

    const sock = makeWASocket({
        auth: state,
        browser: ['WhatsAppBot', 'Chrome', '120.0.0.0']
    });

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('connection.update', async (update) => {
        const { connection, lastDisconnect, qr, pairingCode } = update;

        if (pairingCode) {
            console.log(`\n🔑 كود الربط لـ [${tenantId}]: ${pairingCode}`);
            console.log('📱 افتح واتساب > إعدادات > الأجهزة المرتبطة > ربط جهاز > أدخل الكود\n');
        }

        if (qr) {
            console.log(`\n📱 [${tenantId}] امسح الـ QR ده من واتساب:`);
            qrcode.generate(qr, { small: true });
            console.log('\n');
        }

        if (connection === 'close') {
            const shouldReconnect = lastDisconnect?.error?.output?.statusCode !== DisconnectReason.loggedOut;
            console.log(`❌ [${tenantId}] انقطع، إعادة محاولة: ${shouldReconnect}`);
            if (shouldReconnect) {
                setTimeout(() => startBot(tenantId), 5000);
            } else {
                delete sessions[tenantId];
                console.log(`🚫 [${tenantId}] تم تسجيل الخروج نهائياً`);
            }
        } else if (connection === 'open') {
            console.log(`✅ [${tenantId}] تم الاتصال بنجاح!`);
            sessions[tenantId] = { sock, isConnected: true };
        }
    });

    return sock;
}

// Endpoint لبدء الجلسة مع دعم إرسال الرقم للحصول على Pairing Code
app.post('/session/:tenantId/start', async (req, res) => {
    const tenantId = req.params.tenantId;
    const { phone } = req.body;

    if (sessions[tenantId]?.isConnected) {
        return res.json({ status: 'already_running', tenantId });
    }

    try {
        const sock = await startBot(tenantId);
        
        // إذا تم إرسال رقم، نطلب Pairing Code فوراً
        if (phone) {
            try {
                await sock.requestPairingCode(phone);
                console.log(`📲 جاري طلب كود الربط للرقم ${phone}...`);
                res.json({ status: 'pairing_requested', tenantId, phone });
            } catch (err) {
                console.log(`⚠️ فشل طلب الكود: ${err.message}`);
                res.json({ status: 'qr_fallback', tenantId, message: 'تم طلب QR كبديل' });
            }
        } else {
            res.json({ status: 'waiting_for_qr', tenantId });
        }
    } catch (err) {
        res.status(500).json({ error: err.message });
    }
});

app.get('/session/:tenantId/status', (req, res) => {
    const tenantId = req.params.tenantId;
    const session = sessions[tenantId];
    res.json({
        tenantId,
        exists: !!session,
        connected: session?.isConnected || false
    });
});

const PORT = 3000;
app.listen(PORT, () => {
    console.log(`\n🚀 API على http://localhost:${PORT}`);
    console.log('📌 استخدم POST /session/:tenantId/start لبدء الجلسة');
    console.log('📌 مثال مع الرقم: curl -X POST http://localhost:3000/session/1/start -H "Content-Type: application/json" -d \'{"phone":"201095121500"}\'\n');
});

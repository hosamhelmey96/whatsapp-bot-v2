app.listen(PORT, () => {
    console.log(`🚀 API on http://localhost:${PORT}`);
    console.log('📌 استخدم /session/:tenantId/start لبدء الجلسة');
});

initSaaS(app, () => sessions);

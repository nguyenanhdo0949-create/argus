/**
 * Admin Panel JS v2.0
 * Tính năng: Tab switching, Donut chart, Search/filter, Lightbox
 */
(function () {
    'use strict';

    // ── Chart Colors ────────────────────────────────────
    const COLORS = [
        '#ef4444', '#f59e0b', '#6366f1', '#10b981',
        '#3b82f6', '#a855f7', '#06b6d4', '#f97316', '#ec4899'
    ];
    // Guard: only set Chart defaults if Chart.js is loaded
    if (typeof Chart !== 'undefined') {
        Chart.defaults.color = '#94a3b8';
        Chart.defaults.borderColor = 'rgba(255,255,255,0.07)';
    }

    // ── Tab Switching ────────────────────────────────────
    window.switchTab = function(tabId, btn) {
        document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        const tab = document.getElementById(tabId);
        if (tab) tab.classList.add('active');
        if (btn) btn.classList.add('active');
    };

    // ── Table Search/Filter ──────────────────────────────
    window.filterTable = function(tableId, query) {
        const table = document.getElementById(tableId);
        if (!table) return;
        const rows = table.querySelectorAll('tbody tr');
        const q    = query.toLowerCase().trim();
        rows.forEach(row => {
            const text = row.textContent.toLowerCase();
            row.style.display = (!q || text.includes(q)) ? '' : 'none';
        });
    };

    // ── Load & Render Violation Type Chart ───────────────
    function loadViolationTypeChart() {
        const ctx = document.getElementById('violation-type-chart');
        if (!ctx) return;

        fetch('/api/violations/types')
            .then(r => r.json())
            .then(data => {
                if (!data || data.length === 0) {
                    drawNoDataText(ctx, 'Chưa có vi phạm');
                    return;
                }
                new Chart(ctx, {
                    type: 'doughnut',
                    data: {
                        labels: data.map(d => d.type),
                        datasets: [{
                            data: data.map(d => d.count),
                            backgroundColor: COLORS,
                            borderColor: '#111827',
                            borderWidth: 2,
                        }]
                    },
                    options: {
                        responsive: true, maintainAspectRatio: false,
                        plugins: {
                            legend: {
                                position: 'right',
                                labels: { font: { size: 10 }, padding: 8, boxWidth: 12 }
                            },
                            tooltip: {
                                callbacks: {
                                    label: ctx => ` ${ctx.label}: ${ctx.parsed} vi phạm`
                                }
                            }
                        },
                        cutout: '62%',
                    }
                });
            })
            .catch(() => drawNoDataText(ctx, 'Không tải được dữ liệu'));
    }

    // ── Load & Render Recent Violations Chart ────────────
    function loadRecentViolationsChart() {
        const ctx = document.getElementById('recent-violations-chart');
        if (!ctx) return;

        fetch('/api/violations')
            .then(r => r.json())
            .then(data => {
                if (!data || data.length === 0) {
                    drawNoDataText(ctx, 'Chưa có vi phạm');
                    return;
                }

                // Nhóm theo loại, lấy 24h gần nhất
                const typeCounts = {};
                data.forEach(v => {
                    typeCounts[v.type] = (typeCounts[v.type] || 0) + 1;
                });
                const sorted = Object.entries(typeCounts)
                    .sort((a,b) => b[1]-a[1])
                    .slice(0, 8);

                new Chart(ctx, {
                    type: 'bar',
                    data: {
                        labels: sorted.map(d => d[0].replace('_',' ')),
                        datasets: [{
                            label: 'Số lần',
                            data: sorted.map(d => d[1]),
                            backgroundColor: COLORS.slice(0, sorted.length),
                            borderRadius: 6,
                            borderSkipped: false,
                        }]
                    },
                    options: {
                        responsive: true, maintainAspectRatio: false,
                        plugins: { legend: { display: false } },
                        scales: {
                            y: { beginAtZero: true, ticks: { stepSize: 1, font: { size: 10 } }, grid: { color: 'rgba(255,255,255,0.05)' } },
                            x: { ticks: { font: { size: 9 } }, grid: { display: false } }
                        }
                    }
                });
            })
            .catch(() => drawNoDataText(ctx, 'Không tải được'));
    }

    function drawNoDataText(canvas, msg) {
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#475569';
        ctx.font = '13px Inter, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(msg, canvas.offsetWidth / 2, canvas.offsetHeight / 2);
    }

    // ── Init ─────────────────────────────────────────────
    window.addEventListener('load', function () {
        loadViolationTypeChart();
        loadRecentViolationsChart();
    });

})();

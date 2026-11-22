/**
 * AI Proctoring Dashboard v2.0 — Real-time updates via SocketIO
 * Tính năng mới: Risk Score meter, Lip Movement, Timeline Chart
 */
(function () {
    'use strict';

    const socket = io();

    // ── DOM Elements ────────────────────────────────────
    const el = {
        statusBadge:   document.getElementById('status-badge'),
        camStatusText: document.getElementById('cam-status-text'),
        vcount:        document.getElementById('vcount'),
        elapsed:       document.getElementById('elapsed'),
        emotion:       document.getElementById('emotion'),
        gaze:          document.getElementById('gaze'),
        faceCount:     document.getElementById('face-count'),
        objects:       document.getElementById('objects'),
        pitch:         document.getElementById('pitch'),
        yaw:           document.getElementById('yaw'),
        roll:          document.getElementById('roll'),
        yawMeter:      document.getElementById('yaw-meter'),
        violList:      document.getElementById('viol-list'),
        violCounter:   document.getElementById('viol-counter'),
        faceMatchInfo: document.getElementById('face-match-info'),
        // Risk Score
        riskValue:     document.getElementById('risk-value'),
        riskBar:       document.getElementById('risk-bar'),
        // Lip Movement
        lipDot:        document.getElementById('lip-dot'),
        lipText:       document.getElementById('lip-text'),
        lipMar:        document.getElementById('lip-mar'),
    };

    // ── Timeline Chart ──────────────────────────────────
    let timelineChart = null;
    const timelineLabels = [];
    const timelineData   = [];
    const MAX_TIMELINE_POINTS = 30;

    function initTimelineChart() {
        const ctx = document.getElementById('timeline-chart');
        if (!ctx || typeof Chart === 'undefined') return;

        Chart.defaults.color = '#94a3b8';
        Chart.defaults.borderColor = 'rgba(255,255,255,0.07)';

        timelineChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: timelineLabels,
                datasets: [{
                    label: 'Vi phạm',
                    data: timelineData,
                    borderColor: '#ef4444',
                    backgroundColor: 'rgba(239,68,68,0.12)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 3,
                    pointBackgroundColor: '#ef4444',
                    borderWidth: 2,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: { duration: 300 },
                plugins: { legend: { display: false } },
                scales: {
                    y: {
                        beginAtZero: true,
                        ticks: { stepSize: 1, font: { size: 10 } },
                        grid: { color: 'rgba(255,255,255,0.05)' },
                    },
                    x: {
                        ticks: { font: { size: 9 }, maxTicksLimit: 8 },
                        grid: { display: false },
                    }
                }
            }
        });
    }

    let violationInCurrentMinute = 0;
    let lastMinute = '';

    function addViolationToTimeline() {
        const now = new Date();
        const minute = now.getHours().toString().padStart(2,'0') + ':' +
                       now.getMinutes().toString().padStart(2,'0');

        if (minute !== lastMinute) {
            // New minute bucket
            timelineLabels.push(minute);
            timelineData.push(1);
            lastMinute = minute;
            violationInCurrentMinute = 1;

            if (timelineLabels.length > MAX_TIMELINE_POINTS) {
                timelineLabels.shift();
                timelineData.shift();
            }
        } else {
            // Same minute
            if (timelineData.length > 0) {
                timelineData[timelineData.length - 1]++;
            }
        }

        if (timelineChart) {
            timelineChart.update('none');
        }
    }

    // ── Risk Score Update ───────────────────────────────
    function updateRiskScore(score) {
        if (!el.riskValue || !el.riskBar) return;

        const s = Math.round(score);
        el.riskValue.textContent = s;

        // Color logic
        let cls, color;
        if (s < 30) {
            cls   = 'risk-low';
            color = 'var(--success)';
        } else if (s < 60) {
            cls   = 'risk-medium';
            color = 'var(--warning)';
        } else if (s < 80) {
            cls   = 'risk-high';
            color = '#f97316';
        } else {
            cls   = 'risk-critical';
            color = 'var(--danger)';
        }

        el.riskValue.style.color = color;
        el.riskBar.className = 'risk-bar-fill ' + cls;
        el.riskBar.style.width = Math.min(s, 100) + '%';
    }

    // ── Lip Movement Update ─────────────────────────────
    function updateLipMovement(lipMoving, mar) {
        if (!el.lipDot) return;

        if (lipMoving) {
            el.lipDot.classList.add('active');
            if (el.lipText) el.lipText.textContent = '⚠ Phát hiện thì thầm';
            if (el.lipText) el.lipText.style.color = 'var(--purple)';
        } else {
            el.lipDot.classList.remove('active');
            if (el.lipText) el.lipText.textContent = 'Bình thường';
            if (el.lipText) el.lipText.style.color = 'var(--text-secondary)';
        }

        if (el.lipMar) el.lipMar.textContent = 'MAR: ' + (mar || 0).toFixed(2);
    }

    // ── Status Class Helper ─────────────────────────────
    function getStatusClass(status) {
        if (status === 'NORMAL') return 'normal';
        if (status.includes('PHONE') || status.includes('MULTIPLE') ||
            status.includes('UNKNOWN') || status === 'NO FACE') return 'danger';
        return 'warning';
    }

    // ── State Update Event ──────────────────────────────
    socket.on('state_update', function (d) {
        // Status badge
        const cls = getStatusClass(d.status);
        if (el.statusBadge) {
            el.statusBadge.textContent = d.status;
            el.statusBadge.className = 'status-badge badge-' + cls;
        }
        if (el.camStatusText) {
            el.camStatusText.textContent = d.status;
            el.camStatusText.className = 'cam-status-text ' + cls;
        }

        // Stats
        if (el.vcount)     el.vcount.textContent     = d.violation_count;
        if (el.emotion)    el.emotion.textContent     = d.emotion || '--';
        if (el.gaze)       el.gaze.textContent        = (d.gaze_score || 0).toFixed(2);
        if (el.faceCount)  el.faceCount.textContent   = d.face_count;
        if (el.objects)    el.objects.textContent     = (d.objects && d.objects.length > 0) ? d.objects.join(', ') : '--';
        if (el.violCounter) el.violCounter.textContent = d.violation_count;

        // Elapsed time
        if (el.elapsed && d.elapsed !== undefined) {
            const s = d.elapsed;
            el.elapsed.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
        }

        // Head pose
        if (el.pitch) el.pitch.textContent = (d.head_pose[0] || 0).toFixed(1) + '°';
        if (el.yaw)   el.yaw.textContent   = (d.head_pose[1] || 0).toFixed(1) + '°';
        if (el.roll)  el.roll.textContent  = (d.head_pose[2] || 0).toFixed(1) + '°';
        if (el.yawMeter) {
            const pct = Math.min(100, Math.abs(d.head_pose[1] || 0) / 45 * 100);
            el.yawMeter.style.width = pct + '%';
        }

        // Face match
        if (el.faceMatchInfo && d.face_match) {
            el.faceMatchInfo.textContent = d.face_match;
        }

        // Risk Score
        updateRiskScore(d.risk_score || 0);

        // Lip Movement
        updateLipMovement(d.lip_moving || false, d.lip_mar || 0);
    });

    // ── Violation Event ─────────────────────────────────
    socket.on('violation', function (v) {
        if (!el.violList) return;

        // Remove empty placeholder
        const empty = el.violList.querySelector('.violation-empty');
        if (empty) empty.remove();

        // Add to timeline
        addViolationToTimeline();

        // Create list item
        const item = document.createElement('div');
        item.className = 'viol-item';
        item.style.display = 'flex';
        item.style.flexDirection = 'column';
        item.style.gap = '6px';
        item.style.alignItems = 'flex-start';

        const icon = v.severity === 'danger' ? '🔴' : '🟡';
        const timeStr = new Date(v.time).toLocaleTimeString('vi-VN');

        let displayType = v.type;
        if (v.type === 'PHONE_CAM_PHONE')       displayType = '📱 GÓC RỘNG: ĐIỆN THOẠI';
        else if (v.type === 'PHONE_CAM_LAPTOP') displayType = '📱 GÓC RỘNG: LAPTOP';
        else if (v.type === 'PHONE_CAM_BOOK')   displayType = '📱 GÓC RỘNG: SÁCH/PHAO';
        else if (v.type === 'PHONE_CAM_OBJECT') displayType = '📱 GÓC RỘNG: VẬT THỂ LẠ';

        let imgHtml = '';
        if (v.image_url) {
            imgHtml = `<img src="${v.image_url}" alt="${v.type}" style="width: 100%; max-height: 120px; object-fit: cover; border-radius: 6px; border: 1px solid rgba(255,255,255,0.1);">`;
        }

        item.innerHTML =
            `<div style="display: flex; justify-content: space-between; width: 100%;">
                <span class="viol-type">${icon} ${displayType}</span>
                <span class="viol-time">${timeStr}</span>
            </div>
            ${imgHtml}`;
        el.violList.prepend(item);

        // Keep max 20 items
        const items = el.violList.querySelectorAll('.viol-item');
        if (items.length > 20) items[items.length - 1].remove();

        // Flash badge
        if (el.statusBadge) {
            el.statusBadge.style.transform = 'scale(1.08)';
            setTimeout(() => { el.statusBadge.style.transform = 'scale(1)'; }, 250);
        }

        // Sound alert (Web Audio API)
        playAlertSound(v.severity);
    });

    // ── Sound Alert ─────────────────────────────────────
    function playAlertSound(severity) {
        try {
            const AudioCtx = window.AudioContext || window.webkitAudioContext;
            if (!AudioCtx) return;
            const ctx  = new AudioCtx();
            const osc  = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.frequency.value = severity === 'danger' ? 880 : 660;
            osc.type = 'sine';
            gain.gain.setValueAtTime(0.3, ctx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.4);
            osc.start(ctx.currentTime);
            osc.stop(ctx.currentTime + 0.4);
        } catch (e) { /* ignore */ }
    }

    // ── Camera Error ────────────────────────────────────
    socket.on('camera_error', function (data) {
        if (el.statusBadge) {
            el.statusBadge.textContent = '⚠ ' + (data.message || 'Camera Error');
            el.statusBadge.className = 'status-badge badge-danger';
        }
    });

    // ── Phone Camera Events ──────────────────────────────
    socket.on('phone_connected', function (data) {
        const dot   = document.getElementById('phone-live-dot');
        const badge = document.getElementById('phone-status-badge');
        if (!dot || !badge) return;

        if (data.status) {
            dot.style.background   = '#22c55e';  // Xanh lá
            badge.textContent      = '📡 Đã kết nối';
            badge.style.background = 'rgba(34,197,94,0.15)';
            badge.style.color      = '#4ade80';
        } else {
            dot.style.background   = '#64748b';  // Xám
            badge.textContent      = '⭕ Chưa kết nối';
            badge.style.background = 'rgba(100,116,139,0.2)';
            badge.style.color      = '#64748b';
        }
    });

    socket.on('phone_violation', function (v) {
        // Hiển thị trong violation log có nhãn [📱 Phone]
        if (!el.violList) return;
        const empty = el.violList.querySelector('.violation-empty');
        if (empty) empty.remove();

        addViolationToTimeline();

        const item = document.createElement('div');
        item.className = 'viol-item';
        const timeStr  = new Date(v.time).toLocaleTimeString('vi-VN');
        const objNames = (v.objects || []).join(', ') || 'vật thể lạ';

        item.innerHTML =
            '<span class="viol-type">🟡 📱 ' + objNames.toUpperCase() + '</span>' +
            '<span class="viol-time">' + timeStr + '</span>';
        el.violList.prepend(item);

        const items = el.violList.querySelectorAll('.viol-item');
        if (items.length > 20) items[items.length - 1].remove();

        // Âm thanh cảnh báo nhẹ hơn (warning level)
        playAlertSound('warning');
    });

    // ── Connection Events ────────────────────────────────
    socket.on('connect', function () {
        console.log('[Proctoring v2] Connected ✓');
    });
    socket.on('disconnect', function () {
        console.log('[Proctoring v2] Disconnected');
        if (el.statusBadge) {
            el.statusBadge.textContent = 'DISCONNECTED';
            el.statusBadge.className = 'status-badge badge-danger';
        }
    });

    // ── Init ─────────────────────────────────────────────
    window.addEventListener('load', function () {
        initTimelineChart();
    });

})();

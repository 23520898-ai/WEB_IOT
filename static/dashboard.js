/**
 * dashboard.js — IoT Dashboard NHOM02
 *
 * Luồng dữ liệu tổng quan:
 *   [Raspberry Pi / Wemos]
 *       |-- HTTP POST /api/wemos/data  ──> FastAPI ──> InfluxDB + WS broadcast
 *       |-- MQTT publish               ──> Mosquitto ──> FastAPI subscriber ──> InfluxDB + WS broadcast
 *                                                          |
 *                                                    WebSocket /ws
 *                                                          |
 *                                              handleSensorData(data)
 *                                                    /         \
 *                                          updateCards()    (re)renderChart()  <-- optional
 *                                         updateDeviceList()
 */

'use strict';

// ── Config ────────────────────────────────────────────────────
const WS_URL          = `ws://${location.host}/ws`;
const API             = '/api';
const RECONNECT_MS    = 3000;
const DEVICE_TIMEOUT  = 60_000; // ms không nhận data -> offline

// ── State ─────────────────────────────────────────────────────
let socket        = null;
let historyChart  = null;
/** @type {Map<string, {lastSeen:number, data:object}>} */
const devices     = new Map();
const devTimers   = new Map();

// ══════════════════════════════════════════════════════════════
//  CHART INITIALIZATION
// ══════════════════════════════════════════════════════════════
function initChart() {
  const ctx = document.getElementById('historyChart').getContext('2d');

  // Gradient fill dưới đường line
  const grad = ctx.createLinearGradient(0, 0, 0, 270);
  grad.addColorStop(0,   'rgba(20,184,166,0.35)');
  grad.addColorStop(0.7, 'rgba(20,184,166,0.05)');
  grad.addColorStop(1,   'rgba(20,184,166,0)');

  historyChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: [],
      datasets: [{
        label: 'Nhiệt độ (°C)',
        data: [],
        borderColor: '#14b8a6',
        backgroundColor: grad,
        borderWidth: 2.5,
        pointRadius: 3,
        pointBackgroundColor: '#14b8a6',
        pointBorderColor: '#0f172a',
        pointBorderWidth: 2,
        fill: true,
        tension: 0.42,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 500, easing: 'easeInOutQuart' },
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          labels: { color: '#94a3b8', font: { size: 12 }, boxWidth: 12 },
        },
        tooltip: {
          backgroundColor: '#1e293b',
          borderColor: 'rgba(255,255,255,0.1)',
          borderWidth: 1,
          titleColor: '#f1f5f9',
          bodyColor: '#94a3b8',
          padding: 12,
          cornerRadius: 8,
        },
      },
      scales: {
        x: {
          grid: { color: 'rgba(255,255,255,0.04)' },
          ticks: { color: '#475569', font: { size: 10 }, maxRotation: 40 },
        },
        y: {
          grid: { color: 'rgba(255,255,255,0.04)' },
          ticks: { color: '#475569', font: { size: 11 } },
        },
      },
    },
  });
}

// ══════════════════════════════════════════════════════════════
//  WEBSOCKET
// ══════════════════════════════════════════════════════════════
function connectWS() {
  setWsStatus('connecting');

  try {
    socket = new WebSocket(WS_URL);

    socket.onopen = () => {
      setWsStatus('online');
      toast('✅ WebSocket đã kết nối', 'success');
    };

    socket.onmessage = (e) => {
      try {
        const data = JSON.parse(e.data);
        handleSensorData(data);
      } catch (err) {
        console.error('[WS] JSON parse error:', err);
      }
    };

    socket.onclose = () => {
      setWsStatus('offline');
      toast('⚠️ Mất kết nối, thử lại sau 3s…', 'warning');
      setTimeout(connectWS, RECONNECT_MS);
    };

    socket.onerror = () => { socket.close(); };

  } catch (err) {
    console.error('[WS] connect error:', err);
    setTimeout(connectWS, RECONNECT_MS);
  }
}

// ══════════════════════════════════════════════════════════════
//  SENSOR DATA HANDLER  (cập nhật mọi thứ trên UI)
// ══════════════════════════════════════════════════════════════
/**
 * @param {object} data - { device_id, temperature?, humidity?, pressure?, source? }
 *
 * Luồng: WebSocket message → handleSensorData → updateCards + updateDeviceList
 */
function handleSensorData(data) {
  const { device_id } = data;
  if (!device_id) return;

  // 1. Cập nhật device registry
  devices.set(device_id, { lastSeen: Date.now(), data: { ...data } });

  // 2. Reset offline timer
  clearTimeout(devTimers.get(device_id));
  devTimers.set(device_id, setTimeout(() => {
    renderDeviceList();
    updateOnlineCount();
  }, DEVICE_TIMEOUT));

  // 3. Cập nhật Stat Cards
  if (data.temperature != null) {
    animateValue('tempValue', data.temperature.toFixed(1));
    setText('tempDevice', `📡 ${device_id}`);
    setTrend('tempTrend', data.temperature, 18, 35, '°C');
  }
  if (data.humidity != null) {
    animateValue('humValue', data.humidity.toFixed(1));
    setText('humDevice', `📡 ${device_id}`);
    setTrend('humTrend', data.humidity, 40, 80, '%');
  }
  if (data.pressure != null) {
    animateValue('pressValue', data.pressure.toFixed(0));
    setText('pressDevice', `📡 ${device_id}`);
  }

  // 4. Timestamp
  setText('lastUpdate', '🕐 ' + new Date().toLocaleTimeString('vi-VN'));

  // 5. Device list + count
  renderDeviceList();
  updateOnlineCount();

  // 6. Dropdown thiết bị cho chart
  addToDropdown(device_id);
}

// ── Card helpers ───────────────────────────────────────────────
function animateValue(id, value) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = value;
  el.classList.remove('value-updated');
  void el.offsetWidth;            // reflow to restart animation
  el.classList.add('value-updated');
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function setTrend(id, value, low, high, unit) {
  const el = document.getElementById(id);
  if (!el) return;
  if (value > high) {
    el.textContent = `↑ Cao (${value.toFixed(1)}${unit})`;
    el.style.color = '#f97316';
  } else if (value < low) {
    el.textContent = `↓ Thấp (${value.toFixed(1)}${unit})`;
    el.style.color = '#38bdf8';
  } else {
    el.textContent = '✓ Bình thường';
    el.style.color = '#22c55e';
  }
}

// ══════════════════════════════════════════════════════════════
//  DEVICE LIST
// ══════════════════════════════════════════════════════════════
function renderDeviceList() {
  const list = document.getElementById('deviceList');
  if (devices.size === 0) {
    list.innerHTML = '<div class="empty-state">Chưa có thiết bị nào kết nối</div>';
    return;
  }

  const query = document.getElementById('searchInput').value.toLowerCase();
  let html = '';

  devices.forEach((dev, id) => {
    if (query && !id.toLowerCase().includes(query)) return;

    const isOnline = (Date.now() - dev.lastSeen) < DEVICE_TIMEOUT;
    const t  = dev.data.temperature != null ? `${Number(dev.data.temperature).toFixed(1)}°C` : '--';
    const h  = dev.data.humidity    != null ? `${Number(dev.data.humidity).toFixed(1)}%`    : '--';
    const ts = new Date(dev.lastSeen).toLocaleTimeString('vi-VN');

    html += `
      <div class="device-item" onclick="selectDevice('${id}')">
        <div class="dev-avatar">📡</div>
        <div class="dev-info">
          <div class="dev-name">${id}</div>
          <div class="dev-meta">🌡 ${t} &nbsp; 💧 ${h} &nbsp; ${ts}</div>
        </div>
        <span class="dev-badge ${isOnline ? 'online' : 'offline'}">${isOnline ? 'ONLINE' : 'OFFLINE'}</span>
      </div>`;
  });

  list.innerHTML = html || '<div class="empty-state">Không tìm thấy thiết bị</div>';
}

function refreshDeviceList() { renderDeviceList(); }

function updateOnlineCount() {
  const n = [...devices.values()].filter(d => Date.now() - d.lastSeen < DEVICE_TIMEOUT).length;
  setText('onlineCount', n);
  setText('deviceCount', n);
}

function selectDevice(id) {
  document.getElementById('deviceSelect').value = id;
  document.getElementById('controlTarget').textContent = id;
  toast(`🎯 Đã chọn: ${id}`, 'info');
}

function addToDropdown(id) {
  const sel = document.getElementById('deviceSelect');
  if (![...sel.options].some(o => o.value === id)) {
    const opt = new Option(id, id);
    sel.appendChild(opt);
  }
}

// ══════════════════════════════════════════════════════════════
//  HISTORY CHART
//  Luồng: User chọn thiết bị → fetch GET /api/history/{id} → renderChart()
// ══════════════════════════════════════════════════════════════
async function loadHistory() {
  const deviceId = document.getElementById('deviceSelect').value;
  const field    = document.getElementById('fieldSelect').value;

  if (!deviceId) { toast('⚠️ Chọn thiết bị trước', 'warning'); return; }

  toast(`📊 Đang tải ${field} của ${deviceId}…`, 'info');

  try {
    const res  = await fetch(`${API}/history/${encodeURIComponent(deviceId)}?field=${field}&limit=100`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const json = await res.json();
    renderChart(json.data, field, deviceId);
    toast(`✅ ${json.data.length} điểm dữ liệu`, 'success');
  } catch (err) {
    console.error('[Chart] load error:', err);
    toast('❌ Lỗi tải dữ liệu: ' + err.message, 'error');
  }
}

/** Render Chart.js với dữ liệu lịch sử */
function renderChart(data, field, deviceId) {
  if (!historyChart) return;

  const ctx = document.getElementById('historyChart').getContext('2d');

  // Màu sắc theo field
  const palette = {
    temperature: { line: '#fb923c', g0: 'rgba(251,146,60,.35)',  g1: 'rgba(251,146,60,0)' },
    humidity:    { line: '#38bdf8', g0: 'rgba(56,189,248,.35)',  g1: 'rgba(56,189,248,0)' },
    pressure:    { line: '#a78bfa', g0: 'rgba(167,139,250,.35)', g1: 'rgba(167,139,250,0)' },
  };
  const p    = palette[field] || palette.temperature;
  const grad = ctx.createLinearGradient(0, 0, 0, 270);
  grad.addColorStop(0,   p.g0);
  grad.addColorStop(0.7, p.g1);
  grad.addColorStop(1,   p.g1);

  const labels = { temperature: `${deviceId} — Nhiệt độ (°C)`, humidity: `${deviceId} — Độ ẩm (%)`, pressure: `${deviceId} — Áp suất (hPa)` };

  historyChart.data.labels                              = data.map(d => fmtTime(d.time));
  historyChart.data.datasets[0].data                   = data.map(d => d.value);
  historyChart.data.datasets[0].label                  = labels[field] || field;
  historyChart.data.datasets[0].borderColor            = p.line;
  historyChart.data.datasets[0].backgroundColor        = grad;
  historyChart.data.datasets[0].pointBackgroundColor   = p.line;
  historyChart.update('active');
}

function fmtTime(iso) {
  return new Date(iso).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
}

// ══════════════════════════════════════════════════════════════
//  DEVICE CONTROL  →  POST /api/control/{device_id}
// ══════════════════════════════════════════════════════════════
async function toggleDevice(btn, device) {
  const isOn    = btn.dataset.state === 'off'; // toggle
  const action  = isOn ? 'turn_on' : 'turn_off';
  const targetId = document.getElementById('controlTarget').textContent;

  try {
    const res = await fetch(`${API}/control/${encodeURIComponent(targetId)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, payload: { device } }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    btn.dataset.state = isOn ? 'on' : 'off';
    btn.textContent   = isOn ? 'ON' : 'OFF';
    btn.classList.toggle('on', isOn);

    toast(`✅ ${device.toUpperCase()} ${action.replace('_', ' ')} → ${targetId}`, 'success');
  } catch (err) {
    toast('❌ Lỗi điều khiển: ' + err.message, 'error');
  }
}

// ══════════════════════════════════════════════════════════════
//  UI HELPERS
// ══════════════════════════════════════════════════════════════
function setWsStatus(state) {
  const dot   = document.getElementById('wsDot');
  const label = document.getElementById('wsLabel');
  dot.className = `status-dot ${state}`;
  label.textContent = { online: 'Connected', offline: 'Disconnected', connecting: 'Connecting…' }[state];
}

/** Hiển thị toast notification tự động ẩn sau 3.5s */
function toast(msg, type = 'info') {
  const box  = document.getElementById('toastContainer');
  const el   = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => {
    el.style.cssText = 'opacity:0;transform:translateX(80px);transition:all .3s ease';
    setTimeout(() => el.remove(), 320);
  }, 3500);
}

// ── Sidebar navigation ────────────────────────────────────────
document.querySelectorAll('.nav-item').forEach(item => {
  item.addEventListener('click', () => {
    document.querySelectorAll('.nav-item').forEach(i => i.classList.remove('active'));
    item.classList.add('active');
  });
});

// ── Search live filter ────────────────────────────────────────
document.getElementById('searchInput').addEventListener('input', renderDeviceList);

// ══════════════════════════════════════════════════════════════
//  INIT
// ══════════════════════════════════════════════════════════════
document.addEventListener('DOMContentLoaded', () => {
  initChart();
  connectWS();
  toast('🚀 IoT Dashboard NHOM02 đã sẵn sàng!', 'info');
});

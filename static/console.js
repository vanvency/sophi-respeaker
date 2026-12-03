'use strict';
const $ = id => document.getElementById(id);
const node = (tag, text = '', className = '') => {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
};
const board = $('board');
function part(kind, index, count, radius, offset = 0) {
  const angle = index * 2 * Math.PI / count + offset;
  const el = node('i', '', `part ${kind}`);
  el.style.setProperty('--x', `${Math.sin(angle) * radius}px`);
  el.style.setProperty('--y', `${-Math.cos(angle) * radius}px`);
  el.title = `${kind === 'led' ? 'LED' : 'MIC'} ${index + 1}`;
  board.append(el);
  return el;
}
const leds = Array.from({length: 12}, (_, i) => part('led', i, 12, 86, Math.PI / 6));
const micParts = Array.from({length: 6}, (_, i) => {
  const mic = part('mic', i, 6, 105, Math.PI / 6);
  mic.append(node('b', String(i + 1)));
  return mic;
});
let spin = -12, tilt = 44, drag;
const orient = () => {
  board.style.setProperty('--spin', `${spin}deg`);
  board.style.setProperty('--tilt', `${tilt}deg`);
};
$('scene').addEventListener('pointerdown', e => {
  drag = [e.clientX, e.clientY];
  e.currentTarget.setPointerCapture(e.pointerId);
});
$('scene').addEventListener('pointermove', e => {
  if (!drag) return;
  spin += (e.clientX - drag[0]) * .65;
  tilt = Math.max(0, Math.min(76, tilt - (e.clientY - drag[1]) * .45));
  drag = [e.clientX, e.clientY];
  orient();
});
$('scene').addEventListener('lostpointercapture', () => { drag = null; });
$('reset').addEventListener('click', () => { spin = -12; tilt = 44; orient(); });

function updateBoard(s) {
  const d = s.live.direction;
  $('direction').textContent = !s.running ? '待机' : d.uncertain ?
    (d.speech_active ? '方向不确定' : '等待语音') : `${d.degree}° · ${Math.round(100 * d.confidence)}%`;
  $('needle').hidden = !s.running || d.uncertain;
  $('needle').style.setProperty('--direction', `${d.degree + 30}deg`);
  leds.forEach((led, i) => {
    const rgb = s.running ? (s.live.leds?.[i] || [5, 0, 0]) : [0, 32, 8];
    const shown = rgb.map(v => v ? Math.min(255, Math.round(255 * (v / 170) ** .65)) : 0);
    led.style.setProperty('--led', `rgb(${shown.join(',')})`);
    led.style.setProperty('--glow', `rgba(${shown.join(',')},${Math.min(.75, Math.max(...rgb) / 170)})`);
  });
  micParts.forEach((mic, i) => {
    const dbfs = s.running ? s.live.mic_dbfs?.[i] : null;
    const level = dbfs == null ? 0 : Math.max(0, Math.min(1, (dbfs + 75) / 60));
    mic.style.setProperty('--arc', `${level * 100}%`);
    mic.title = `MIC ${i + 1} · ${dbfs == null ? '—' : dbfs.toFixed(1)} dBFS`;
  });
  $('dbfs').textContent = s.running && s.live.dbfs != null ? `${s.live.dbfs.toFixed(1)} dBFS` : '— dBFS';
}

function drawVolume(values, now) {
  const canvas = $('volume');
  const {width, height} = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const c = canvas.getContext('2d');
  c.scale(ratio, ratio);
  const left = 37, right = width - 15, top = 9, bottom = height - 23;
  const x = seconds => left + (seconds + 60) / 60 * (right - left);
  const y = db => top + (-Math.min(0, Math.max(-100, db)) / 100) * (bottom - top);
  c.font = '10px monospace';
  c.fillStyle = '#a2b5b1';
  c.strokeStyle = '#334141';
  for (const db of [0, -25, -50, -75, -100]) {
    c.fillText(String(db), 5, y(db) + 3);
    c.beginPath(); c.moveTo(left, y(db)); c.lineTo(right, y(db)); c.stroke();
  }
  for (const seconds of [-60, -45, -30, -15, 0]) {
    c.fillText(seconds ? `${seconds}s` : '0', x(seconds) - (seconds === -60 ? 0 : 10), height - 6);
  }
  c.strokeStyle = '#65e0bf'; c.lineWidth = 1.4;
  c.beginPath();
  let previous = -Infinity;
  for (const [time, db] of values) {
    if (time < now - 60 || time > now) continue;
    if (time - previous > .45) c.moveTo(x(time - now), y(db));
    else c.lineTo(x(time - now), y(db));
    previous = time;
  }
  c.stroke();
}

const timeLabel = value => value ? new Date(value).toLocaleTimeString('zh-CN', {hour12: false}) : '当前';
const turnNodes = new Map();
const transcriptList = $('turns');
const transcriptHeading = $('transcript-title').parentElement;
const transcriptHint = transcriptHeading.querySelector('small');
const jumpLatest = node('button', '跳到最新', 'secondary');
jumpLatest.type = 'button';
jumpLatest.hidden = true;
transcriptHeading.append(jumpLatest);

function transcriptAtBottom() {
  return transcriptList.scrollHeight - transcriptList.clientHeight - transcriptList.scrollTop < 36;
}
function updateTranscriptControls() {
  const atBottom = transcriptAtBottom();
  jumpLatest.hidden = atBottom;
  transcriptHint.hidden = !atBottom;
}
transcriptList.addEventListener('scroll', updateTranscriptControls, {passive: true});
jumpLatest.addEventListener('click', () => {
  transcriptList.scrollTop = transcriptList.scrollHeight;
  transcriptList.focus({preventScroll: true});
  updateTranscriptControls();
});

function updateTurns(s) {
  const list = transcriptList;
  const atBottom = transcriptAtBottom();
  const entries = s.lines.map(l => ({...l, id: l.segments[0]?.id || l.file, draft: false}));
  if (s.preview && !entries.some(l => l.id === s.preview.id)) entries.push({...s.preview, draft: true});
  if (entries.length) list.querySelector('.empty')?.remove();
  const visible = new Set(entries.map(l => l.id));
  for (const [id, row] of turnNodes) {
    if (!visible.has(id)) { row.remove(); turnNodes.delete(id); }
  }
  for (const [index, entry] of entries.entries()) {
    let row = turnNodes.get(entry.id);
    if (!row) {
      row = node('article', '', 'turn');
      const meta = node('div', '', 'turn-meta');
      meta.append(node('time'), node('span'));
      row.append(meta, node('p', '', 'turn-text'));
      turnNodes.set(entry.id, row);
    }
    if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null);
    row.classList.toggle('draft', entry.draft);
    row.querySelector('time').textContent = timeLabel(entry.time);
    row.querySelector('.turn-meta span').textContent = entry.draft ? '临时' : '已复核';
    const text = row.querySelector('.turn-text');
    if (text.textContent !== entry.text) text.textContent = entry.text || '重复内容已合并';
  }
  if (!entries.length && !list.firstChild) list.append(node('p', '正在等待可识别的语音。', 'empty'));
  if (atBottom) list.scrollTop = list.scrollHeight;
  updateTranscriptControls();
}

const seconds = n => n == null ? '—' : `${n.toFixed(2)} s`;
const size = n => n >= 1024 ** 3 ? `${(n / 1024 ** 3).toFixed(2)} GiB` : `${(n / 1024 ** 2).toFixed(1)} MiB`;
const stages = {asr_preview:'临时字幕',asr_request:'长段复核',asr_queue:'待识别',audio_prepare:'音频预处理',speech_segment:'语音切片',capture_xrun:'ALSA 溢出',capture:'录音',storage:'存储',pipeline:'采集流程',asr_skip:'语音筛选'};
const statusLabels = {ok:'完成',started:'开始',queued:'排队',failed:'失败',deferred:'跳过',no_speech:'静音'};
function updateCaptureDiagnostics(s) {
  const d = s.capture_diagnostics;
  if (!d) return;
  $('capture-telemetry').textContent =
    `${d.rate / 1000} kHz · ${d.format} · 接收 ${d.frames.toLocaleString()} 帧 · ALSA 溢出 ${d.overruns} 次 · 已报告至少 ${d.reported_overrun_ms.toFixed(1)} ms · 尾部残字节 ${d.tail_bytes}`;
  const db = value => value == null ? '—' : `${value.toFixed(1)} dBFS`;
  $('channel-metrics').replaceChildren(...d.channels.map((channel, index) => {
    const number = index + 1;
    const label = number === s.asr.mic_channel ? `${number} · ASR` : String(number);
    const row = node('tr');
    row.append(...[label, db(channel.rms_dbfs), db(channel.peak_dbfs), channel.clipped_total]
      .map(value => node('td', value)));
    return row;
  }));
}
function updateLogs(s) {
  const a = s.asr, last = a.last;
  const preview = s.preview_metrics;
  const metrics = [
    ['转写输入', a.audio_profile === 'enhanced' ? '六麦混音增强' : `第 ${a.mic_channel} 路原音`],
    ['预处理 / ASR 队列', `${s.prepare_depth} / ${a.queue}`], ['识别耗时', seconds(last?.latency_s)],
    ['片段尾到复核', seconds(last?.tail_to_final_s)], ['音频尾到临时字幕', seconds(preview.tail_delay_s)], ['临时字幕处理', seconds(preview.latency_s)],
    ['最近请求体', last ? `${Math.round(last.request_bytes / 1024)} KiB` : '—'], ['复核 RTF', last?.rtf?.toFixed(3) ?? '—'], ['完成 / 失败 / 跳过', `${a.completed} / ${a.failed} / ${a.deferred}`],
    ['滚动录音用量', `${size(s.storage.bytes)} / ${size(s.storage.limit)}`], ['轮换删除片段', String(s.storage.evicted)],
  ];
  $('metrics').replaceChildren(...metrics.map(([label, value]) => {
    const item = node('div', '', 'metric'); item.append(node('dt', label), node('dd', value)); return item;
  }));
  const filter = $('filter').value;
  const events = s.events.filter(e => filter === 'all' || (filter === 'errors' ?
    ['failed','deferred'].includes(e.status) : !['capture','storage'].includes(e.stage)));
  $('logs').replaceChildren(...events.slice(-50).reverse().map(e => {
    const info = [e.latency_s != null && `请求 ${seconds(e.latency_s)}`, e.queue_wait_s != null && `排队 ${seconds(e.queue_wait_s)}`,
      e.duration_s != null && `处理 ${seconds(e.duration_s)}`, e.audio_s != null && `音频 ${seconds(e.audio_s)}`,
      e.tail_to_preview_s != null && `字幕 ${seconds(e.tail_to_preview_s)}`, e.tail_to_final_s != null && `定稿 ${seconds(e.tail_to_final_s)}`, e.rtf != null && `RTF ${e.rtf}`,
      e.request_bytes && `${Math.round(e.request_bytes / 1024)} KiB`, e.chars != null && `${e.chars} 字符`, e.reason, e.error].filter(Boolean).join(' · ');
    const row = node('tr');
    [timeLabel(e.time), stages[e.stage] || e.stage, statusLabels[e.status] || e.status, e.clip, info || '—'].forEach((text, i) => {
      row.append(node('td', text, i === 2 ? (['failed','deferred'].includes(e.status) ? 'bad' : 'ok') : ''));
    });
    return row;
  }));
}
let latest, changing = false, diagnosticKey, summarizing = false;
function updateSummaryButton() {
  $('summarize').disabled = summarizing || latest?.summary?.busy || !latest?.lines.some(line => line.text.trim());
}
async function poll() {
  try {
    const response = await fetch('/api/state', {cache:'no-store'});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const previousSession = latest?.session;
    latest = await response.json();
    if (previousSession !== latest.session) {
      renderedSummary = undefined;
      const output = $('summary-text');
      output.textContent = '';
      output.hidden = true;
      $('summary-status').textContent = '等待已复核的转写。';
    }
    $('status').textContent = latest.error || (latest.running ? '录音中' : '待机');
    $('status').classList.toggle('live', latest.running);
    $('capture').classList.toggle('stop', latest.running);
    $('capture').textContent = latest.running ? '停止录音' : '开始录音';
    $('capture').disabled = changing;
    updateBoard(latest);
    updateCaptureDiagnostics(latest);
    drawVolume(latest.volume, latest.server_time);
    updateTurns(latest);
    updateSummaryButton();
    updateSummary(latest.summary);
    const key = JSON.stringify([latest.events.at(-1), latest.asr, latest.storage, latest.prepare_depth]);
    if (key !== diagnosticKey) { updateLogs(latest); diagnosticKey = key; }
  } catch (error) {
    $('status').textContent = `连接失败 · ${error.message}`;
  } finally {
    setTimeout(poll, 400);
  }
}
$('filter').addEventListener('change', () => { if (latest) updateLogs(latest); });
$('capture').addEventListener('click', async () => {
  if (!latest || changing) return;
  changing = true;
  $('capture').disabled = true;
  try {
    const response = await fetch(latest.running ? '/api/stop' : '/api/start', {method:'POST'});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
  } catch (error) {
    $('status').textContent = `操作失败 · ${error.message}`;
  } finally { changing = false; }
});
const tabs = [$('summary-tab'), $('hardware-tab')];
function selectTab(active) {
  for (const tab of tabs) {
    const selected = tab === active;
    tab.setAttribute('aria-selected', selected);
    tab.tabIndex = selected ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !selected;
  }
}
tabs.forEach((tab, i) => {
  tab.addEventListener('click', () => selectTab(tab));
  tab.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    const next = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs[1] : tabs[1 - i];
    event.preventDefault();
    selectTab(next);
    next.focus();
  });
});

const settingsForm = $('summary-settings');
let settingsKey, renderedSummary, editingSettings = false;
function updateSummary(summary) {
  if (!summary) return;
  const key = JSON.stringify(summary.settings);
  if (!editingSettings && key !== settingsKey) {
    $('auto-summary').checked = summary.settings.enabled;
    $('summary-interval').value = summary.settings.interval;
    $('summary-window').value = summary.settings.window;
    settingsKey = key;
  }
  const result = summary.result;
  if (!summarizing && result && JSON.stringify(result) !== renderedSummary) {
    renderedSummary = JSON.stringify(result);
    if (result.error) $('summary-status').textContent = result.error;
    else showSummary(result, `自动总结 · 最近 ${result.window} 秒 · ${timeLabel(result.time)}`);
  }
}
function showSummary(result, label) {
  const output = $('summary-text');
  output.textContent = result.text;
  output.hidden = false;
  output.scrollTop = 0;
  $('summary-status').textContent = result.truncated ? `${label} · 已截取最新 24,000 字符` : label;
}

settingsForm.addEventListener('input', () => { editingSettings = true; });
settingsForm.addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const response = await fetch('/api/summary/settings', {
      method: 'PUT', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        enabled: $('auto-summary').checked,
        interval: $('summary-interval').valueAsNumber,
        window: $('summary-window').valueAsNumber,
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    settingsKey = JSON.stringify(result);
    editingSettings = false;
    $('summary-status').textContent = result.enabled ? '已保存自动总结设置。' : '自动总结已关闭。';
  } catch (error) {
    $('summary-status').textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

$('summarize').addEventListener('click', async () => {
  const session = latest.session;
  summarizing = true;
  updateSummaryButton();
  $('summary-status').textContent = '正在总结已复核的转写…';
  try {
    const response = await fetch('/api/summary', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({session}),
    });
    const result = await response.json();
    if (session !== latest.session) return;
    if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
    showSummary(result, `手动总结 · ${result.line_count} 条已复核转写`);
  } catch (error) {
    if (session === latest.session) $('summary-status').textContent = error.message;
  } finally {
    summarizing = false;
    updateSummaryButton();
  }
});
poll();

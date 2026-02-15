/**
 * FleetStream Help-Bot - Frontend Application
 * Handles chat, error search, service monitoring, and codebase exploration.
 */

const API_BASE = '';
let currentSession = 'session_' + Date.now();

// ═══════════════════════════════════════════════════════
// Tab Navigation
// ═══════════════════════════════════════════════════════

function switchTab(tabId) {
    // Hide all tabs
    document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));

    // Show selected tab
    document.getElementById(`tab-${tabId}`).classList.add('active');
    document.querySelector(`[data-tab="${tabId}"]`).classList.add('active');

    // Load data for the tab
    if (tabId === 'services') loadServices();
    if (tabId === 'codebase') loadProjectStructure();
}

// ═══════════════════════════════════════════════════════
// Chat
// ═══════════════════════════════════════════════════════

function handleChatKeydown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
}

async function sendMessage() {
    const input = document.getElementById('chatInput');
    const message = input.value.trim();
    if (!message) return;

    // Add user message to chat
    addMessage(message, 'user');
    input.value = '';
    input.style.height = 'auto';

    // Show typing indicator
    const typingId = showTyping();

    try {
        const response = await fetch(`${API_BASE}/api/chat/message`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                message: message,
                session_id: currentSession,
            }),
        });

        removeTyping(typingId);

        if (!response.ok) {
            const err = await response.json().catch(() => ({}));
            addMessage(`Error: ${err.detail || response.statusText}`, 'bot');
            return;
        }

        const data = await response.json();
        addMessage(data.response, 'bot');

    } catch (error) {
        removeTyping(typingId);
        addMessage(`Connection error: ${error.message}. Make sure the bot server is running.`, 'bot');
    }
}

function addMessage(text, sender) {
    const container = document.getElementById('chatMessages');
    const div = document.createElement('div');
    div.className = `message ${sender}-message`;

    const avatar = sender === 'bot' ? '&#129302;' : '&#128100;';

    // Render markdown for bot messages
    let renderedText;
    if (sender === 'bot') {
        try {
            renderedText = marked.parse(text);
        } catch {
            renderedText = text.replace(/\n/g, '<br>');
        }
    } else {
        renderedText = escapeHtml(text).replace(/\n/g, '<br>');
    }

    div.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content">
            <div class="message-text">${renderedText}</div>
        </div>
    `;

    container.appendChild(div);
    container.scrollTop = container.scrollHeight;

    // Highlight code blocks
    div.querySelectorAll('pre code').forEach(block => {
        try { hljs.highlightElement(block); } catch {}
    });
}

function showTyping() {
    const container = document.getElementById('chatMessages');
    const id = 'typing_' + Date.now();
    const div = document.createElement('div');
    div.className = 'message bot-message';
    div.id = id;
    div.innerHTML = `
        <div class="message-avatar">&#129302;</div>
        <div class="message-content">
            <div class="typing-indicator">
                <span></span><span></span><span></span>
            </div>
        </div>
    `;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
    return id;
}

function removeTyping(id) {
    const el = document.getElementById(id);
    if (el) el.remove();
}

async function clearChat() {
    document.getElementById('chatMessages').innerHTML = '';
    try {
        await fetch(`${API_BASE}/api/chat/session/${currentSession}`, { method: 'DELETE' });
    } catch {}
    currentSession = 'session_' + Date.now();
    // Re-add welcome message
    addMessage(
        '### Chat cleared!\nI\'m ready for new questions about the FleetStream codebase.',
        'bot'
    );
}

// ═══════════════════════════════════════════════════════
// Error Search
// ═══════════════════════════════════════════════════════

async function searchError() {
    const input = document.getElementById('errorInput');
    const errorText = input.value.trim();
    if (!errorText) return;

    const includeAI = document.getElementById('aiAnalysis').checked;
    const resultsDiv = document.getElementById('errorResults');
    resultsDiv.innerHTML = '<div class="loading"><span class="spinner"></span> Searching codebase and analyzing error...</div>';

    try {
        const response = await fetch(`${API_BASE}/api/search/error`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                error_text: errorText,
                session_id: currentSession,
                include_ai_analysis: includeAI,
            }),
        });

        const data = await response.json();
        let html = '';

        // Known pattern
        if (data.known_pattern) {
            html += `
                <div class="service-card" style="border-color: var(--warning); margin-bottom: 16px;">
                    <h3>Known Error Pattern: ${data.known_pattern.key}</h3>
                    <p style="color: var(--text-secondary);">${data.known_pattern.description}</p>
                </div>
            `;
        }

        // Quick fixes
        if (data.quick_fixes && data.quick_fixes.length > 0) {
            html += '<div class="service-card" style="border-color: var(--success); margin-bottom: 16px;">';
            html += '<h3>Quick Fixes</h3><ul>';
            data.quick_fixes.forEach(fix => {
                html += `<li style="margin: 4px 0; color: var(--text-secondary);">${escapeHtml(fix)}</li>`;
            });
            html += '</ul></div>';
        }

        // Code locations
        if (data.code_locations && data.code_locations.length > 0) {
            html += '<div class="service-card" style="margin-bottom: 16px;">';
            html += `<h3>Found in ${data.code_locations.length} Code Location(s)</h3>`;
            data.code_locations.forEach(loc => {
                html += `
                    <div style="margin: 10px 0; padding: 10px; background: var(--bg-primary); border-radius: var(--radius-sm);">
                        <div style="font-family: var(--font-mono); font-size: 12px; color: var(--accent-light); margin-bottom: 6px;">
                            ${escapeHtml(loc.file)} : line ${loc.line}
                        </div>
                        <pre style="font-size: 12px; overflow-x: auto;"><code>${escapeHtml(loc.context || loc.matched_line || '')}</code></pre>
                    </div>
                `;
            });
            html += '</div>';
        }

        // AI Analysis
        if (data.ai_analysis) {
            html += '<div class="service-card" style="border-color: var(--accent); margin-bottom: 16px;">';
            html += '<h3>AI Analysis (Gemini)</h3>';
            try {
                html += `<div class="message-text">${marked.parse(data.ai_analysis)}</div>`;
            } catch {
                html += `<pre>${escapeHtml(data.ai_analysis)}</pre>`;
            }
            html += '</div>';
        }

        if (!html) {
            html = '<div style="color: var(--text-muted); padding: 20px;">No results found. Try a different error message or keywords.</div>';
        }

        resultsDiv.innerHTML = html;

        // Highlight code blocks
        resultsDiv.querySelectorAll('pre code').forEach(block => {
            try { hljs.highlightElement(block); } catch {}
        });

    } catch (error) {
        resultsDiv.innerHTML = `<div style="color: var(--error);">Error: ${error.message}</div>`;
    }
}

// ═══════════════════════════════════════════════════════
// Services
// ═══════════════════════════════════════════════════════

async function loadServices() {
    const grid = document.getElementById('servicesList');
    grid.innerHTML = '<div class="loading"><span class="spinner"></span> Loading services...</div>';

    try {
        const response = await fetch(`${API_BASE}/api/actions/services`);
        const data = await response.json();

        if (!data.services || data.services.length === 0) {
            grid.innerHTML = '<div style="color: var(--text-muted);">No services registered.</div>';
            return;
        }

        grid.innerHTML = data.services.map(svc => `
            <div class="service-card">
                <h3>${escapeHtml(svc.name)}</h3>
                <div class="service-url">${escapeHtml(svc.url)}</div>
                <p style="color: var(--text-secondary); font-size: 13px; margin-bottom: 8px;">
                    ${escapeHtml(svc.description)}
                </p>
                <button class="btn-sm" onclick="checkServiceHealth('${svc.id}', this)">
                    Check Health
                </button>
                <div class="service-health-result" id="health-${svc.id}" style="margin-top: 8px;"></div>
                ${Object.keys(svc.actions).length > 0 ? `
                    <dl class="service-actions-list">
                        ${Object.entries(svc.actions).map(([k, v]) => `
                            <dt>${escapeHtml(k)}</dt>
                            <dd>${escapeHtml(v)}</dd>
                        `).join('')}
                    </dl>
                ` : ''}
            </div>
        `).join('');

    } catch (error) {
        grid.innerHTML = `<div style="color: var(--error);">Error loading services: ${error.message}</div>`;
    }
}

async function checkServiceHealth(serviceId, btn) {
    const resultDiv = document.getElementById(`health-${serviceId}`);
    resultDiv.innerHTML = '<div class="loading"><span class="spinner"></span></div>';

    try {
        const response = await fetch(`${API_BASE}/api/actions/services/${serviceId}/health`);
        const data = await response.json();

        const status = data.status || 'unknown';
        resultDiv.innerHTML = `
            <span class="service-status ${status}">${status.toUpperCase()}</span>
            ${data.response_time_ms ? `<span style="font-size: 12px; color: var(--text-muted); margin-left: 8px;">${Math.round(data.response_time_ms)}ms</span>` : ''}
            ${data.error ? `<div style="font-size: 12px; color: var(--error); margin-top: 4px;">${escapeHtml(data.error)}</div>` : ''}
        `;
    } catch (error) {
        resultDiv.innerHTML = `<span class="service-status error">ERROR</span>`;
    }
}

async function checkAllServices() {
    const grid = document.getElementById('servicesList');
    grid.innerHTML = '<div class="loading"><span class="spinner"></span> Checking all services...</div>';

    try {
        const response = await fetch(`${API_BASE}/api/actions/health/all`);
        const data = await response.json();

        grid.innerHTML = data.services.map(svc => `
            <div class="service-card" style="border-color: ${svc.status === 'healthy' ? 'var(--success)' : svc.status === 'unreachable' ? 'var(--error)' : 'var(--warning)'};">
                <h3>${escapeHtml(svc.service || svc.service_id)}</h3>
                <div class="service-url">${escapeHtml(svc.url || '')}</div>
                <span class="service-status ${svc.status}">${svc.status?.toUpperCase()}</span>
                ${svc.response_time_ms ? `<span style="font-size: 12px; color: var(--text-muted); margin-left: 8px;">${Math.round(svc.response_time_ms)}ms</span>` : ''}
                ${svc.error ? `<div style="font-size: 12px; color: var(--error); margin-top: 8px;">${escapeHtml(svc.error)}</div>` : ''}
                ${svc.message ? `<div style="font-size: 12px; color: var(--success); margin-top: 8px;">${escapeHtml(svc.message)}</div>` : ''}
            </div>
        `).join('');

    } catch (error) {
        grid.innerHTML = `<div style="color: var(--error);">Error: ${error.message}</div>`;
    }
}

// ═══════════════════════════════════════════════════════
// Codebase Explorer
// ═══════════════════════════════════════════════════════

async function loadProjectStructure() {
    const treeEl = document.getElementById('projectTree');
    treeEl.textContent = 'Loading project structure...';

    try {
        const response = await fetch(`${API_BASE}/api/search/structure`);
        const data = await response.json();

        treeEl.textContent = data.tree || 'No files indexed.';
        document.getElementById('indexStatus').textContent =
            `${data.total_files} files indexed (${Math.round(data.total_size_kb)} KB)`;

    } catch (error) {
        treeEl.textContent = `Error: ${error.message}`;
    }
}

async function searchCode() {
    const query = document.getElementById('codeSearchInput').value.trim();
    if (!query) return;

    const resultsDiv = document.getElementById('codeResults');
    resultsDiv.innerHTML = '<div class="loading"><span class="spinner"></span> Searching...</div>';

    try {
        const response = await fetch(`${API_BASE}/api/search/code`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query }),
        });

        const data = await response.json();

        if (!data.results || data.results.length === 0) {
            resultsDiv.innerHTML = '<div style="color: var(--text-muted);">No results found.</div>';
            return;
        }

        resultsDiv.innerHTML = data.results.map(r => {
            if (r.match_type === 'filename') {
                return `
                    <div style="padding: 8px; border-bottom: 1px solid var(--border);">
                        <div style="font-family: var(--font-mono); font-size: 12px; color: var(--accent-light);">
                            ${escapeHtml(r.file)}
                        </div>
                        <div style="font-size: 11px; color: var(--text-muted);">${r.category} | ${r.size} bytes</div>
                    </div>
                `;
            }
            return `
                <div style="padding: 8px; border-bottom: 1px solid var(--border);">
                    <div style="font-family: var(--font-mono); font-size: 12px; color: var(--accent-light);">
                        ${escapeHtml(r.file)} <span style="color: var(--text-muted);">(${r.total_matches} matches)</span>
                    </div>
                    ${(r.matches || []).slice(0, 3).map(m => `
                        <div style="font-size: 12px; color: var(--text-secondary); margin: 2px 0; padding-left: 12px;">
                            <span style="color: var(--text-muted);">L${m[0]}:</span> ${escapeHtml(m[1].substring(0, 120))}
                        </div>
                    `).join('')}
                </div>
            `;
        }).join('');

    } catch (error) {
        resultsDiv.innerHTML = `<div style="color: var(--error);">Error: ${error.message}</div>`;
    }
}

async function reindexCodebase() {
    const statusEl = document.getElementById('indexStatus');
    statusEl.textContent = 'Re-indexing...';

    try {
        const response = await fetch(`${API_BASE}/api/reindex`, { method: 'POST' });
        const data = await response.json();
        statusEl.textContent = data.summary || data.message || 'Reindex complete';
        loadProjectStructure();
    } catch (error) {
        statusEl.textContent = `Error: ${error.message}`;
    }
}

// ═══════════════════════════════════════════════════════
// Status
// ═══════════════════════════════════════════════════════

async function refreshStatus() {
    const indicator = document.getElementById('statusIndicator');
    const dot = indicator.querySelector('.status-dot');
    const text = indicator.querySelector('.status-text');

    try {
        const response = await fetch(`${API_BASE}/health`);
        const data = await response.json();

        if (data.status === 'healthy') {
            dot.className = 'status-dot healthy';
            text.textContent = `Online | ${data.indexed_files} files indexed`;
        } else {
            dot.className = 'status-dot error';
            text.textContent = 'Unhealthy';
        }
    } catch {
        dot.className = 'status-dot error';
        text.textContent = 'Offline';
    }
}

// ═══════════════════════════════════════════════════════
// Utilities
// ═══════════════════════════════════════════════════════

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Auto-resize textarea
document.addEventListener('DOMContentLoaded', () => {
    const textarea = document.getElementById('chatInput');
    if (textarea) {
        textarea.addEventListener('input', () => {
            textarea.style.height = 'auto';
            textarea.style.height = Math.min(textarea.scrollHeight, 150) + 'px';
        });
    }

    // Check status on load
    refreshStatus();
});

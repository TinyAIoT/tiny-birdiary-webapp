/**
 * TinyBirdiary Frontend Application
 * Connects to the backend API and WebSocket for real-time updates
 */

// Configuration
const API_BASE = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'
    ? 'http://localhost:8000'
    : '';
const WS_URL = API_BASE.replace('http', 'ws') + '/ws/live';

// State
let currentPage = 1;
let totalPages = 1;
let filters = {
    bird_name: '',
    box_id: '',
    from_date: '',
    to_date: '',
    min_confidence: ''
};
let websocket = null;

// =============================================================================
// Initialization
// =============================================================================

document.addEventListener('DOMContentLoaded', () => {
    loadStats();
    loadFilters();
    loadSightings();
    connectWebSocket();
});

// =============================================================================
// API Functions
// =============================================================================

async function apiGet(endpoint, params = {}) {
    const url = new URL(API_BASE + endpoint, window.location.origin);
    Object.entries(params).forEach(([key, value]) => {
        if (value) url.searchParams.append(key, value);
    });
    
    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`API error: ${response.status}`);
    }
    return response.json();
}

async function loadStats() {
    try {
        const stats = await apiGet('/api/stats');
        document.getElementById('totalSightings').textContent = stats.total_sightings;
        document.getElementById('uniqueBirds').textContent = stats.unique_birds;
        document.getElementById('todaySightings').textContent = stats.sightings_today;
    } catch (error) {
        console.error('Failed to load stats:', error);
    }
}

async function loadFilters() {
    try {
        // Load bird species
        const birds = await apiGet('/api/birds');
        const birdSelect = document.getElementById('birdFilter');
        birds.forEach(bird => {
            const option = document.createElement('option');
            option.value = bird;
            option.textContent = bird;
            birdSelect.appendChild(option);
        });
        
        // Load boxes
        const boxes = await apiGet('/api/boxes');
        const boxSelect = document.getElementById('boxFilter');
        boxes.forEach(box => {
            const option = document.createElement('option');
            option.value = box;
            option.textContent = box;
            boxSelect.appendChild(option);
        });
    } catch (error) {
        console.error('Failed to load filters:', error);
    }
}

async function loadSightings(page = 1) {
    const gallery = document.getElementById('gallery');
    
    // Clear gallery and show loading
    gallery.innerHTML = '<div class="loading">Loading sightings...</div>';
    
    try {
        const params = {
            page: page,
            limit: 12,
            ...filters
        };
        
        const data = await apiGet('/api/sightings', params);
        
        // Clear loading
        gallery.innerHTML = '';
        
        if (data.items.length === 0) {
            gallery.innerHTML = `
                <div class="empty-state">
                    <h3>No sightings found</h3>
                    <p>No bird sightings match your current filters. Try adjusting the filters or wait for new birds!</p>
                </div>
            `;
        } else {
            data.items.forEach(sighting => {
                gallery.appendChild(createSightingCard(sighting));
            });
        }
        
        currentPage = data.page;
        totalPages = data.pages;
        renderPagination();
        
    } catch (error) {
        console.error('Failed to load sightings:', error);
        gallery.innerHTML = '<div class="loading">Failed to load sightings. Is the backend running?</div>';
    }
}

// =============================================================================
// UI Components
// =============================================================================

function createSightingCard(sighting, isNew = false) {
    const card = document.createElement('div');
    card.className = 'sighting-card' + (isNew ? ' new' : '') + (!sighting.gif_path ? ' recording' : '');
    card.dataset.sightingId = sighting.id;
    card.onclick = () => showSightingDetail(sighting.id);
    
    const imageUrl = sighting.gif_path 
        ? `${API_BASE}/api/sightings/${sighting.id}/gif`
        : 'data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><rect fill=%22%23e8f5e9%22 width=%22100%22 height=%22100%22/><text x=%2250%22 y=%2250%22 text-anchor=%22middle%22 fill=%22%232e7d32%22 font-size=%2212%22>Recording...</text></svg>';
    
    const date = new Date(sighting.captured_at);
    const dateStr = date.toLocaleDateString('de-DE', {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
    });
    const timeStr = date.toLocaleTimeString('de-DE', {
        hour: '2-digit',
        minute: '2-digit'
    });
    
    card.innerHTML = `
        <img class="card-image" 
             src="${imageUrl}" 
             alt="${sighting.bird_name}"
             onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><rect fill=%22%23eee%22 width=%22100%22 height=%22100%22/><text x=%2250%22 y=%2255%22 text-anchor=%22middle%22 fill=%22%23999%22 font-size=%2214%22>No image</text></svg>'">
        <div class="card-info">
            <div class="bird-name">
                ${escapeHtml(sighting.bird_name)}
                ${sighting.confidence ? `<span class="confidence-badge">${Math.round(sighting.confidence * 100)}%</span>` : ''}
            </div>
            <div class="card-meta">
                <span>📅 ${dateStr} at ${timeStr}</span>
                <span class="image-count">📷 ${sighting.image_count} frames</span>
                ${sighting.weight_g != null ? `<span class="weight-badge">⚖️ ${sighting.weight_g.toFixed(1)} g</span>` : ''}
            </div>
        </div>
    `;
    
    return card;
}

function renderPagination() {
    const pagination = document.getElementById('pagination');
    pagination.innerHTML = '';
    
    if (totalPages <= 1) return;
    
    // Previous button
    const prevBtn = document.createElement('button');
    prevBtn.textContent = '← Previous';
    prevBtn.disabled = currentPage === 1;
    prevBtn.onclick = () => loadSightings(currentPage - 1);
    pagination.appendChild(prevBtn);
    
    // Page numbers
    const startPage = Math.max(1, currentPage - 2);
    const endPage = Math.min(totalPages, currentPage + 2);
    
    if (startPage > 1) {
        pagination.appendChild(createPageButton(1));
        if (startPage > 2) {
            const dots = document.createElement('span');
            dots.textContent = '...';
            dots.style.padding = '0.5rem';
            pagination.appendChild(dots);
        }
    }
    
    for (let i = startPage; i <= endPage; i++) {
        pagination.appendChild(createPageButton(i));
    }
    
    if (endPage < totalPages) {
        if (endPage < totalPages - 1) {
            const dots = document.createElement('span');
            dots.textContent = '...';
            dots.style.padding = '0.5rem';
            pagination.appendChild(dots);
        }
        pagination.appendChild(createPageButton(totalPages));
    }
    
    // Next button
    const nextBtn = document.createElement('button');
    nextBtn.textContent = 'Next →';
    nextBtn.disabled = currentPage === totalPages;
    nextBtn.onclick = () => loadSightings(currentPage + 1);
    pagination.appendChild(nextBtn);
}

function createPageButton(page) {
    const btn = document.createElement('button');
    btn.textContent = page;
    btn.className = page === currentPage ? 'active' : '';
    btn.onclick = () => loadSightings(page);
    return btn;
}

// =============================================================================
// Modal
// =============================================================================

async function showSightingDetail(sightingId) {
    const modal = document.getElementById('detailModal');
    const modalBody = document.getElementById('modalBody');
    
    try {
        const sighting = await apiGet(`/api/sightings/${sightingId}`);
        
        const date = new Date(sighting.captured_at);
        const dateStr = date.toLocaleDateString('de-DE', {
            weekday: 'long',
            year: 'numeric',
            month: 'long',
            day: 'numeric'
        });
        const timeStr = date.toLocaleTimeString('de-DE');
        
        const gifUrl = sighting.gif_path 
            ? `${API_BASE}/api/sightings/${sightingId}/gif`
            : null;
        
        let thumbnailsHtml = '';
        if (sighting.images && sighting.images.length > 0) {
            thumbnailsHtml = `
                <h4>Individual Frames (${sighting.images.length})</h4>
                <div class="image-thumbnails">
                    ${sighting.images.map(img => `
                        <img src="${API_BASE}/api/sightings/${sightingId}/images/${img.sequence_num}" 
                             alt="Frame ${img.sequence_num}"
                             onclick="window.open('${API_BASE}/api/sightings/${sightingId}/images/${img.sequence_num}', '_blank')">
                    `).join('')}
                </div>
            `;
        }
        
        modalBody.innerHTML = `
            ${gifUrl ? `<a href="${gifUrl}" download="${sighting.bird_name.replace(/\s+/g, '_')}_${sightingId}.gif" class="modal-gif-link" title="Click to download"><img class="modal-gif" src="${gifUrl}" alt="${sighting.bird_name}"></a>` : ''}
            <div class="modal-details">
                <h2>${escapeHtml(sighting.bird_name)} ${sighting.confidence ? `<span class="confidence-badge large">${Math.round(sighting.confidence * 100)}%</span>` : ''}</h2>
                <p>📅 ${dateStr} at ${timeStr}</p>
                <p>📷 ${sighting.image_count} frames captured</p>
                ${sighting.weight_g != null ? `<p>⚖️ Weight: <strong>${sighting.weight_g.toFixed(1)} g</strong></p>` : ''}
                ${thumbnailsHtml}
                <div class="modal-actions">
                    <button class="btn btn-danger" onclick="deleteSighting(${sightingId})">🗑️ Delete Sighting</button>
                </div>
            </div>
        `;
        
        modal.classList.add('active');
        
    } catch (error) {
        console.error('Failed to load sighting detail:', error);
        showToast('Error', 'Failed to load sighting details', 'error');
    }
}

function closeModal() {
    document.getElementById('detailModal').classList.remove('active');
}

async function deleteSighting(sightingId) {
    if (!confirm('Are you sure you want to delete this sighting? This cannot be undone.')) {
        return;
    }
    
    try {
        const response = await fetch(`${API_BASE}/api/sightings/${sightingId}`, {
            method: 'DELETE'
        });
        
        if (!response.ok) {
            throw new Error(`Delete failed: ${response.status}`);
        }
        
        showToast('Deleted', 'Sighting removed successfully', 'info');
        closeModal();
        loadSightings(currentPage);
        loadStats();
        
    } catch (error) {
        console.error('Failed to delete sighting:', error);
        showToast('Error', 'Failed to delete sighting', 'error');
    }
}

// Close modal on escape key
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeModal();
});

// Close modal on backdrop click
document.getElementById('detailModal').addEventListener('click', (e) => {
    if (e.target.classList.contains('modal')) closeModal();
});

// =============================================================================
// Filters
// =============================================================================

function applyFilters() {
    filters.bird_name = document.getElementById('birdFilter').value;
    filters.from_date = document.getElementById('fromDate').value;
    filters.to_date = document.getElementById('toDate').value;
    const confidenceValue = document.getElementById('minConfidence').value;
    filters.min_confidence = confidenceValue > 0 ? (confidenceValue / 100).toFixed(2) : '';
    loadSightings(1);
}

function clearFilters() {
    document.getElementById('birdFilter').value = '';
    document.getElementById('fromDate').value = '';
    document.getElementById('toDate').value = '';
    document.getElementById('minConfidence').value = 0;
    updateConfidenceLabel(0);
    filters = { bird_name: '', box_id: '', from_date: '', to_date: '', min_confidence: '' };
    loadSightings(1);
}

function updateConfidenceLabel(value) {
    document.getElementById('confidenceLabel').textContent = value + '%';
}

// =============================================================================
// WebSocket
// =============================================================================

function connectWebSocket() {
    const statusEl = document.getElementById('connectionStatus');
    const statusDot = statusEl.querySelector('.status-dot');
    const statusText = statusEl.querySelector('.status-text');
    
    try {
        websocket = new WebSocket(WS_URL);
        
        websocket.onopen = () => {
            console.log('WebSocket connected');
            statusDot.className = 'status-dot connected';
            statusText.textContent = 'Live';
        };
        
        websocket.onclose = () => {
            console.log('WebSocket disconnected');
            statusDot.className = 'status-dot disconnected';
            statusText.textContent = 'Disconnected';
            
            // Reconnect after 5 seconds
            setTimeout(connectWebSocket, 5000);
        };
        
        websocket.onerror = (error) => {
            console.error('WebSocket error:', error);
            statusDot.className = 'status-dot disconnected';
            statusText.textContent = 'Error';
        };
        
        websocket.onmessage = (event) => {
            const message = JSON.parse(event.data);
            handleWebSocketMessage(message);
        };
        
    } catch (error) {
        console.error('Failed to connect WebSocket:', error);
        statusDot.className = 'status-dot disconnected';
        statusText.textContent = 'Offline';
    }
}

function handleWebSocketMessage(message) {
    console.log('WebSocket message:', message);
    
    switch (message.event) {
        case 'new_sighting':
            showToast(
                '🐦 New Bird Detected!',
                `${message.data.bird_name} spotted at ${message.data.box_id}`,
                'success'
            );
            // Update stats
            loadStats();
            // Add card immediately if on first page
            if (currentPage === 1) {
                addNewSightingCard(message.data);
            }
            break;
            
        case 'sighting_complete':
            showToast(
                '📷 Sighting Complete',
                `GIF generated with ${message.data.image_count} frames`,
                'info'
            );
            // Update the existing card with GIF, or reload if card not found
            const updated = updateSightingCard(message.data.sighting_id, message.data);
            if (!updated && currentPage === 1) {
                loadSightings(1);
            }
            // Refresh filters in case there's a new bird species
            loadFilters();
            break;
    }
}

function addNewSightingCard(data) {
    const gallery = document.getElementById('gallery');
    
    // Remove empty state if present
    const emptyState = gallery.querySelector('.empty-state');
    if (emptyState) {
        emptyState.remove();
    }
    
    // Create a temporary sighting object for the card
    const sighting = {
        id: data.sighting_id,
        bird_name: data.bird_name,
        confidence: data.confidence,
        weight_g: data.weight_g,
        box_id: data.box_id,
        captured_at: data.captured_at,
        image_count: 0,
        gif_path: null
    };
    
    const card = createSightingCard(sighting, true);
    card.dataset.sightingId = data.sighting_id;
    
    // Insert at the beginning
    gallery.insertBefore(card, gallery.firstChild);
}

function updateSightingCard(sightingId, data) {
    const card = document.querySelector(`.sighting-card[data-sighting-id="${sightingId}"]`);
    if (!card) return false;
    
    // Remove recording state
    card.classList.remove('recording');
    
    // Update image count display
    const imageCount = card.querySelector('.image-count');
    if (imageCount) {
        imageCount.textContent = `📷 ${data.image_count} frames`;
    }
    
    // Update the GIF image
    const img = card.querySelector('.card-image');
    if (img && data.gif_path) {
        img.src = `${API_BASE}/api/sightings/${sightingId}/gif`;
    }
    
    // Re-highlight the card
    card.classList.remove('new');
    void card.offsetWidth; // Trigger reflow
    card.classList.add('new');
    
    return true;
}

// =============================================================================
// Toast Notifications
// =============================================================================

function showToast(title, message, type = 'success') {
    const container = document.getElementById('toastContainer');
    
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `
        <div class="toast-title">${escapeHtml(title)}</div>
        <div class="toast-message">${escapeHtml(message)}</div>
    `;
    
    container.appendChild(toast);
    
    // Remove after 5 seconds
    setTimeout(() => {
        toast.style.animation = 'slideIn 0.3s ease-out reverse';
        setTimeout(() => toast.remove(), 300);
    }, 5000);
}

// =============================================================================
// Utilities
// =============================================================================

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

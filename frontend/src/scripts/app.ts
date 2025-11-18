import { showModal, hideModal, initModal } from './ui';

const API_BASE = 'http://localhost:8000';

// Types
interface Episode {
  id: number;
  filename: string;
  title?: string;
  podcast_name?: string;
  episode_number?: number;
  status: string;
  created_at: string;
}

interface Job {
  id: number;
  filename: string;
  title?: string;
  status: string;
  created_at: string;
  latest_log?: {
    message: string;
    level: string;
    timestamp: string;
  };
}

// State
let selectedEpisodeId: number | null = null;
let selectedEpisodeName: string | null = null;
let selectedPodcastName: string | null = null;
let filters = { podcast: '' };
let allEpisodes: Episode[] = [];
let searchQuery = '';

// DOM Elements
const episodesList = document.getElementById('episodesList') as HTMLDivElement;
const podcastFilter = document.getElementById('podcastFilter') as HTMLSelectElement;
const chatMessages = document.getElementById('chatMessages') as HTMLDivElement;
const chatInput = document.getElementById('chatInput') as HTMLInputElement;
const sendBtn = document.getElementById('sendBtn') as HTMLButtonElement;
const chatTitle = document.getElementById('chatTitle') as HTMLHeadingElement;
const episodeBadge = document.getElementById('episodeBadge') as HTMLDivElement;
const episodeSearch = document.getElementById('episodeSearch') as HTMLInputElement;
const episodeCount = document.getElementById('episodeCount') as HTMLSpanElement;
const clearSearch = document.getElementById('clearSearch') as HTMLButtonElement;

// ============================================================================
// EPISODES
// ============================================================================
async function loadFilters() {
  try {
    const response = await fetch(`${API_BASE}/episodes/filters`);
    if (!response.ok) throw new Error('Failed to load filters');
    const data = await response.json();
    
    podcastFilter.innerHTML = '<option value="">All Podcasts</option>';
    data.podcasts.forEach((podcast: string) => {
      const option = document.createElement('option');
      option.value = podcast;
      option.textContent = podcast;
      if (filters.podcast === podcast) option.selected = true;
      podcastFilter.appendChild(option);
    });
  } catch (err) {
    console.error('Error loading filters:', err);
  }
}

async function loadEpisodes() {
  try {
    let url = `${API_BASE}/episodes?status=completed`;
    if (filters.podcast) url += `&podcast_name=${encodeURIComponent(filters.podcast)}`;
    
    const response = await fetch(url);
    if (!response.ok) throw new Error('Failed to load episodes');
    allEpisodes = await response.json();
    
    renderEpisodes();
    
  } catch (err) {
    console.error('Error loading episodes:', err);
    episodesList.innerHTML = '<div class="loading">Error loading episodes</div>';
  }
}

function renderEpisodes() {
  const filteredEpisodes = allEpisodes.filter(ep => {
    if (!searchQuery) return true;
    
    const searchLower = searchQuery.toLowerCase();
    const title = (ep.title || ep.filename || '').toLowerCase();
    const podcast = (ep.podcast_name || '').toLowerCase();
    const epNum = ep.episode_number ? `ep ${ep.episode_number}` : '';
    
    return title.includes(searchLower) || 
           podcast.includes(searchLower) || 
           epNum.includes(searchLower);
  });
  
  // Update episode count
  episodeCount.textContent = filteredEpisodes.length.toString();
  
  if (filteredEpisodes.length === 0) {
    episodesList.innerHTML = searchQuery 
      ? '<div class="loading">No episodes match your search</div>'
      : '<div class="loading">No completed episodes yet</div>';
    return;
  }
  
  episodesList.innerHTML = '';
  
  // Add "All episodes" option at the top
  const allDiv = document.createElement('div');
  allDiv.className = `episode-item all-episodes ${selectedEpisodeId === null ? 'selected' : ''}`;
  allDiv.innerHTML = `
    <div class="episode-title">📚 All episodes</div>
    <div class="episode-meta">${filteredEpisodes.length} episode${filteredEpisodes.length !== 1 ? 's' : ''}</div>
  `;
  allDiv.addEventListener('click', () => {
    const podcastName = filters.podcast || 'All Podcasts';
    selectEpisode(null, 'All episodes', podcastName);
  });
  episodesList.appendChild(allDiv);
  
  // Add divider
  const divider = document.createElement('div');
  divider.className = 'episode-divider';
  episodesList.appendChild(divider);
  
  filteredEpisodes.forEach(ep => {
    const div = document.createElement('div');
    div.className = `episode-item ${selectedEpisodeId === ep.id ? 'selected' : ''}`;
    div.dataset.id = ep.id.toString();
    
    let title = ep.title || ep.filename || 'Untitled Episode';
    if (ep.episode_number) {
      title = `Ep ${ep.episode_number}: ${title}`;
    }
    
    const meta = [];
    if (ep.podcast_name) meta.push(ep.podcast_name);
    if (ep.created_at) {
      const date = new Date(ep.created_at).toLocaleDateString();
      meta.push(date);
    }
    
    div.innerHTML = `
      <div class="episode-title">${title}</div>
      <div class="episode-meta">${meta.join(' • ')}</div>
    `;
    
    div.addEventListener('click', () => selectEpisode(ep.id, title, ep.podcast_name || null));
    episodesList.appendChild(div);
  });
}

function selectEpisode(id: number | null, name: string, podcastName: string | null = null) {
  selectedEpisodeId = id;
  selectedEpisodeName = name;
  selectedPodcastName = podcastName;
  
  document.querySelectorAll('.episode-item').forEach(item => {
    item.classList.remove('selected');
  });
  
  if (id) {
    const selector = `[data-id="${id}"]`;
    document.querySelector(selector)?.classList.add('selected');
  } else {
    // Select "All episodes" item
    document.querySelector('.all-episodes')?.classList.add('selected');
  }
  
  chatTitle.textContent = 'Chat';
  episodeBadge.textContent = name;
  episodeBadge.style.display = 'block';
  
  // When "All episodes" is selected (id is null), search across podcast
  // When a specific episode is selected, search only that episode
  const scopeText = id === null 
    ? `all episodes of ${podcastName}` 
    : `"${name}"`;
  
  chatMessages.innerHTML = `
    <div class="message bot-message">
      <div class="message-content">
        <p>Ask me anything about ${scopeText}!</p>
      </div>
    </div>
  `;
  
  if (currentView !== 'chat') {
    switchView('chat');
  }
}

// Chat
sendBtn.addEventListener('click', sendMessage);
chatInput.addEventListener('keypress', (e) => {
  if (e.key === 'Enter') sendMessage();
});

async function sendMessage() {
  const question = chatInput.value.trim();
  if (!question) return;
  
  addMessage('user', question);
  chatInput.value = '';
  
  // Add loading indicator
  const loadingId = addLoadingMessage();
  
  try {
    // Build request based on whether a specific episode or all episodes is selected
    const requestBody: any = { question: question };
    
    // If selectedEpisodeId is null, we're searching across all episodes of the podcast
    // If selectedEpisodeId is set, we're searching only that episode
    if (selectedEpisodeId === null && selectedPodcastName && selectedPodcastName !== 'All Podcasts') {
      // Search within a specific podcast's episodes
      requestBody.podcast_name = selectedPodcastName;
    } else if (selectedEpisodeId) {
      // Search within a specific episode
      requestBody.episode_id = selectedEpisodeId;
    }
    // If selectedPodcastName is 'All Podcasts' and selectedEpisodeId is null,
    // don't send either parameter - search across all episodes
    
    const response = await fetch(`${API_BASE}/ask`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(requestBody)
    });
    
    // Remove loading indicator
    removeLoadingMessage(loadingId);
    
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || 'Failed to get answer');
    }
    
    const data = await response.json();
    
    // Create stats object (mock for now, we can enhance later)
    const stats = {
      tokens: Math.round(data.answer.split(' ').length * 1.3), // rough estimate, rounded
      time: '1.2' // we can track this if needed
    };
    
    addMessage('bot', data.answer, data.reasoning, stats);
    
  } catch (err) {
    // Remove loading indicator on error
    removeLoadingMessage(loadingId);
    console.error('Error:', err);
    addMessage('bot', `❌ ${(err as Error).message}`);
  }
}

function addMessage(sender: string, text: string, reasoning?: string | null, stats?: any) {
  const div = document.createElement('div');
  div.className = `message ${sender}-message`;
  
  let content = '';
  
  // Add reasoning block if present (for bot messages)
  if (sender === 'bot' && reasoning) {
    content += `
      <div class="reasoning-block">
        <button class="reasoning-toggle">
          <svg class="reasoning-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor">
            <path d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z"/>
          </svg>
          <span class="reasoning-label">Reasoning</span>
          <svg class="reasoning-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor">
            <polyline points="6 9 12 15 18 9"></polyline>
          </svg>
        </button>
        <div class="reasoning-content hidden">
          <div class="reasoning-text">${escapeHtml(reasoning)}</div>
        </div>
      </div>
    `;
  }
  
  content += `
    <div class="message-content">
      <p>${escapeHtml(text)}</p>
    </div>
  `;
  
  // Add statistics row for bot messages (like llama.cpp)
  if (sender === 'bot' && stats) {
    content += `
      <div class="message-stats">
        <div class="stat-item">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>
          </svg>
          <span>${stats.tokens || 0} tokens</span>
        </div>
        <div class="stat-item">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="10"/>
            <polyline points="12 6 12 12 16 14"/>
          </svg>
          <span>${stats.time || '0'}s</span>
        </div>
      </div>
    `;
  }
  
  // Add action buttons (copy, etc)
  content += `
    <div class="message-actions">
      <button class="message-action-btn copy-btn" title="Copy">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
        </svg>
      </button>
    </div>
  `;
  
  div.innerHTML = content;
  
  // Add click handler for reasoning toggle if present
  if (sender === 'bot' && reasoning) {
    const toggle = div.querySelector('.reasoning-toggle');
    const reasoningContent = div.querySelector('.reasoning-content');
    const chevron = div.querySelector('.reasoning-chevron');
    
    if (toggle && reasoningContent && chevron) {
      toggle.addEventListener('click', () => {
        reasoningContent.classList.toggle('hidden');
        chevron.classList.toggle('rotated');
      });
    }
  }
  
  // Add copy handler
  const copyBtn = div.querySelector('.copy-btn');
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(text);
        copyBtn.innerHTML = `
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="20 6 9 17 4 12"/>
          </svg>
        `;
        setTimeout(() => {
          copyBtn.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
              <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
            </svg>
          `;
        }, 2000);
      } catch (err) {
        console.error('Failed to copy:', err);
      }
    });
  }
  
  chatMessages.appendChild(div);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function escapeHtml(text: string): string {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

function addLoadingMessage(): string {
  const loadingId = `loading-${Date.now()}`;
  const div = document.createElement('div');
  div.id = loadingId;
  div.className = 'message bot-message loading-message';
  div.innerHTML = `
    <div class="message-content">
      <div class="loading-dots">
        <span></span>
        <span></span>
        <span></span>
      </div>
    </div>
  `;
  chatMessages.appendChild(div);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return loadingId;
}

function removeLoadingMessage(loadingId: string) {
  const loadingMsg = document.getElementById(loadingId);
  if (loadingMsg) {
    loadingMsg.remove();
  }
}

// ============================================================================
// INITIALIZATION
// ============================================================================

// Removed unused view-related functions

// Filters
podcastFilter.addEventListener('change', (e) => {
  const target = e.target as HTMLSelectElement;
  filters.podcast = target.value;
  loadEpisodes();
});

// Episode search
episodeSearch.addEventListener('input', (e) => {
  const target = e.target as HTMLInputElement;
  searchQuery = target.value;
  renderEpisodes();
  
  // Show/hide clear button
  if (searchQuery) {
    clearSearch.style.display = 'flex';
  } else {
    clearSearch.style.display = 'none';
  }
});

clearSearch.addEventListener('click', () => {
  searchQuery = '';
  episodeSearch.value = '';
  clearSearch.style.display = 'none';
  renderEpisodes();
});

// Removed refresh button - episodes auto-refresh every 10 seconds

// Auto-refresh episodes
setInterval(() => {
  loadEpisodes();
}, 10000);  // Every 10 seconds

// Status indicator
async function loadSystemStatus() {
  try {
    const response = await fetch(`${API_BASE}/health`);
    const data = await response.json();
    
    const statusDot = document.getElementById('statusDot');
    const statusList = document.getElementById('statusList');
    
    if (!statusDot || !statusList) return;
    
    // Update status dot
    statusDot.className = `status-dot ${data.overall}`;
    
    // Build service list
    const serviceIcons: Record<string, string> = {
      api: '🚀',
      database: '🗄️',
      llama_server: '🧠',
      whisper: '🎤'
    };
    
    const serviceNames: Record<string, string> = {
      api: 'FastAPI',
      database: 'PostgreSQL',
      llama_server: 'llama.cpp Server',
      whisper: 'Whisper Model'
    };
    
    statusList.innerHTML = '';
    
    Object.entries(data.services).forEach(([key, service]: [string, any]) => {
      const div = document.createElement('div');
      div.className = `service-status ${service.status}`;
      
      div.innerHTML = `
        <div class="service-icon ${service.status}">
          ${serviceIcons[key] || '⚙️'}
        </div>
        <div class="service-info">
          <div class="service-name">${serviceNames[key] || key}</div>
          <div class="service-message">${service.message}</div>
        </div>
      `;
      
      statusList.appendChild(div);
    });
    
  } catch (err) {
    console.error('Error loading system status:', err);
    const statusDot = document.getElementById('statusDot');
    if (statusDot) statusDot.className = 'status-dot unhealthy';
  }
}

// Status dropdown toggle
const statusButton = document.getElementById('statusButton');
const statusDropdown = document.getElementById('statusDropdown');
const refreshStatus = document.getElementById('refreshStatus');

statusButton?.addEventListener('click', () => {
  statusDropdown?.classList.toggle('show');
  if (statusDropdown?.classList.contains('show')) {
    loadSystemStatus();
  }
});

// Close dropdown when clicking outside
document.addEventListener('click', (e) => {
  const target = e.target as HTMLElement;
  if (!target.closest('.status-indicator')) {
    statusDropdown?.classList.remove('show');
  }
});

refreshStatus?.addEventListener('click', () => {
  loadSystemStatus();
});

// Initialize
initModal();
loadFilters();
loadEpisodes();
selectEpisode(null, 'All Episodes');
loadSystemStatus();  // Load initial status

// Auto-refresh status every 30 seconds
setInterval(loadSystemStatus, 30000);


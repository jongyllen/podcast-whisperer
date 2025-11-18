// Modal utilities
export function showModal(title: string, content: string, type: 'default' | 'logs' = 'default') {
  const overlay = document.getElementById('modalOverlay');
  const modalTitle = document.getElementById('modalTitle');
  const modalBody = document.getElementById('modalBody');
  
  if (!overlay || !modalTitle || !modalBody) return;
  
  modalTitle.textContent = title;
  
  if (type === 'logs') {
    modalBody.innerHTML = `
      <div class="logs-viewer">
        <pre class="logs-content">${content}</pre>
      </div>
    `;
  } else {
    modalBody.innerHTML = `<p>${content}</p>`;
  }
  
  overlay.classList.add('show');
}

export function hideModal() {
  const overlay = document.getElementById('modalOverlay');
  if (overlay) {
    overlay.classList.remove('show');
  }
}

// Initialize modal close handlers
export function initModal() {
  const overlay = document.getElementById('modalOverlay');
  const closeBtn = document.getElementById('modalClose');
  const cancelBtn = document.getElementById('modalCancelBtn');
  
  if (!overlay) return;
  
  // Close on button click
  closeBtn?.addEventListener('click', hideModal);
  cancelBtn?.addEventListener('click', hideModal);
  
  // Close on overlay click
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) {
      hideModal();
    }
  });
  
  // Close on escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && overlay.classList.contains('show')) {
      hideModal();
    }
  });
}

// Progress Modal utilities
let progressEventSource: EventSource | null = null;

export function showProgressModal(episodeId: number) {
  const overlay = document.getElementById('progressModalOverlay');
  const logsContent = document.getElementById('progressLogsContent');
  const closeBtn = document.getElementById('progressModalClose');
  const minimizeBtn = document.getElementById('progressModalMinimize');
  const status = document.getElementById('progressStatus');
  
  if (!overlay || !logsContent) return;
  
  // If already showing, just reconnect
  if (progressEventSource) {
    progressEventSource.close();
  }
  
  overlay.classList.add('show');
  logsContent.innerHTML = '';
  if (closeBtn) closeBtn.style.display = 'none';
  if (minimizeBtn) minimizeBtn.style.display = 'block';
  if (status) status.textContent = 'Starting...';
  
  // Reset steps
  document.querySelectorAll('.progress-step').forEach(step => {
    step.classList.remove('active', 'completed');
    step.classList.add('pending');
  });
  
  // Mark upload as complete
  const uploadStep = document.querySelector('[data-step="upload"]');
  uploadStep?.classList.remove('pending');
  uploadStep?.classList.add('completed');
  
  // Setup logs toggle
  const logsToggle = document.getElementById('logsToggle');
  const progressLogs = document.getElementById('progressLogs');
  
  const toggleLogs = () => {
    if (progressLogs?.classList.contains('collapsed')) {
      progressLogs.classList.remove('collapsed');
      logsToggle?.classList.add('expanded');
      const toggleText = logsToggle?.querySelector('.logs-toggle-text');
      if (toggleText) toggleText.textContent = 'Hide Detailed Logs';
    } else {
      progressLogs?.classList.add('collapsed');
      logsToggle?.classList.remove('expanded');
      const toggleText = logsToggle?.querySelector('.logs-toggle-text');
      if (toggleText) toggleText.textContent = 'Show Detailed Logs';
    }
  };
  
  // Remove old listener and add new one
  const newLogsToggle = logsToggle?.cloneNode(true) as HTMLButtonElement;
  logsToggle?.parentNode?.replaceChild(newLogsToggle, logsToggle);
  newLogsToggle?.addEventListener('click', toggleLogs);
  
  // Connect to SSE stream
  progressEventSource = new EventSource(`http://localhost:8000/episodes/${episodeId}/logs/stream`);
  
  progressEventSource.onmessage = (event) => {
    const data = JSON.parse(event.data);
    
    if (data.type === 'log') {
      addProgressLog(data.level, data.message, logsContent);
      updateProgressStep(data.message);
    } else if (data.type === 'status') {
      if (status) status.textContent = `Status: ${data.status}`;
    } else if (data.type === 'done') {
      if (closeBtn) closeBtn.style.display = 'block';
      if (minimizeBtn) minimizeBtn.style.display = 'none';
      if (status) status.textContent = data.status === 'completed' ? '✅ Completed!' : '❌ Failed';
      progressEventSource?.close();
    }
  };
  
  progressEventSource.onerror = () => {
    addProgressLog('error', 'Connection lost. Refreshing...', logsContent);
    progressEventSource?.close();
  };
  
  // Close button handler (only remove event listener if it exists)
  const newCloseBtn = closeBtn?.cloneNode(true) as HTMLButtonElement;
  closeBtn?.parentNode?.replaceChild(newCloseBtn, closeBtn);
  newCloseBtn?.addEventListener('click', () => {
    hideProgressModal();
  });
  
  // Minimize button handler
  const newMinimizeBtn = minimizeBtn?.cloneNode(true) as HTMLButtonElement;
  minimizeBtn?.parentNode?.replaceChild(newMinimizeBtn, minimizeBtn);
  newMinimizeBtn?.addEventListener('click', () => {
    hideProgressModal();
    // Keep the stream alive but hide the modal
    showToast('Processing continues in background. Check the Jobs tab for status.', 'info', 'Running in Background');
  });
}

export function hideProgressModal() {
  const overlay = document.getElementById('progressModalOverlay');
  if (overlay) {
    overlay.classList.remove('show');
  }
  if (progressEventSource) {
    progressEventSource.close();
    progressEventSource = null;
  }
}

function addProgressLog(level: string, message: string, container: HTMLElement) {
  const entry = document.createElement('div');
  entry.className = `log-entry ${level.toLowerCase()}`;
  const time = new Date().toLocaleTimeString();
  entry.textContent = `[${time}] ${message}`;
  container.appendChild(entry);
  container.scrollTop = container.scrollHeight;
}

function updateProgressStep(message: string) {
  const lowerMsg = message.toLowerCase();
  
  // Transcription phase
  if (lowerMsg.includes('starting transcription') || lowerMsg.includes('loading') && lowerMsg.includes('whisper')) {
    setStepActive('transcribe', 'Loading model...');
  }
  
  if (lowerMsg.includes('transcription in progress') || lowerMsg.includes('progress:')) {
    // Extract segment count and elapsed time for better progress indication
    const segmentMatch = message.match(/(\d+)\/(\d+) segments/);
    const segmentOnlyMatch = message.match(/(\d+) segments/);
    const elapsedMatch = message.match(/Elapsed: ([\d:]+)/);
    const percentMatch = message.match(/(\d+)%/);
    
    if (segmentMatch && percentMatch && elapsedMatch) {
      // Has estimate and percentage
      setStepActive('transcribe', `${segmentMatch[1]}/${segmentMatch[2]} segments (${percentMatch[1]}%) · ${elapsedMatch[1]}`);
    } else if (segmentOnlyMatch && elapsedMatch) {
      // No estimate - show segment count and time
      setStepActive('transcribe', `${segmentOnlyMatch[1]} segments · ${elapsedMatch[1]} elapsed`);
    } else if (percentMatch) {
      // Just percentage
      setStepActive('transcribe', `Transcribing... ${percentMatch[1]}%`);
    } else {
      setStepActive('transcribe', 'Transcribing audio...');
    }
  }
  
  if (lowerMsg.includes('transcription complete')) {
    setStepCompleted('transcribe');
  }
  
  // Chunking phase
  if (lowerMsg.includes('chunking transcript')) {
    setStepActive('chunk', 'Splitting text...');
  }
  
  if (lowerMsg.includes('created') && lowerMsg.includes('chunks')) {
    setStepCompleted('chunk');
  }
  
  // Embedding phase
  if (lowerMsg.includes('generating embeddings')) {
    setStepActive('embed', 'Generating embeddings...');
  }
  
  if (lowerMsg.includes('embeddings generated')) {
    setStepCompleted('embed');
  }
  
  // Storing phase - add a new step dynamically if not exists
  if (lowerMsg.includes('storing chunks')) {
    // Check if store step exists, if not we're done with embed
    const storeStep = document.querySelector('[data-step="store"]');
    if (!storeStep) {
      setStepCompleted('embed');
    }
  }
  
  if (lowerMsg.includes('all') && lowerMsg.includes('chunks stored')) {
    setStepCompleted('embed');
  }
  
  if (lowerMsg.includes('processing complete')) {
    // Mark all as completed
    setStepCompleted('transcribe');
    setStepCompleted('chunk');
    setStepCompleted('embed');
  }
}

function setStepActive(stepName: string, customMessage?: string) {
  const step = document.querySelector(`[data-step="${stepName}"]`);
  if (step) {
    step.classList.remove('pending', 'completed');
    step.classList.add('active');
    
    // Update custom message if provided
    if (customMessage) {
      const messageEl = step.querySelector('.step-message');
      if (messageEl) messageEl.textContent = customMessage;
    }
    
    // Ensure spinner is shown
    const statusEl = step.querySelector('.step-status');
    if (statusEl && !statusEl.querySelector('.spinner')) {
      statusEl.innerHTML = '<div class="spinner"></div>';
    }
  }
}

function setStepCompleted(stepName: string) {
  const step = document.querySelector(`[data-step="${stepName}"]`);
  if (step) {
    step.classList.remove('pending', 'active');
    step.classList.add('completed');
    const statusEl = step.querySelector('.step-status');
    if (statusEl) statusEl.textContent = '✓';
  }
}

// Toast utilities
let toastCount = 0;

export function showToast(
  message: string, 
  type: 'success' | 'error' | 'info' | 'warning' = 'info',
  title?: string,
  duration: number = 3000
) {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  
  const toastId = `toast-${++toastCount}`;
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.id = toastId;
  
  const icons = {
    success: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path>
      <polyline points="22 4 12 14.01 9 11.01"></polyline>
    </svg>`,
    error: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <circle cx="12" cy="12" r="10"></circle>
      <line x1="15" y1="9" x2="9" y2="15"></line>
      <line x1="9" y1="9" x2="15" y2="15"></line>
    </svg>`,
    info: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <circle cx="12" cy="12" r="10"></circle>
      <line x1="12" y1="16" x2="12" y2="12"></line>
      <line x1="12" y1="8" x2="12.01" y2="8"></line>
    </svg>`,
    warning: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
      <line x1="12" y1="9" x2="12" y2="13"></line>
      <line x1="12" y1="17" x2="12.01" y2="17"></line>
    </svg>`,
  };
  
  toast.innerHTML = `
    ${icons[type]}
    <div class="toast-content">
      ${title ? `<div class="toast-title">${title}</div>` : ''}
      <div class="toast-message">${message}</div>
    </div>
    <button class="toast-close">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
        <line x1="18" y1="6" x2="6" y2="18"></line>
        <line x1="6" y1="6" x2="18" y2="18"></line>
      </svg>
    </button>
  `;
  
  const closeBtn = toast.querySelector('.toast-close');
  closeBtn?.addEventListener('click', () => {
    toast.style.animation = 'fadeOut 0.3s ease forwards';
    setTimeout(() => toast.remove(), 300);
  });
  
  container.appendChild(toast);
  
  // Auto remove after duration
  setTimeout(() => {
    if (document.getElementById(toastId)) {
      toast.style.animation = 'fadeOut 0.3s ease forwards';
      setTimeout(() => toast.remove(), 300);
    }
  }, duration);
}


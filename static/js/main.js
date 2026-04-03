// SKAGEN Interactive Features
class SkagenApp {
    constructor() {
        this.init();
        this.productivityTimer = null;
        this.currentTask = null;
    }

    init() {
        this.setupButtons();
        this.setupTaskControls();
        this.setupProductivityTracker();
        this.setupDarkMode();
        this.animateElements();
    }

    setupButtons() {
        // Button loading states
        document.querySelectorAll('.btn-skagen').forEach(btn => {
            btn.addEventListener('click', function() {
                if (!this.classList.contains('loading')) {
                    this.classList.add('loading');
                    const span = this.querySelector('span');
                    const originalText = span.textContent;
                    span.textContent = 'Loading...';
                    
                    setTimeout(() => {
                        this.classList.remove('loading');
                        span.textContent = originalText;
                    }, 2000);
                }
            });
        });
    }

    setupTaskControls() {
        // Start Task
        document.querySelectorAll('[data-action="start-task"]').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const taskData = {
                    title: e.target.dataset.title || 'New Task',
                    description: e.target.dataset.description || ''
                };
                
                fetch('/api/task/start', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(taskData)
                })
                .then(res => res.json())
                .then(data => {
                    this.showNotification('Task Started!', 'success');
                    this.currentTask = data.task_id;
                    this.updateTaskUI(data.task_id);
                });
            });
        });

        // Stop Task
        document.querySelectorAll('[data-action="stop-task"]').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const taskId = e.target.dataset.taskId;
                fetch(`/api/task/stop/${taskId}`, { method: 'POST' })
                .then(() => {
                    this.showNotification('Task Completed!', 'success');
                    this.updateTaskUI(null);
                });
            });
        });
    }

    setupProductivityTracker() {
        // Real-time productivity circle animation
        const productivityCircle = document.querySelector('.productivity-circle');
        if (productivityCircle) {
            let progress = 0;
            const updateProgress = () => {
                progress = (progress + 1) % 100;
                const angle = (progress / 100) * 360;
                productivityCircle.style.background = 
                    `conic-gradient(#fff32f 0deg ${angle}deg, #2e3191 ${angle}deg 360deg)`;
                productivityCircle.innerHTML = `<div style="position:relative;z-index:2;">${progress}%</div>`;
            };
            
            setInterval(updateProgress, 2000);
        }
    }

    setupDarkMode() {
        const toggle = document.createElement('div');
        toggle.className = 'dark-mode-toggle';
        toggle.innerHTML = '🌙';
        toggle.title = 'Toggle Dark Mode';
        document.body.appendChild(toggle);

        toggle.addEventListener('click', () => {
            document.body.classList.toggle('dark-mode');
            toggle.innerHTML = document.body.classList.contains('dark-mode') ? '☀️' : '🌙';
        });
    }

    updateTaskUI(taskId) {
        if (taskId) {
            document.querySelector('.current-task-status').textContent = 'Active';
            document.querySelector('.current-task-status').className = 'badge badge-active';
        } else {
            document.querySelector('.current-task-status').textContent = 'No Active Task';
            document.querySelector('.current-task-status').className = 'badge badge-secondary';
        }
    }

    showNotification(message, type = 'info') {
        const notification = document.createElement('div');
        notification.className = `alert alert-${type === 'success' ? 'success' : 'info'} 
                                 alert-dismissible fade show position-fixed`;
        notification.style.cssText = 'top: 80px; right: 20px; z-index: 9999; max-width: 300px;';
        notification.innerHTML = `
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        `;
        document.body.appendChild(notification);
        
        setTimeout(() => {
            notification.remove();
        }, 4000);
    }

    animateElements() {
        // Enhanced scroll animations
        window.addEventListener('scroll', () => {
            document.querySelectorAll('.task-card').forEach((card, index) => {
                const rect = card.getBoundingClientRect();
                if (rect.top < window.innerHeight && rect.bottom > 0) {
                    card.style.animationDelay = `${index * 0.1}s`;
                    card.classList.add('animate__animated', 'animate__fadeInUp');
                }
            });
        });
    }
}

// Initialize SKAGEN App
document.addEventListener('DOMContentLoaded', () => {
    new SkagenApp();
});

// Auto-save functionality
document.addEventListener('input', debounce((e) => {
    if (e.target.classList.contains('auto-save')) {
        // Simulate auto-save
        e.target.style.background = 'rgba(76, 175, 80, 0.1)';
        setTimeout(() => {
            e.target.style.background = '';
        }, 1000);
    }
}, 1000));

function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}
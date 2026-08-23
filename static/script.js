// SCHOOL MANAGEMENT SYSTEM - SMART DASHBOARD VERSION (Django)
// With Sidebar Navigation

let currentUser = null;
let currentModule = 'overview';
const offlineSyncQueueKey = 'josetech_offline_sync_queue';

function getOfflineQueue() {
    try {
        const queueJson = localStorage.getItem(offlineSyncQueueKey) || '[]';
        return JSON.parse(queueJson);
    } catch (err) {
        console.warn('Unable to read offline queue', err);
        return [];
    }
}

function setOfflineQueue(queue) {
    localStorage.setItem(offlineSyncQueueKey, JSON.stringify(queue));
}

function headersToObject(headers) {
    const result = {};
    if (!headers) return result;
    if (headers instanceof Headers) {
        headers.forEach((value, key) => result[key.toLowerCase()] = value);
    } else if (typeof headers === 'object') {
        Object.entries(headers).forEach(([key, value]) => {
            if (typeof value !== 'undefined') result[key.toLowerCase()] = value;
        });
    }
    return result;
}

function serializeBody(body) {
    if (!body) return null;
    if (body instanceof FormData) {
        return {
            type: 'formdata',
            entries: Array.from(body.entries()).map(([key, value]) => [key, value])
        };
    }
    if (body instanceof URLSearchParams) {
        return {
            type: 'urlencoded',
            value: body.toString()
        };
    }
    if (typeof body === 'string') {
        return {
            type: 'text',
            value: body
        };
    }
    try {
        return {
            type: 'json',
            value: JSON.parse(body)
        };
    } catch (err) {
        return {
            type: 'text',
            value: String(body)
        };
    }
}

function deserializeBody(serialized) {
    if (!serialized) return null;
    switch (serialized.type) {
        case 'formdata': {
            const fd = new FormData();
            serialized.entries.forEach(([key, value]) => fd.append(key, value));
            return fd;
        }
        case 'urlencoded':
            return serialized.value;
        case 'json':
            return JSON.stringify(serialized.value);
        case 'text':
        default:
            return serialized.value;
    }
}

function queueOfflineRequest(requestEntry) {
    const queue = getOfflineQueue();
    const queuedEntry = {
        id: Date.now() + '-' + Math.random().toString(36).slice(2),
        url: requestEntry.url,
        method: requestEntry.method || 'POST',
        headers: headersToObject(requestEntry.headers),
        body: requestEntry.body || null,
        queuedAt: new Date().toISOString()
    };
    queue.push(queuedEntry);
    setOfflineQueue(queue);
    if (navigator.serviceWorker && navigator.serviceWorker.ready) {
        navigator.serviceWorker.ready.then(registration => {
            if ('sync' in registration) registration.sync.register('offline-sync').catch(() => {});
        });
    }
    updateOfflineBanner();
    console.log('Queued offline request', queuedEntry);
    return queuedEntry;
}

function removeOfflineQueueItem(id) {
    const queue = getOfflineQueue().filter(item => item.id !== id);
    setOfflineQueue(queue);
    updateOfflineBanner();
}

function buildRequestOptions(entry) {
    const headers = {...entry.headers};
    if (entry.body && entry.body.type === 'formdata') {
        delete headers['content-type'];
    }
    if (getCookie('csrftoken')) {
        headers['x-csrftoken'] = getCookie('csrftoken');
    }
    const body = deserializeBody(entry.body);
    return {
        method: entry.method,
        headers,
        body: ['GET', 'HEAD'].includes(entry.method.toUpperCase()) ? null : body,
        credentials: 'same-origin'
    };
}

async function processOfflineQueue() {
    if (!navigator.onLine) {
        return;
    }
    const queue = getOfflineQueue();
    if (!queue.length) {
        updateOfflineBanner();
        return;
    }

    for (const entry of [...queue]) {
        try {
            const options = buildRequestOptions(entry);
            const response = await fetch(entry.url, options);
            if (!response.ok) {
                console.warn('Offline queued request failed; will retry later', response.status, entry.url);
                continue;
            }
            removeOfflineQueueItem(entry.id);
            console.log('Offline queued request synced', entry.url);
        } catch (err) {
            console.error('Error syncing offline queued request', err, entry.url);
            break;
        }
    }
    updateOfflineBanner();
}

function getOfflineStatusText() {
    const queue = getOfflineQueue();
    if (!navigator.onLine) {
        return queue.length
            ? `Offline — ${queue.length} operation(s) queued. They will sync when connectivity returns.`
            : 'Offline mode: network unavailable. Your changes will sync automatically when back online.';
    }
    return queue.length
        ? `Online — ${queue.length} queued operation(s) will sync now.`
        : '';
}

function updateOfflineBanner() {
    const banner = document.getElementById('offline-sync-banner');
    if (!banner) return;
    const text = getOfflineStatusText();
    if (!text) {
        banner.style.display = 'none';
        return;
    }
    banner.textContent = text;
    banner.style.background = navigator.onLine ? 'rgba(16, 185, 129, 0.95)' : 'rgba(220, 38, 38, 0.95)';
    banner.style.display = 'block';
}

function showOfflineBanner(message, isWarning = false) {
    const banner = document.getElementById('offline-sync-banner');
    if (!banner) return;
    banner.textContent = message;
    banner.style.background = isWarning ? 'rgba(30, 64, 175, 0.95)' : 'rgba(16, 185, 129, 0.95)';
    banner.style.display = 'block';
    setTimeout(() => {
        updateOfflineBanner();
    }, 5000);
}

function attachOfflineSyncForms() {
    document.querySelectorAll('form[data-offline-sync]').forEach(form => {
        if (form.dataset.offlineSyncAttached) return;
        if (form.querySelector('input[type="file"], textarea[type="file"], input[type="file"]')) {
            return;
        }
        form.dataset.offlineSyncAttached = 'true';

        form.addEventListener('submit', function(event) {
            if (navigator.onLine) return;
            event.preventDefault();
            event.stopImmediatePropagation();

            const formData = new FormData(form);
            queueOfflineRequest({
                url: form.action || window.location.href,
                method: (form.method || 'POST').toUpperCase(),
                headers: {'x-csrftoken': getCookie('csrftoken')},
                body: serializeBody(formData)
            });

            const statusElement = form.querySelector('.status-message, #statusMessage, #modal-message');
            if (statusElement) {
                statusElement.textContent = 'Saved locally while offline. It will sync automatically when internet connectivity returns.';
            }
            showOfflineBanner('Offline mode: request queued successfully.', true);
        }, true);
    });
}

function offlineAwareFetch(url, options = {}) {
    const method = (options.method || 'GET').toUpperCase();
    if (!navigator.onLine && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
        const requestEntry = {
            url,
            method,
            headers: headersToObject(options.headers),
            body: serializeBody(options.body)
        };
        queueOfflineRequest(requestEntry);
        return Promise.resolve({ ok: true, offlineQueued: true });
    }
    return fetch(url, options);
}

function getRoleDisplay(role) {
    const roles = {
        'site_admin': 'Site Administrator',
        'school_admin': 'School Administrator',
        'teacher': 'Teacher',
        'student': 'Student',
        'hod_academics': 'HOD - Academics',
        'hod_sports': 'HOD - Sports',
        'hod_counselling': 'HOD - Counselling',
        'accounts_clerk': 'Accounts Clerk'
    };
    return roles[role] || role;
}

function getRoleIcon(role) {
    const icons = {
        'site_admin': 'fa-crown',
        'school_admin': 'fa-building',
        'teacher': 'fa-chalkboard-user',
        'student': 'fa-graduation-cap',
        'hod_academics': 'fa-book',
        'hod_sports': 'fa-futbol',
        'hod_counselling': 'fa-heart',
        'accounts_clerk': 'fa-coins'
    };
    return icons[role] || 'fa-user';
}

// Dashboard handler
if (document.getElementById('sidebarMenu')) {
    // Initialize currentUser from sessionStorage or server-injected window.currentUser
    try {
        const stored = sessionStorage.getItem('currentUser');
        if (stored) {
            currentUser = JSON.parse(stored);
        }
    } catch (e) {
        currentUser = null;
    }

    if (!currentUser) {
        if (typeof window !== 'undefined' && window.currentUser) {
            currentUser = window.currentUser;
        } else {
            // No user context available — redirect to login
            window.location.href = '/';
        }
    }

    // Keep the sidebar choice consistent while navigating between pages.
    restoreSidebarState();

    // Only setup dashboard if we're on the dashboard page (not on specific pages like system settings)
    if (window.location.pathname === '/admins/' || window.location.pathname === '/admins') {
        setupDashboard();
        loadModule('overview');
    } else {
        // For other pages, just setup the sidebar menu without dashboard functionality
        setupSidebarMenu();
        setupSidebarToggle();
    }
}

// Don't call setupSidebarToggle() unconditionally - it's now called conditionally above

function restoreSidebarState() {
    const sidebar = document.querySelector('.sidebar');
    const mainContent = document.querySelector('.main-content');
    const sidebarToggleBtn = document.getElementById('sidebarToggle');
    if (!sidebar || !mainContent) return;

    const isMobile = window.innerWidth <= 992;
    const storedState = localStorage.getItem('schoolSidebarCollapsed');
    const isCollapsed = storedState === 'true' || (isMobile && storedState === null);
    applySidebarState(isCollapsed, sidebar, mainContent, sidebarToggleBtn);
}

function applySidebarState(isCollapsed, sidebar, mainContent, sidebarToggleBtn) {
    const isMobile = window.innerWidth <= 992;
    sidebar.classList.toggle('collapsed', isCollapsed);
    sidebar.classList.toggle('mobile-open', isMobile && !isCollapsed);
    mainContent.classList.toggle('collapsed', isCollapsed);
    document.body.classList.toggle('sidebar-collapsed', isCollapsed);
    if (sidebarToggleBtn) {
        sidebarToggleBtn.setAttribute('aria-expanded', String(!isCollapsed));
    }
}

function setupDashboard() {
    // Setup sidebar menu based on role
    setupSidebarMenu();
    setupSidebarToggle();
    // Attach expand animation handlers for dashboard quick-cards
    attachExpandableLinks();
}

function setupSidebarToggle() {
    const sidebarToggleBtn = document.getElementById('sidebarToggle');
    const sidebar = document.querySelector('.sidebar');
    const mainContent = document.querySelector('.main-content');

    if (!sidebarToggleBtn || !sidebar || !mainContent) {
        return;
    }

    sidebarToggleBtn.addEventListener('click', () => {
        const isCollapsed = !sidebar.classList.contains('collapsed');
        localStorage.setItem('schoolSidebarCollapsed', String(isCollapsed));
        applySidebarState(isCollapsed, sidebar, mainContent, sidebarToggleBtn);
    });

    // Close sidebar when clicking outside on mobile
    document.addEventListener('click', (e) => {
        if (window.innerWidth <= 768 && !sidebar.classList.contains('collapsed')) {
            if (!sidebar.contains(e.target) && !sidebarToggleBtn.contains(e.target)) {
                localStorage.setItem('schoolSidebarCollapsed', 'true');
                applySidebarState(true, sidebar, mainContent, sidebarToggleBtn);
            }
        }
    });

    // Handle window resize - keep sidebar visible on desktop, hidden on mobile
    window.addEventListener('resize', () => {
        if (window.innerWidth > 768) {
            // On desktop, sidebar can be toggled, keep current state
        } else {
            // On mobile, hide sidebar by default
            if (!localStorage.getItem('schoolSidebarCollapsed')) {
                applySidebarState(true, sidebar, mainContent, sidebarToggleBtn);
            }
        }
    });
}

function setupSidebarMenu() {
    const menuContainer = document.getElementById('sidebarMenu');
    let menuItems = [];
    
    // Common menu items for all users
    const commonMenus = [
        { id: 'overview', icon: 'fa-chart-line', label: 'Dashboard Overview' }
    ];
    
    // Role-specific menus
    const roleMenus = {
        site_admin: [
            { id: 'users', icon: 'fa-users', label: 'User Management', url: '/admins/users/' },
            { id: 'create_user', icon: 'fa-user-plus', label: 'Create Account', url: '/admins/users/register-select/' },
            { id: 'settings', icon: 'fa-cog', label: 'System Settings', url: '/admins/system-settings/' },
            { id: 'fees', icon: 'fa-money-bill', label: 'Fee Management', url: '/admins/fee-management/' },
            { id: 'sms_management', icon: 'fa-sms', label: 'SMS Management', url: '/superadmin/sms-hub/' },
            { id: 'requirements', icon: 'fa-clipboard-list', label: 'Requirements', url: '/admins/requirements/' }
        ],
        school_admin: [
            { id: 'users', icon: 'fa-users', label: 'User Management', url: '/admins/users/' },
            { id: 'create_user', icon: 'fa-user-plus', label: 'Create Account', url: '/admins/users/register-select/' },
            { id: 'settings', icon: 'fa-cog', label: 'System Settings', url: '/admins/system-settings/' },
            { id: 'fees', icon: 'fa-money-bill', label: 'Fee Management', url: '/admins/fee-management/' },
            { id: 'sms_management', icon: 'fa-sms', label: 'SMS Management', url: '/admins/sms-hub/' },
            { id: 'requirements', icon: 'fa-clipboard-list', label: 'Requirements', url: '/admins/requirements/' },
            { id: 'subscription', icon: 'fa-file-invoice-dollar', label: 'Subscription', url: '/admins/subscription/' }
        ],
        teacher: [
            { id: 'classes', icon: 'fa-chalkboard', label: 'My Classes' },
            { id: 'grades', icon: 'fa-star', label: 'Gradebook' },
            { id: 'assignments', icon: 'fa-tasks', label: 'Assignments' }
        ],
        student: [
            { id: 'bills', icon: 'fa-file-invoice', label: 'My Invoices' },
            { id: 'payment_record', icon: 'fa-money-bill-wave', label: 'Payment History' },
            { id: 'account', icon: 'fa-user-circle', label: 'My Account' }
        ],
        hod_academics: [
            { id: 'careers', icon: 'fa-briefcase', label: 'Careers', url: '/hod/careers/' },
            { id: 'curriculum', icon: 'fa-book', label: 'Curriculum' },
            { id: 'teachers', icon: 'fa-chalkboard-user', label: 'Teacher Reports' },
            { id: 'approvals', icon: 'fa-check-double', label: 'Pending Approvals' }
        ],
        hod_sports: [
            { id: 'games', icon: 'fa-futbol', label: 'Games', url: '/hod/games/' },
            { id: 'events', icon: 'fa-calendar', label: 'Events' },
            { id: 'teams', icon: 'fa-users', label: 'Teams' },
            { id: 'inventory', icon: 'fa-tshirt', label: 'Equipment' }
        ],
        hod_counselling: [
            { id: 'guidance', icon: 'fa-heart', label: 'Guidance', url: '/hod/guidance/' },
            { id: 'appointments', icon: 'fa-calendar-check', label: 'Appointments' },
            { id: 'cases', icon: 'fa-notes-medical', label: 'Student Cases' },
            { id: 'resources', icon: 'fa-book-medical', label: 'Resources' }
        ],
        accounts_clerk: [
            { id: 'accounts_dashboard', icon: 'fa-coins', label: 'Dashboard', url: '/accounts/' },
            { id: 'student_balances', icon: 'fa-users', label: 'Student Balances', url: '/accounts/student-balances/' },
            { id: 'invoices', icon: 'fa-file-invoice', label: 'Invoices', url: '/accounts/invoices/' },
            { id: 'create_invoice', icon: 'fa-plus-circle', label: 'Create Invoice', url: '/accounts/create-invoice/' },
            { id: 'record_payment', icon: 'fa-coins', label: 'Record Payment', url: '/accounts/record-payment/' },
            { id: 'payment_history', icon: 'fa-history', label: 'Payment History', url: '/accounts/payment-history/' },
            { id: 'record_expense', icon: 'fa-receipt', label: 'Record Expense', url: '/accounts/record-expense/' },
            { id: 'expenses', icon: 'fa-receipt', label: 'Expenses', url: '/accounts/expenses/' },
            { id: 'reports', icon: 'fa-chart-bar', label: 'Financial Reports', url: '/accounts/financial-report/' }
        ]
    };
    
    // Build menu
    commonMenus.forEach(menu => menuItems.push(menu));
    
    if (roleMenus[currentUser.role]) {
        menuItems = [...menuItems, ...roleMenus[currentUser.role]];
    }
    
    // Render menu
    menuContainer.innerHTML = menuItems.map(item => `
        <div class="menu-item" data-module="${item.id}" ${item.url ? `data-url="${item.url}"` : ''}>
            <i class="fas ${item.icon}"></i>
            <span>${item.label}</span>
        </div>
    `).join('');
    
    // Add click handlers
    document.querySelectorAll('.menu-item').forEach(item => {
        item.addEventListener('click', () => {
            // Check if this menu item has a direct URL
            const url = item.dataset.url;
            if (url) {
                // Navigate directly to the URL
                window.location.href = url;
            } else {
                // Load module dynamically
                document.querySelectorAll('.menu-item').forEach(m => m.classList.remove('active'));
                item.classList.add('active');
                const module = item.dataset.module;
                loadModule(module);
            }
        });
    });
    
    // Set active menu item based on current URL
    const currentPath = window.location.pathname;
    document.querySelectorAll('.menu-item').forEach(item => {
        const url = item.dataset.url;
        if (url && currentPath.startsWith(url.replace(/\/$/, ''))) {
            document.querySelectorAll('.menu-item').forEach(m => m.classList.remove('active'));
            item.classList.add('active');
        }
    });
    
    // If no match found, set first item as active (for dashboard)
    const hasActive = menuContainer.querySelector('.menu-item.active');
    if (!hasActive) {
        const firstMenuItem = menuContainer.querySelector('.menu-item');
        if (firstMenuItem) {
            firstMenuItem.classList.add('active');
        }
    }
}

function loadModule(module) {
    currentModule = module;
    const content = document.getElementById('dynamicContent');
    
    switch(module) {
        case 'overview':
            content.innerHTML = renderOverview();
            if (currentUser.role === 'site_admin' || currentUser.role === 'school_admin') {
                loadAdminNotifications();
                attachClearActivityButton();
            }
            break;
        case 'users':
            window.location.href = '/admins/users/';
            break;
        case 'create_user':
            window.location.href = '/admins/users/register-select/';
            break;
        case 'settings':
            content.innerHTML = renderSettings();
            break;
        case 'classes':
            content.innerHTML = renderTeacherClasses();
            break;
        case 'courses':
            content.innerHTML = renderStudentCourses();
            break;
        case 'grades':
            content.innerHTML = renderGrades();
            break;
        case 'bills':
            content.innerHTML = renderStudentBills();
            break;
        case 'payment_record':
            content.innerHTML = renderStudentPaymentHistory();
            break;
        case 'account':
            content.innerHTML = renderStudentAccount();
            break;
        case 'invoices':
            window.location.href = '/accounts/invoices/';
            break;
        case 'fee-collection':
            window.location.href = '/accounts/';
            break;
        case 'expenses':
            window.location.href = '/accounts/expenses/';
            break;
        case 'financial-reports':
            window.location.href = '/accounts/financial-report/';
            break;
        case 'fees':
            window.location.href = '/admins/fee-management/';
            break;
        default:
            content.innerHTML = `<div class="card"><h3>Module: ${module}</h3><p>Content coming soon...</p></div>`;
    }
}

function renderOverview() {
    // Role-specific overview
    if (currentUser.role === 'student') {
        return renderStudentOverview();
    } else {
        return renderAdminOverview();
    }
}

function renderStudentOverview() {
    let html = `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-graduation-cap"></i> My Account Summary</h3>
            </div>
            <div class="student-info-grid" style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 20px; margin-top: 20px;">
                <div class="info-box" style="padding: 20px; background: #f8f9fa; border-radius: 8px; border-left: 4px solid #667eea;">
                    <div style="font-size: 12px; color: #666; margin-bottom: 8px;">REGISTERED NAME</div>
                    <div style="font-size: 18px; font-weight: 600; color: #333;">${currentUser.fullName}</div>
                </div>
                <div class="info-box" style="padding: 20px; background: #f8f9fa; border-radius: 8px; border-left: 4px solid #667eea;">
                    <div style="font-size: 12px; color: #666; margin-bottom: 8px;">USERNAME</div>
                    <div style="font-size: 18px; font-weight: 600; color: #333;">${currentUser.username}</div>
                </div>
                <div class="info-box" style="padding: 20px; background: #f8f9fa; border-radius: 8px; border-left: 4px solid #667eea;">
                    <div style="font-size: 12px; color: #666; margin-bottom: 8px;">USER ROLE</div>
                    <div style="font-size: 18px; font-weight: 600; color: #333;">${getRoleDisplay(currentUser.role)}</div>
                </div>
            </div>
        </div>
        <div class="card" style="margin-top: 20px;">
            <div class="card-header">
                <h3><i class="fas fa-file-invoice"></i> Financial Summary</h3>
            </div>
            <div id="studentFinancialSummary" style="margin-top: 20px;">
                <p><i class="fas fa-spinner fa-spin"></i> Loading financial information...</p>
            </div>
        </div>
    `;
    
    // Load financial data asynchronously
    setTimeout(() => {
        loadStudentFinancialSummary();
    }, 100);
    
    return html;
}

function loadStudentFinancialSummary() {
    // Fetch student balance and invoices
    fetch('/api/student-financial-summary/', {
        method: 'GET',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken')
        }
    })
    .then(response => response.json())
    .then(data => {
        const container = document.getElementById('studentFinancialSummary');
        if (data.status === 'success') {
            const invoices = data.invoices || [];
            const balance = data.balance || {};
            
            let html = `
                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 20px; margin-bottom: 20px;">
                    <div class="stat-card" style="background: ${balance.amount_due > 0 ? '#ffe8e8' : '#e8f5e9'}; border-left: 4px solid ${balance.amount_due > 0 ? '#f44336' : '#4caf50'};">
                        <div style="font-size: 12px; color: #666; margin-bottom: 10px;">AMOUNT DUE</div>
                        <div style="font-size: 28px; font-weight: 700; color: ${balance.amount_due > 0 ? '#d32f2f' : '#388e3c'};">Ksh ${Number(balance.amount_due || 0).toLocaleString()}</div>
                        <div style="font-size: 11px; color: #999; margin-top: 8px;">Status: <strong>${balance.status || 'N/A'}</strong></div>
                    </div>
                    <div class="stat-card" style="background: #e3f2fd; border-left: 4px solid #2196f3;">
                        <div style="font-size: 12px; color: #666; margin-bottom: 10px;">TOTAL PAID</div>
                        <div style="font-size: 28px; font-weight: 700; color: #1976d2;">Ksh ${Number(balance.total_paid || 0).toLocaleString()}</div>
                        <div style="font-size: 11px; color: #999; margin-top: 8px;">Lifetime payments</div>
                    </div>
                    <div class="stat-card" style="background: #fff3e0; border-left: 4px solid #ff9800;">
                        <div style="font-size: 12px; color: #666; margin-bottom: 10px;">INVOICES</div>
                        <div style="font-size: 28px; font-weight: 700; color: #f57c00;">${invoices.length}</div>
                        <div style="font-size: 11px; color: #999; margin-top: 8px;">Invoices sent to you</div>
                    </div>
                </div>
            `;
            
            // Add invoices table if any exist
            if (invoices.length > 0) {
                html += `
                    <div style="margin-top: 30px;">
                        <h4 style="margin-bottom: 15px; color: #333;"><i class="fas fa-list"></i> Your Invoices</h4>
                        <div style="overflow-x: auto;">
                            <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                                <thead>
                                    <tr style="background: #f5f5f5; border-bottom: 2px solid #ddd;">
                                        <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Invoice #</th>
                                        <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Due Date</th>
                                        <th style="padding: 12px; text-align: right; color: #666; font-weight: 600;">Amount</th>
                                        <th style="padding: 12px; text-align: right; color: #666; font-weight: 600;">Paid</th>
                                        <th style="padding: 12px; text-align: center; color: #666; font-weight: 600;">Status</th>
                                    </tr>
                                </thead>
                                <tbody>
                `;
                
                invoices.forEach(invoice => {
                    const statusColor = {
                        'draft': '#666',
                        'sent': '#2196f3',
                        'viewed': '#ff9800',
                        'partial': '#ff9800',
                        'paid': '#4caf50',
                        'overdue': '#f44336'
                    }[invoice.status] || '#666';
                    
                    html += `
                        <tr style="border-bottom: 1px solid #eee;">
                            <td style="padding: 12px; color: #333;"><strong>${invoice.invoice_number}</strong></td>
                            <td style="padding: 12px; color: #666;">${invoice.due_date || 'N/A'}</td>
                            <td style="padding: 12px; text-align: right; color: #333;">Ksh ${Number(invoice.total_amount).toLocaleString()}</td>
                            <td style="padding: 12px; text-align: right; color: #333;">Ksh ${Number(invoice.amount_paid).toLocaleString()}</td>
                            <td style="padding: 12px; text-align: center;">
                                <span style="display: inline-block; background: ${statusColor}20; color: ${statusColor}; padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: 600; text-transform: uppercase;">
                                    ${invoice.status}
                                </span>
                            </td>
                        </tr>
                    `;
                });
                
                html += `
                                </tbody>
                            </table>
                        </div>
                    </div>
                `;
            } else {
                html += `<div style="text-align: center; padding: 30px; color: #999;"><i class="fas fa-inbox"></i> No invoices yet</div>`;
            }
            
            container.innerHTML = html;
        } else {
            container.innerHTML = `<div style="color: #f44336;"><i class="fas fa-exclamation-circle"></i> Unable to load financial information</div>`;
        }
    })
    .catch(error => {
        console.error('Error:', error);
        const container = document.getElementById('studentFinancialSummary');
        container.innerHTML = `<div style="color: #f44336;"><i class="fas fa-exclamation-circle"></i> Error loading data</div>`;
    });
}

function renderAdminOverview() {
    const counts = window.dashboardCounts || { totalUsers: 0, teachers: 0, students: 0, admins: 0 };
    return `
        <div class="stats-grid">
            <div class="stat-card colorful users">
                <div class="stat-icon"><i class="fas fa-users"></i></div>
                <h3>Total Users</h3>
                <div class="stat-number">${counts.totalUsers}</div>
            </div>
            <div class="stat-card colorful teachers">
                <div class="stat-icon"><i class="fas fa-chalkboard-user"></i></div>
                <h3>Teachers</h3>
                <div class="stat-number">${counts.teachers}</div>
            </div>
            <div class="stat-card colorful students">
                <div class="stat-icon"><i class="fas fa-graduation-cap"></i></div>
                <h3>Students</h3>
                <div class="stat-number">${counts.students}</div>
            </div>
            <div class="stat-card colorful admins">
                <div class="stat-icon"><i class="fas fa-user-shield"></i></div>
                <h3>Admins</h3>
                <div class="stat-number">${counts.admins}</div>
            </div>
        </div>

        <!-- Create user quick-cards included on admin overview (shown first) -->
        <div style="margin-bottom: 20px;">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
                <h3 style="margin:0;color:#2c3e50;">Create Accounts</h3>
                <div style="color:#6c7a89;font-size:14px;">Quick access to registration forms</div>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;">
                <a href="/admins/users/register-select/?focus=student" class="selection-card card-student">
                    <div class="selection-icon"><i class="fas fa-graduation-cap"></i></div>
                    <div style="font-weight:700;margin-bottom:6px;">Register Student</div>
                    <div style="color:#5e6b7a;font-size:13px;">Admission, parent and class details</div>
                </a>
                <a href="/admins/users/register-select/?focus=teacher" class="selection-card card-teacher">
                    <div class="selection-icon"><i class="fas fa-chalkboard-teacher"></i></div>
                    <div style="font-weight:700;margin-bottom:6px;">Register Teacher</div>
                    <div style="color:#5e6b7a;font-size:13px;">Department and teaching profile</div>
                </a>
                <a href="/admins/users/register-select/?focus=accounts_clerk" class="selection-card card-accounts">
                    <div class="selection-icon"><i class="fas fa-coins"></i></div>
                    <div style="font-weight:700;margin-bottom:6px;">Register Accounts Clerk</div>
                    <div style="color:#5e6b7a;font-size:13px;">Billing and finance access</div>
                </a>
                <a href="/admins/users/register-select/?focus=hod" class="selection-card card-hod">
                    <div class="selection-icon"><i class="fas fa-user-tie"></i></div>
                    <div style="font-weight:700;margin-bottom:6px;">Register HOD</div>
                    <div style="color:#5e6b7a;font-size:13px;">Academics, Sports or Counselling</div>
                </a>
            </div>
        </div>

        <div style="margin-bottom: 24px;">
            <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 16px;">
                <div>
                    <h3 style="margin: 0; font-size: 20px; color: #2c3e50;">Attendance Management</h3>
                    <p style="margin: 6px 0 0 0; color: #6c7a89;">Track and manage student attendance across all classes.</p>
                </div>
            </div>
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px;">
                <a href="/admins/attendance/" class="selection-card card-student">
                    <div class="selection-icon"><i class="fas fa-clipboard-user"></i></div>
                    <div style="font-weight:700;margin-bottom:6px;">View Attendance</div>
                    <div style="color:#5e6b7a;font-size:13px;">Review submitted attendance by class teachers</div>
                </a>
                <a href="/admins/attendance-settings/" class="selection-card card-teacher">
                    <div class="selection-icon"><i class="fas fa-cogs"></i></div>
                    <div style="font-weight:700;margin-bottom:6px;">Attendance Settings</div>
                    <div style="color:#5e6b7a;font-size:13px;">Configure attendance frequency and submission requirements</div>
                </a>
            </div>
        </div>

        <div style="margin-bottom: 24px;">
            <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 16px;">
                <div>
                    <h3 style="margin: 0; font-size: 20px; color: #2c3e50;">Registration Form Requirements</h3>
                    <p style="margin: 6px 0 0 0; color: #6c7a89;">Download the correct form or template for each account type before you register users.</p>
                </div>
            </div>
            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px;">
                <a href="/static/forms/student_registration_form.html" class="permission-card" style="min-height: 190px;">
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 10px; color: #1b3f72;">Student Form</div>
                    <div style="color: #5f6f8a; font-size: 14px; line-height: 1.7; margin-bottom: 18px;">Printable student registration form with guardian, class, and admission details.</div>
                    <button type="button" class="btn-small primary">Download Form</button>
                </a>
                <a href="/static/forms/teacher_registration_form.html" class="permission-card" style="min-height: 190px;">
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 10px; color: #8a5f12;">Teacher Form</div>
                    <div style="color: #5f6f8a; font-size: 14px; line-height: 1.7; margin-bottom: 18px;">Download the teacher registration form for department and subject assignments.</div>
                    <button type="button" class="btn-small warning">Download Form</button>
                </a>
                <a href="/static/forms/accounts_clerk_form.html" class="permission-card" style="min-height: 190px;">
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 10px; color: #276644;">Accounts Clerk Form</div>
                    <div style="color: #5f6f8a; font-size: 14px; line-height: 1.7; margin-bottom: 18px;">Printable form for onboarding finance and billing administrators.</div>
                    <button type="button" class="btn-small success">Download Form</button>
                </a>
                <a href="/static/forms/hod_registration_form.html" class="permission-card" style="min-height: 190px;">
                    <div style="font-size: 18px; font-weight: 700; margin-bottom: 10px; color: #4c2c86;">HOD Form</div>
                    <div style="color: #5f6f8a; font-size: 14px; line-height: 1.7; margin-bottom: 18px;">Download the HOD intake form for academics, sports, or counselling roles.</div>
                    <button type="button" class="btn-small secondary">Download Form</button>
                </a>
            </div>
        </div>

        <div class="content-grid">
            <div class="card">
                <div class="card-header" style="display:flex; align-items:center; justify-content:space-between; gap:12px;">
                    <h3><i class="fas fa-bell"></i> Recent Activity</h3>
                    <button id="clearRecentActivityBtn" class="btn-small secondary" type="button" style="font-size:13px; padding:8px 12px;">Clear</button>
                </div>
                <div id="adminRecentActivity" style="padding: 16px; min-height: 220px;">
                    <p style="color: #666;">Loading latest activity...</p>
                </div>
            </div>
        </div>
    `;
}

function attachClearActivityButton() {
    const clearButton = document.getElementById('clearRecentActivityBtn');
    if (!clearButton) return;

    clearButton.addEventListener('click', () => {
        fetch('/notifications/clear/', { method: 'GET' })
            .then(() => window.location.reload())
            .catch(() => window.location.reload());
    });
}

function loadAdminNotifications() {
    fetch('/api/notifications/', {
        method: 'GET',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken')
        }
    })
    .then(response => response.json())
    .then(data => {
        const container = document.getElementById('adminRecentActivity');
        if (!container) return;

        if (data.status === 'success' && data.notifications.length) {
            container.innerHTML = data.notifications.map(note => {
                const messageHtml = note.message.replace(/\n/g, '<br/>');
                const label = note.type === 'registration' ? 'Registration' : 'Notification';
                return `
                    <div style="padding: 14px 16px; margin-bottom: 12px; background: #f7fbff; border-radius: 12px; border: 1px solid #e2ecff;">
                        <div style="font-weight: 700; color: #1f4db6; margin-bottom: 8px;">${messageHtml}</div>
                        <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;font-size: 13px; color: #667085;">
                            <span>${label}</span>
                            <span>By ${note.created_by || 'System'}</span>
                            <span>${note.created_at}</span>
                        </div>
                    </div>
                `;
            }).join('');
        } else {
            container.innerHTML = `<p style="color: #666;">No recent activity yet. The dashboard will surface new registrations, notifications, academic submissions, and finance events here.</p>`;
        }
    })
    .catch(error => {
        const container = document.getElementById('adminRecentActivity');
        if (container) {
            container.innerHTML = `<p style="color: #d32f2f;">Unable to load activity feed</p>`;
        }
        console.error('Error loading notifications:', error);
    });
}

function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === (name + '=')) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

function renderUserManagement() {
    return `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-users"></i> All Users</h3>
            </div>
            <div class="user-list">
                <p>User management powered by Django database.</p>
            </div>
        </div>
    `;
}

function renderCreateUser() {
    return `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-user-plus"></i> Register a User</h3>
            </div>
            <div class="user-selection-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;">
                <a href="/admins/users/register-user/?role=student" class="selection-card" style="display:flex;flex-direction:column;justify-content:center;border:1px solid #dde2ea;border-radius:12px;padding:24px;text-decoration:none;color:inherit;transition:all .2s ease;background:#fff;">
                    <div class="selection-icon" style="font-size:28px;color:#1d6fa5;margin-bottom:16px;"><i class="fas fa-graduation-cap"></i></div>
                    <h4 style="margin:0 0 10px 0;">Student</h4>
                    <p style="margin:0;color:#555;">Register a new student with admission, parent, and class details.</p>
                </a>
                <a href="/admins/users/register-user/?role=teacher" class="selection-card" style="display:flex;flex-direction:column;justify-content:center;border:1px solid #dde2ea;border-radius:12px;padding:24px;text-decoration:none;color:inherit;transition:all .2s ease;background:#fff;">
                    <div class="selection-icon" style="font-size:28px;color:#1d6fa5;margin-bottom:16px;"><i class="fas fa-chalkboard-teacher"></i></div>
                    <h4 style="margin:0 0 10px 0;">Teacher</h4>
                    <p style="margin:0;color:#555;">Register a new teacher account with department details.</p>
                </a>
                <a href="/admins/users/register-user/?role=accounts_clerk" class="selection-card" style="display:flex;flex-direction:column;justify-content:center;border:1px solid #dde2ea;border-radius:12px;padding:24px;text-decoration:none;color:inherit;transition:all .2s ease;background:#fff;">
                    <div class="selection-icon" style="font-size:28px;color:#1d6fa5;margin-bottom:16px;"><i class="fas fa-coins"></i></div>
                    <h4 style="margin:0 0 10px 0;">Accounts Clerk</h4>
                    <p style="margin:0;color:#555;">Register an accounts clerk for billing, payments, and finance workflows.</p>
                </a>
                <a href="/admins/users/register-user/" class="selection-card" style="display:flex;flex-direction:column;justify-content:center;border:1px solid #dde2ea;border-radius:12px;padding:24px;text-decoration:none;color:inherit;transition:all .2s ease;background:#fff;">
                    <div class="selection-icon" style="font-size:28px;color:#1d6fa5;margin-bottom:16px;"><i class="fas fa-user-tie"></i></div>
                    <h4 style="margin:0 0 10px 0;">Register HOD</h4>
                    <p style="margin:0;color:#555;">Register an HOD account for Academics, Sports, or Counselling.</p>
                </a>
            </div>
            <div style="margin-top: 20px; color: #555; font-size: 14px;">
                Choose the type of user you want to create. Students will be redirected to the student registration form.
            </div>
        </div>
    `;
}

function redirectToRegister(role) {
    if (role === 'hod') {
        return showHodSelection();
    }
    window.location.href = `/admins/users/register-user/?role=${role}`;
}

function showHodSelection() {
    if (document.getElementById('hodSelectionModal')) return;

    const modal = document.createElement('div');
    modal.id = 'hodSelectionModal';
    modal.style.position = 'fixed';
    modal.style.inset = '0';
    modal.style.background = 'rgba(0,0,0,0.45)';
    modal.style.display = 'flex';
    modal.style.alignItems = 'center';
    modal.style.justifyContent = 'center';
    modal.style.zIndex = '9999';

    modal.innerHTML = `
        <div style="background:#fff;padding:24px;border-radius:14px;max-width:520px;width:95%;box-shadow:0 16px 40px rgba(0,0,0,0.12);">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;">
                <div>
                    <h3 style="margin:0;font-size:1.2rem;">Choose HOD Type</h3>
                    <p style="margin:6px 0 0 0;color:#555;">Select which Head of Department you want to register.</p>
                </div>
                <button id="closeHodSelection" style="background:transparent;border:none;font-size:24px;cursor:pointer;line-height:1;">&times;</button>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;">
                <button data-role="hod_academics" class="hod-select-btn" style="padding:18px;border:1px solid #dde2ea;border-radius:12px;background:#f9fbff;color:#1d6fa5;cursor:pointer;">HOD - Academics</button>
                <button data-role="hod_sports" class="hod-select-btn" style="padding:18px;border:1px solid #dde2ea;border-radius:12px;background:#f9fbff;color:#1d6fa5;cursor:pointer;">HOD - Sports</button>
                <button data-role="hod_counselling" class="hod-select-btn" style="padding:18px;border:1px solid #dde2ea;border-radius:12px;background:#f9fbff;color:#1d6fa5;cursor:pointer;">HOD - Counselling</button>
            </div>
        </div>
    `;

    document.body.appendChild(modal);

    modal.querySelector('#closeHodSelection').addEventListener('click', () => modal.remove());
    modal.querySelectorAll('.hod-select-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const selected = btn.dataset.role;
            modal.remove();
            window.location.href = `/admins/users/register-user/?role=${selected}`;
        });
    });
}

function attachCreateUserHandler() {
    // no-op for compatibility
}

// Expand element into full-screen overlay then navigate to `url`.
function expandAndNavigate(elem, url) {
    try {
        const rect = elem.getBoundingClientRect();
        const overlay = document.createElement('div');
        overlay.className = 'expand-overlay';
        overlay.style.position = 'fixed';
        overlay.style.left = rect.left + 'px';
        overlay.style.top = rect.top + 'px';
        overlay.style.width = rect.width + 'px';
        overlay.style.height = rect.height + 'px';
        overlay.style.background = window.getComputedStyle(elem).backgroundColor || '#ffffff';
        overlay.style.zIndex = 99999;
        overlay.style.borderRadius = window.getComputedStyle(elem).borderRadius || '12px';
        overlay.style.boxShadow = '0 12px 40px rgba(0,0,0,0.18)';
        overlay.style.transition = 'all 420ms cubic-bezier(.2,.9,.3,1)';
        overlay.style.overflow = 'hidden';
        document.body.appendChild(overlay);

        // Force style flush then animate to full screen
        requestAnimationFrame(() => {
            overlay.style.left = '0px';
            overlay.style.top = '0px';
            overlay.style.width = '100vw';
            overlay.style.height = '100vh';
            overlay.style.borderRadius = '0px';
        });

        const navigate = () => { window.location.href = url; };

        overlay.addEventListener('transitionend', navigate, { once: true });

        // safety fallback in case transitionend doesn't fire
        setTimeout(navigate, 800);
    } catch (e) {
        // fallback: direct navigation
        window.location.href = url;
    }
}

function attachExpandableLinks() {
    document.querySelectorAll('a.selection-card, a.permission-card, .selection-card, .permission-card').forEach(el => {
        // only intercept anchor clicks
        const isAnchor = el.tagName && el.tagName.toLowerCase() === 'a';
        const target = isAnchor ? el : el.querySelector('a');
        const handlerEl = isAnchor ? el : (target || el);
        const href = (isAnchor ? el.getAttribute('href') : (target ? target.getAttribute('href') : null));
        if (!href) return;

        handlerEl.addEventListener('click', (ev) => {
            // let modifier keys open in new tab
            if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
            ev.preventDefault();
            expandAndNavigate(handlerEl, href);
        });
    });

    // Intercept Admin Panel sidebar link specifically for expansion effect
    const adminLink = document.querySelector('a.sidebar-subitem[href$="admin-panel/"]') || document.querySelector('a.sidebar-subitem[href*="admin-panel"]');
    if (adminLink) {
        adminLink.addEventListener('click', (ev) => {
            if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
            ev.preventDefault();
            expandAndNavigate(adminLink, adminLink.getAttribute('href'));
        });
    }
}

function showRoleModal() {
    // Create modal overlay
    if (document.getElementById('roleModal')) return; // already open
    const modal = document.createElement('div');
    modal.id = 'roleModal';
    modal.style.position = 'fixed';
    modal.style.inset = '0';
    modal.style.background = 'rgba(0,0,0,0.45)';
    modal.style.display = 'flex';
    modal.style.alignItems = 'center';
    modal.style.justifyContent = 'center';
    modal.style.zIndex = '9999';

    modal.innerHTML = `
        <div style="background:#fff;padding:22px;border-radius:10px;max-width:760px;width:95%;box-shadow:0 8px 30px rgba(0,0,0,0.15);">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
                <h3 style="margin:0;">Register New User</h3>
                <button id="closeRoleModal" style="background:transparent;border:none;font-size:20px;cursor:pointer;">&times;</button>
            </div>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;">
                <div class="role-card" data-role="student" style="padding:14px;border:1px solid #e6eef6;border-radius:8px;cursor:pointer;text-align:center;">
                    <div style="font-size:22px;color:#1d6fa5;margin-bottom:8px;"><i class="fas fa-graduation-cap"></i></div>
                    <strong>Student</strong>
                    <div style="font-size:13px;color:#666;margin-top:6px;">Admission, parent and class details</div>
                </div>
                <div class="role-card" data-role="teacher" style="padding:14px;border:1px solid #e6eef6;border-radius:8px;cursor:pointer;text-align:center;">
                    <div style="font-size:22px;color:#1d6fa5;margin-bottom:8px;"><i class="fas fa-chalkboard-teacher"></i></div>
                    <strong>Teacher</strong>
                    <div style="font-size:13px;color:#666;margin-top:6px;">Department and teaching profile</div>
                </div>
                <div class="role-card" data-role="accounts_clerk" style="padding:14px;border:1px solid #e6eef6;border-radius:8px;cursor:pointer;text-align:center;">
                    <div style="font-size:22px;color:#1d6fa5;margin-bottom:8px;"><i class="fas fa-coins"></i></div>
                    <strong>Accounts Clerk</strong>
                    <div style="font-size:13px;color:#666;margin-top:6px;">Finance and billing access</div>
                </div>
                <div class="role-card" data-role="hod_academics" style="padding:14px;border:1px solid #e6eef6;border-radius:8px;cursor:pointer;text-align:center;">
                    <div style="font-size:22px;color:#1d6fa5;margin-bottom:8px;"><i class="fas fa-book"></i></div>
                    <strong>HOD - Academics</strong>
                    <div style="font-size:13px;color:#666;margin-top:6px;">Department head (academics)</div>
                </div>
                <div class="role-card" data-role="hod_sports" style="padding:14px;border:1px solid #e6eef6;border-radius:8px;cursor:pointer;text-align:center;">
                    <div style="font-size:22px;color:#1d6fa5;margin-bottom:8px;"><i class="fas fa-futbol"></i></div>
                    <strong>HOD - Sports</strong>
                    <div style="font-size:13px;color:#666;margin-top:6px;">Department head (sports)</div>
                </div>
                <div class="role-card" data-role="hod_counselling" style="padding:14px;border:1px solid #e6eef6;border-radius:8px;cursor:pointer;text-align:center;">
                    <div style="font-size:22px;color:#1d6fa5;margin-bottom:8px;"><i class="fas fa-heart"></i></div>
                    <strong>HOD - Counselling</strong>
                    <div style="font-size:13px;color:#666;margin-top:6px;">Department head (counselling)</div>
                </div>
            </div>
        </div>
    `;

    document.body.appendChild(modal);

    document.getElementById('closeRoleModal').addEventListener('click', () => {
        const m = document.getElementById('roleModal');
        if (m) m.remove();
    });

    modal.querySelectorAll('.role-card').forEach(card => {
        card.addEventListener('click', () => {
            const role = card.dataset.role;
            redirectToRegister(role);
        });
    });
}

function renderSettings() {
    return `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-cog"></i> System Settings</h3>
            </div>
            <div class="settings-grid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px;">
                <div class="settings-card" style="border:1px solid #dde2ea;border-radius:12px;padding:20px;background:#fff;">
                    <h4 style="margin-top:0;">General Settings</h4>
                    <p style="margin:0;color:#555;">Configure school name, contact email, and application defaults.</p>
                </div>
                <div class="settings-card" style="border:1px solid #dde2ea;border-radius:12px;padding:20px;background:#fff;">
                    <h4 style="margin-top:0;">User Permissions</h4>
                    <p style="margin:0;color:#555;">Manage roles, access levels, and account policies.</p>
                </div>
                <div class="settings-card" style="border:1px solid #dde2ea;border-radius:12px;padding:20px;background:#fff;">
                    <h4 style="margin-top:0;">Security</h4>
                    <p style="margin:0;color:#555;">Update password rules, CSRF settings, and login behavior.</p>
                </div>
            </div>
        </div>
    `;
}

function renderTeacherClasses() {
    return `
        <div class="content-grid">
            <div class="card">
                <h3>📖 Mathematics - Grade 10A</h3>
                <p>Schedule: Mon/Wed/Fri 8:30 AM</p>
                <p>Students: 32</p>
            </div>
            <div class="card">
                <h3>🔬 Physics - Grade 11B</h3>
                <p>Schedule: Tue/Thu 10:00 AM</p>
                <p>Students: 28</p>
            </div>
        </div>
    `;
}

function renderStudentCourses() {
    return `
        <div class="content-grid">
            <div class="card">
                <h3>📚 Current Enrollments</h3>
                <ul>
                    <li>Mathematics - Mr. John Matthews</li>
                    <li>English - Mrs. Sarah Williams</li>
                    <li>Physics - Dr. Robert Brown</li>
                    <li>Physical Education - Coach Mike</li>
                </ul>
            </div>
        </div>
    `;
}

function renderGrades() {
    return `
        <div class="card">
            <h3>📊 Current Grades</h3>
            <div style="margin-top: 20px;">
                <div class="grade-item">Mathematics: 88% <div class="grade-bar" style="width:88%; height:8px; background:#667eea; margin-top:5px;"></div></div>
                <div class="grade-item">English: 92% <div class="grade-bar" style="width:92%; height:8px; background:#667eea; margin-top:5px;"></div></div>
                <div class="grade-item">Physics: 79% <div class="grade-bar" style="width:79%; height:8px; background:#667eea; margin-top:5px;"></div></div>
            </div>
        </div>
    `;
}

function renderStudentBills() {
    const html = `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-file-invoice"></i> My Invoices</h3>
            </div>
            <div id="studentBillsContainer" style="margin-top: 20px;">
                <p><i class="fas fa-spinner fa-spin"></i> Loading invoices...</p>
            </div>
        </div>
    `;
    
    // Load bills asynchronously
    setTimeout(() => {
        loadStudentBills();
    }, 100);
    
    return html;
}

function loadStudentBills() {
    fetch('/api/student-financial-summary/', {
        method: 'GET',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken')
        }
    })
    .then(response => response.json())
    .then(data => {
        const container = document.getElementById('studentBillsContainer');
        if (data.status === 'success') {
            const invoices = data.invoices || [];
            
            if (invoices.length === 0) {
                container.innerHTML = `
                    <div style="text-align: center; padding: 40px; color: #999;">
                        <i class="fas fa-inbox" style="font-size: 48px; margin-bottom: 15px;"></i>
                        <p>No invoices yet</p>
                    </div>
                `;
                return;
            }
            
            let html = `
                <div style="overflow-x: auto;">
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                        <thead>
                            <tr style="background: #f5f5f5; border-bottom: 2px solid #ddd;">
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Invoice #</th>
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Issue Date</th>
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Due Date</th>
                                <th style="padding: 12px; text-align: right; color: #666; font-weight: 600;">Total</th>
                                <th style="padding: 12px; text-align: right; color: #666; font-weight: 600;">Paid</th>
                                <th style="padding: 12px; text-align: right; color: #666; font-weight: 600;">Balance</th>
                                <th style="padding: 12px; text-align: center; color: #666; font-weight: 600;">Status</th>
                            </tr>
                        </thead>
                        <tbody>
            `;
            
            invoices.forEach(invoice => {
                const balance = invoice.total_amount - invoice.amount_paid;
                const statusColor = {
                    'draft': '#666',
                    'sent': '#2196f3',
                    'viewed': '#ff9800',
                    'partial': '#ff9800',
                    'paid': '#4caf50',
                    'overdue': '#f44336'
                }[invoice.status] || '#666';
                
                html += `
                    <tr style="border-bottom: 1px solid #eee;">
                        <td style="padding: 12px; color: #333;"><strong>${invoice.invoice_number}</strong></td>
                        <td style="padding: 12px; color: #666;">${invoice.issue_date}</td>
                        <td style="padding: 12px; color: #666;">${invoice.due_date}</td>
                        <td style="padding: 12px; text-align: right; color: #333;">Ksh ${Number(invoice.total_amount).toLocaleString()}</td>
                        <td style="padding: 12px; text-align: right; color: #4caf50; font-weight: 600;">Ksh ${Number(invoice.amount_paid).toLocaleString()}</td>
                        <td style="padding: 12px; text-align: right; color: ${balance > 0 ? '#f44336' : '#4caf50'}; font-weight: 600;">Ksh ${Number(balance).toLocaleString()}</td>
                        <td style="padding: 12px; text-align: center;">
                            <span style="display: inline-block; background: ${statusColor}20; color: ${statusColor}; padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: 600; text-transform: uppercase;">
                                ${invoice.status}
                            </span>
                        </td>
                    </tr>
                `;
            });
            
            html += `
                        </tbody>
                    </table>
                </div>
            `;
            
            container.innerHTML = html;
        } else {
            container.innerHTML = `<div style="color: #f44336;"><i class="fas fa-exclamation-circle"></i> Unable to load invoices</div>`;
        }
    })
    .catch(error => {
        console.error('Error:', error);
        const container = document.getElementById('studentBillsContainer');
        container.innerHTML = `<div style="color: #f44336;"><i class="fas fa-exclamation-circle"></i> Error loading invoices</div>`;
    });
}

function renderStudentPaymentHistory() {
    const html = `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-history"></i> Payment History</h3>
            </div>
            <div id="paymentHistoryContainer" style="margin-top: 20px;">
                <p><i class="fas fa-spinner fa-spin"></i> Loading payment history...</p>
            </div>
        </div>
    `;
    
    // Load payment history asynchronously
    setTimeout(() => {
        loadPaymentHistory();
    }, 100);
    
    return html;
}

function loadPaymentHistory() {
    fetch('/api/student-payment-history/', {
        method: 'GET',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken')
        }
    })
    .then(response => response.json())
    .then(data => {
        const container = document.getElementById('paymentHistoryContainer');
        if (data.status === 'success') {
            const payments = data.payments || [];
            
            if (payments.length === 0) {
                container.innerHTML = `
                    <div style="text-align: center; padding: 40px; color: #999;">
                        <i class="fas fa-inbox" style="font-size: 48px; margin-bottom: 15px;"></i>
                        <p>No payment history yet</p>
                    </div>
                `;
                return;
            }
            
            let html = `
                <div style="margin-bottom: 20px; padding: 15px; background: #e8f5e9; border-radius: 8px; border-left: 4px solid #4caf50;">
                    <strong style="color: #2e7d32;">Total Paid: Ksh ${Number(data.total_collected).toLocaleString()}</strong>
                </div>
                <div style="overflow-x: auto;">
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                        <thead>
                            <tr style="background: #f5f5f5; border-bottom: 2px solid #ddd;">
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Receipt #</th>
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Payment Date</th>
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Method</th>
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Payer</th>
                                <th style="padding: 12px; text-align: right; color: #666; font-weight: 600;">Amount</th>
                                <th style="padding: 12px; text-align: left; color: #666; font-weight: 600;">Notes</th>
                            </tr>
                        </thead>
                        <tbody>
            `;
            
            payments.forEach(payment => {
                html += `
                    <tr style="border-bottom: 1px solid #eee;">
                        <td style="padding: 12px; color: #333;"><strong>${payment.receipt_number}</strong></td>
                        <td style="padding: 12px; color: #666;">${payment.payment_date}</td>
                        <td style="padding: 12px; color: #666;">
                            <span style="display: inline-block; background: #e3f2fd; color: #1976d2; padding: 4px 8px; border-radius: 4px; font-size: 12px;">
                                ${payment.payment_method.toUpperCase()}
                            </span>
                        </td>
                        <td style="padding: 12px; color: #666;">${payment.payer_name}</td>
                        <td style="padding: 12px; text-align: right; color: #4caf50; font-weight: 600;">Ksh ${Number(payment.amount).toLocaleString()}</td>
                        <td style="padding: 12px; color: #999; font-size: 12px;">${payment.notes || '-'}</td>
                    </tr>
                `;
            });
            
            html += `
                        </tbody>
                    </table>
                </div>
            `;
            
            container.innerHTML = html;
        } else {
            container.innerHTML = `<div style="color: #f44336;"><i class="fas fa-exclamation-circle"></i> Unable to load payment history</div>`;
        }
    })
    .catch(error => {
        console.error('Error:', error);
        const container = document.getElementById('paymentHistoryContainer');
        container.innerHTML = `<div style="color: #f44336;"><i class="fas fa-exclamation-circle"></i> Error loading payment history</div>`;
    });
}

function renderStudentAccount() {
    return `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-user-circle"></i> My Account</h3>
            </div>
            <div style="margin-top: 20px;">
                <div class="account-info-grid" style="display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 20px;">
                    <div class="account-box" style="padding: 20px; background: #f8f9fa; border-radius: 8px; border-left: 4px solid #667eea;">
                        <div style="font-size: 12px; color: #666; margin-bottom: 8px; text-transform: uppercase;"><i class="fas fa-user"></i> Full Name</div>
                        <div style="font-size: 18px; font-weight: 600; color: #333;">${currentUser.fullName}</div>
                    </div>
                    <div class="account-box" style="padding: 20px; background: #f8f9fa; border-radius: 8px; border-left: 4px solid #667eea;">
                        <div style="font-size: 12px; color: #666; margin-bottom: 8px; text-transform: uppercase;"><i class="fas fa-id-card"></i> Username</div>
                        <div style="font-size: 18px; font-weight: 600; color: #333;">${currentUser.username}</div>
                    </div>
                    <div class="account-box" style="padding: 20px; background: #f8f9fa; border-radius: 8px; border-left: 4px solid #667eea;">
                        <div style="font-size: 12px; color: #666; margin-bottom: 8px; text-transform: uppercase;"><i class="fas fa-graduation-cap"></i> Role</div>
                        <div style="font-size: 18px; font-weight: 600; color: #333;">${getRoleDisplay(currentUser.role)}</div>
                    </div>
                </div>
                <div style="margin-top: 30px; padding: 20px; background: #e3f2fd; border-radius: 8px; border-left: 4px solid #2196f3;">
                    <h4 style="color: #1976d2; margin-top: 0;"><i class="fas fa-info-circle"></i> Account Status</h4>
                    <p style="color: #555; margin-bottom: 0;">Your account is active and in good standing. For any account-related inquiries, please contact the school administration.</p>
                </div>
            </div>
        </div>
    `;
}

// Automatic Table Filtering System
function initAutoTableFiltering() {
    // Find all forms that contain filter inputs and tables
    const filterForms = document.querySelectorAll('form[id*="Filter"], form[id*="filter"], .card-body form, .filters form');
    
    filterForms.forEach(form => {
        const table = form.closest('.card-body, .page-header, .history-wrapper')?.querySelector('table') || 
                     form.parentElement.nextElementSibling?.querySelector('table');
        
        if (!table) return;
        
        // Get all filter inputs within the form
        const filterInputs = form.querySelectorAll('input[type="text"], input[type="search"], select, input[type="date"]');
        
        filterInputs.forEach(input => {
            // Remove existing onchange/oninput handlers that submit the form
            input.removeAttribute('onchange');
            input.removeAttribute('oninput');
            
            // Add automatic filtering
            input.addEventListener('input', function(e) {
                e.preventDefault();
                e.stopPropagation();
                filterTable(table, form);
            });
            
            // For select elements
            input.addEventListener('change', function(e) {
                e.preventDefault();
                e.stopPropagation();
                filterTable(table, form);
            });
        });
    });
}

function filterTable(table, form) {
    const tbody = table.querySelector('tbody');
    if (!tbody) return;
    
    const rows = tbody.querySelectorAll('tr');
    const filterInputs = form.querySelectorAll('input[type="text"], input[type="search"], select, input[type="date"]');
    
    // Build filter criteria
    const filters = {};
    filterInputs.forEach(input => {
        if (input.value) {
            filters[input.name] = input.value.toLowerCase().trim();
        }
    });
    
    // If no filters active, show all rows
    if (Object.keys(filters).length === 0) {
        rows.forEach(row => row.style.display = '');
        return;
    }
    
    // Filter each row
    rows.forEach(row => {
        const cells = row.querySelectorAll('td');
        let rowMatches = true;
        
        // Check each filter criteria
        for (const [filterName, filterValue] of Object.entries(filters)) {
            let cellMatches = false;
            
            // Search through all cells for matching content
            cells.forEach(cell => {
                const cellText = cell.textContent.toLowerCase();
                if (cellText.includes(filterValue)) {
                    cellMatches = true;
                }
            });
            
            if (!cellMatches) {
                rowMatches = false;
                break;
            }
        }
        
        row.style.display = rowMatches ? '' : 'none';
    });
    
    // Update count if exists
    updateFilteredCount(table, rows);
}

function updateFilteredCount(table, rows) {
    const visibleRows = Array.from(rows).filter(row => row.style.display !== 'none');
    const countElement = table.closest('.card-body, .page-header, .history-wrapper')?.querySelector('[class*="count"], [class*="showing"]');
    
    if (countElement) {
        const strong = countElement.querySelector('strong');
        if (strong) {
            strong.textContent = visibleRows.length;
        }
    }
}

// Initialize auto-filtering when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initAutoTableFiltering);
} else {
    initAutoTableFiltering();
}

// Also initialize after any dynamic content loads
setTimeout(initAutoTableFiltering, 500);

function initEscapePopupHandler() {
    document.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape') return;

        const bootstrapModal = document.querySelector('.modal.show');
        if (bootstrapModal) {
            const modalInstance = window.bootstrap?.Modal.getInstance(bootstrapModal);
            if (modalInstance) {
                modalInstance.hide();
            } else {
                bootstrapModal.querySelector('[data-bs-dismiss="modal"], .btn-close')?.click();
            }
            event.preventDefault();
            return;
        }

        const popupSelectors = [
            '.modal-overlay.visible',
            '.modal-overlay.show',
            '.receipt-modal.active',
            '.student-mode-dialog',
            '.teacher-mode-dialog',
            '[role="dialog"][aria-hidden="false"]',
            '[role="dialog"][style*="display: flex"]',
            '[role="dialog"][style*="display:flex"]'
        ];
        const popup = popupSelectors
            .flatMap(selector => Array.from(document.querySelectorAll(selector)))
            .filter(element => getComputedStyle(element).display !== 'none')
            .at(-1);

        if (!popup) return;

        const closeButton = popup.querySelector(
            '[data-bs-dismiss="modal"], .modal-close, .receipt-modal-close, [aria-label="Close"], [id*="close"]'
        );
        if (closeButton) {
            closeButton.click();
        } else {
            popup.classList.remove('visible', 'show', 'active');
            popup.style.display = 'none';
            popup.setAttribute('aria-hidden', 'true');
        }
        event.preventDefault();
    });
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initEscapePopupHandler, { once: true });
} else {
    initEscapePopupHandler();
}

function initializeOfflineSupport() {
    window.addEventListener('online', processOfflineQueue);
    window.addEventListener('offline', updateOfflineBanner);
    navigator.serviceWorker?.addEventListener('message', event => {
        if (event.data?.type === 'offline-sync') processOfflineQueue();
    });
    attachOfflineSyncForms();
    updateOfflineBanner();
    if (navigator.onLine) processOfflineQueue();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initializeOfflineSupport);
} else {
    initializeOfflineSupport();
}
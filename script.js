// SCHOOL MANAGEMENT SYSTEM - SMART DASHBOARD VERSION
// With Sidebar Navigation

let currentUser = null;
let currentModule = 'overview';

// Database initialization
function initializeDatabase() {
    if (!localStorage.getItem('school_users')) {
        const users = [
            { id: 1, username: "site_admin", fullName: "Alex Chen", role: "site_admin", password: "admin123", email: "admin@josetechmanage.com" },
            { id: 2, username: "school_admin", fullName: "Maria Gonzales", role: "school_admin", password: "school123", email: "schooladmin@josetechmanage.com" },
            { id: 3, username: "teacher_john", fullName: "John Matthews", role: "teacher", password: "teacher01", department: "Mathematics" },
            { id: 4, username: "student_emma", fullName: "Emma Watson", role: "student", password: "student01", class: "Grade 10A" },
            { id: 5, username: "hod_acad", fullName: "Dr. Linda Park", role: "hod_academics", password: "hod_acad", department: "Academics" },
            { id: 6, username: "accounts_clerk", fullName: "Robert King", role: "accounts_clerk", password: "accounts01", department: "Finance" },
            { id: 7, username: "hod_sports", fullName: "Coach Mike Johnson", role: "hod_sports", password: "hod_sports", department: "Games & Sports" }
        ];
        localStorage.setItem('school_users', JSON.stringify(users));
    }
}

function getAllUsers() {
    return JSON.parse(localStorage.getItem('school_users'));
}

function saveUsers(users) {
    localStorage.setItem('school_users', JSON.stringify(users));
}

function findUserByPassword(password) {
    const users = getAllUsers();
    return users.find(u => u.password === password);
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

function findUserByUsernameAndPassword(username, password) {
    const users = getAllUsers();
    const normalized = username.toLowerCase();

    return users.find(u => {
        const matchesUsername = u.username?.toLowerCase() === normalized;
        const matchesEmail = u.email?.toLowerCase() === normalized;
        const matchesAdmission = u.admission_number?.toLowerCase() === normalized;
        return (matchesUsername || matchesEmail || matchesAdmission) && u.password === password;
    });
}

function clearLoginAutofill() {
    const usernameInput = document.querySelector('input[name="username"], #username');
    const passwordInput = document.querySelector('input[name="password"], #password');
    if (usernameInput && usernameInput.value.trim() !== '') {
        usernameInput.value = '';
    }
    if (passwordInput && passwordInput.value.trim() !== '') {
        passwordInput.value = '';
    }
}

document.addEventListener('DOMContentLoaded', () => {
    clearLoginAutofill();
    setTimeout(clearLoginAutofill, 200);

    const sidebarToggleBtn = document.getElementById('sidebarToggle');
    if (sidebarToggleBtn) {
        sidebarToggleBtn.addEventListener('click', toggleSidebar);
    }

    window.addEventListener('click', (event) => {
        const sidebar = document.querySelector('.sidebar');
        const toggleBtn = document.getElementById('sidebarToggle');
        if (!sidebar || !sidebar.classList.contains('mobile-open')) return;
        if (toggleBtn && toggleBtn.contains(event.target)) return;
        if (!sidebar.contains(event.target)) {
            closeMobileSidebar();
        }
    });

    window.addEventListener('resize', () => {
        if (window.innerWidth > 768) {
            closeMobileSidebar();
        }
    });
});

function toggleSidebar() {
    const sidebar = document.querySelector('.sidebar');
    const mainContent = document.querySelector('.main-content');
    if (!sidebar) return;

    if (window.innerWidth <= 768) {
        sidebar.classList.remove('collapsed');
        sidebar.classList.toggle('mobile-open');
        document.body.classList.toggle('mobile-sidebar-open');
    } else {
        sidebar.classList.toggle('collapsed');
        if (mainContent) mainContent.classList.toggle('collapsed');
        document.body.classList.toggle('sidebar-collapsed');
    }
}

function closeMobileSidebar() {
    const sidebar = document.querySelector('.sidebar');
    if (!sidebar) return;
    sidebar.classList.remove('mobile-open');
    document.body.classList.remove('mobile-sidebar-open');
}

// Login handler
if (document.getElementById('loginForm')) {
    initializeDatabase();
    document.getElementById('loginForm').addEventListener('submit', (e) => {
        e.preventDefault();
        const username = document.getElementById('username')?.value.trim();
        const password = document.getElementById('password').value;

        if (!username) {
            document.getElementById('errorMessage').innerHTML = '❌ Username is required. Please enter your username and password.';
            return;
        }

        const user = findUserByUsernameAndPassword(username, password);
        if (!user) {
            document.getElementById('errorMessage').innerHTML = '❌ Invalid login. Use your username and password.';
            return;
        }

        sessionStorage.setItem('currentUser', JSON.stringify(user));
        // Client-side demo role-based redirects (mirror server behavior)
        switch (user.role) {
            case 'site_admin':
                window.location.href = '/admins/';
                break;
            case 'school_admin':
                window.location.href = '/admins/';
                break;
            case 'accounts_clerk':
                window.location.href = '/accounts/';
                break;
            case 'teacher':
                window.location.href = '/teacher/';
                break;
            case 'student':
                window.location.href = '/student/';
                break;
            case 'hod_academics':
                window.location.href = '/hod/careers/';
                break;
            case 'hod_sports':
                window.location.href = '/hod/games/';
                break;
            case 'hod_counselling':
                window.location.href = '/hod/guidance/';
                break;
            default:
                window.location.href = '/';
        }
    });
}

// Dashboard handler
if (document.getElementById('dynamicContent')) {
    // Try to initialize currentUser from sessionStorage first, fallback to server-injected window.currentUser
    try {
        const stored = sessionStorage.getItem('currentUser');
        if (stored) {
            currentUser = JSON.parse(stored);
        }
    } catch (e) { /* ignore */ }

    if (!currentUser) {
        // If no user found client-side, assume server provided it; if still missing, go to login
        if (!window.currentUser) {
            window.location.href = '/';
        } else {
            currentUser = window.currentUser;
        }
    }

    // Setup dashboard
    setupDashboard();
    loadModule('overview');
}

function setupDashboard() {
    // Set user info
    document.getElementById('userName').textContent = currentUser.fullName;
    document.getElementById('userRole').textContent = getRoleDisplay(currentUser.role);
    document.getElementById('userAvatar').textContent = currentUser.fullName.charAt(0);
    
    // Setup sidebar menu based on role
    setupSidebarMenu();
    updateNotificationBell(0);
    
    // Setup logout
    document.getElementById('logoutBtn').addEventListener('click', () => {
        sessionStorage.removeItem('currentUser');
        window.location.href = 'index.html';
    });
}

function updateNotificationBell(count) {
    const badge = document.querySelector('.notification-count');
    if (!badge) return;

    if (count > 0) {
        badge.textContent = count;
        badge.style.display = 'inline-flex';
    } else {
        badge.style.display = 'none';
    }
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
            { id: 'users', icon: 'fa-users', label: 'User Management' },
            { id: 'create_user', icon: 'fa-user-plus', label: 'Create Account', url: '/admins/users/register-select/' },
            { id: 'settings', icon: 'fa-cog', label: 'System Settings' }
        ],
        school_admin: [
            { id: 'users', icon: 'fa-users', label: 'User Management' },
            { id: 'create_user', icon: 'fa-user-plus', label: 'Create Account', url: '/admins/users/register-select/' },
            { id: 'attendance', icon: 'fa-check-circle', label: 'Attendance' },
            { id: 'settings', icon: 'fa-cog', label: 'System Settings' },
            { id: 'fees', icon: 'fa-money-bill', label: 'Fee Management' },
            { id: 'requirements', icon: 'fa-clipboard-list', label: 'Requirements' }
        ],
        teacher: [
            { id: 'classes', icon: 'fa-chalkboard', label: 'My Classes' },
            { id: 'grades', icon: 'fa-star', label: 'Gradebook' },
            { id: 'assignments', icon: 'fa-tasks', label: 'Assignments' }
        ],
        student: [
            { id: 'courses', icon: 'fa-book-open', label: 'My Courses' },
            { id: 'grades', icon: 'fa-chart-simple', label: 'My Grades' },
            { id: 'schedule', icon: 'fa-clock', label: 'Class Schedule' }
        ],
        hod_academics: [
            { id: 'department', icon: 'fa-building', label: 'Department Overview' },
            { id: 'curriculum', icon: 'fa-book', label: 'Curriculum' },
            { id: 'teachers', icon: 'fa-chalkboard-user', label: 'Teacher Reports' },
            { id: 'approvals', icon: 'fa-check-double', label: 'Pending Approvals' }
        ],
        hod_sports: [
            { id: 'sports', icon: 'fa-futbol', label: 'Sports Dashboard' },
            { id: 'events', icon: 'fa-calendar', label: 'Events' },
            { id: 'teams', icon: 'fa-users', label: 'Teams' },
            { id: 'inventory', icon: 'fa-tshirt', label: 'Equipment' }
        ],
        accounts_clerk: [
            { id: 'fees', icon: 'fa-coins', label: 'Fee Collection' },
            { id: 'expenses', icon: 'fa-receipt', label: 'Expenses' },
            { id: 'reports', icon: 'fa-chart-line', label: 'Financial Reports' },
            { id: 'invoices', icon: 'fa-file-invoice', label: 'Invoices' }
        ]
    };
    
    // Build menu
    commonMenus.forEach(menu => menuItems.push(menu));
    
    if (roleMenus[currentUser.role]) {
        menuItems = [...menuItems, ...roleMenus[currentUser.role]];
    }
    
    // Render menu
    menuContainer.innerHTML = menuItems.map(item => `
        <div class="menu-item" data-module="${item.id}">
            <i class="fas ${item.icon}"></i>
            <span>${item.label}</span>
        </div>
    `).join('');
    
    // Add click handlers
    document.querySelectorAll('.menu-item').forEach(item => {
        item.addEventListener('click', () => {
            document.querySelectorAll('.menu-item').forEach(m => m.classList.remove('active'));
            item.classList.add('active');
            if (window.innerWidth <= 768) {
                closeMobileSidebar();
            }
            const module = item.dataset.module;
            loadModule(module);
        });
    });
}

function loadModule(module) {
    currentModule = module;
    const content = document.getElementById('dynamicContent');
    
    switch(module) {
        case 'overview':
            content.innerHTML = renderOverview();
            break;
        case 'users':
            window.location.href = '/admins/users/';
            break;
        case 'create_user':
            window.location.href = '/admins/users/register-select/';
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
        case 'attendance':
            window.location.href = '/admins/attendance/';
            break;
        case 'settings':
            window.location.href = '/admins/system-settings/';
            break;
        case 'requirements':
            window.location.href = '/admins/requirements/';
            break;
        case 'careers':
            window.location.href = '/hod/careers/';
            break;
        case 'games':
            window.location.href = '/hod/games/';
            break;
        case 'guidance':
            window.location.href = '/hod/guidance/';
            break;
        default:
            content.innerHTML = `<div class="card"><h3>Module: ${module}</h3><p>Content coming soon...</p></div>`;
    }
}

function renderOverview() {
    const users = getAllUsers();
    const stats = {
        total: users.length,
        teachers: users.filter(u => u.role === 'teacher').length,
        students: users.filter(u => u.role === 'student').length,
        admins: users.filter(u => u.role.includes('admin')).length
    };
    
    return `
        <div class="stats-grid">
            <div class="stat-card">
                <div class="stat-icon"><i class="fas fa-users"></i></div>
                <h3>Total Users</h3>
                <div class="stat-number">${stats.total}</div>
            </div>
            <div class="stat-card">
                <div class="stat-icon"><i class="fas fa-chalkboard-user"></i></div>
                <h3>Teachers</h3>
                <div class="stat-number">${stats.teachers}</div>
            </div>
            <div class="stat-card">
                <div class="stat-icon"><i class="fas fa-graduation-cap"></i></div>
                <h3>Students</h3>
                <div class="stat-number">${stats.students}</div>
            </div>
            <div class="stat-card">
                <div class="stat-icon"><i class="fas fa-user-shield"></i></div>
                <h3>Admins</h3>
                <div class="stat-number">${stats.admins}</div>
            </div>
        </div>
        <div class="content-grid">
            <div class="card">
                <div class="card-header">
                    <h3><i class="fas fa-bell"></i> Recent Activity</h3>
                </div>
                <p>Welcome to EduSMART! Your smart school management system.</p>
            </div>
            <div class="card">
                <div class="card-header">
                    <h3><i class="fas fa-chart-line"></i> Quick Stats</h3>
                </div>
                <p>System ready and running smoothly.</p>
            </div>
        </div>
    `;
}

function renderUserManagement() {
    const users = getAllUsers().filter(u => u.id !== currentUser.id);
    
    return `
        <div class="card">
            <div class="card-header">
                <h3><i class="fas fa-users"></i> All Users</h3>
            </div>
            <div class="user-list">
                ${users.map(user => `
                    <div class="user-item">
                        <div class="user-info-text">
                            <strong>${user.fullName}</strong>
                            <small>${user.username} • ${getRoleDisplay(user.role)}</small>
                        </div>
                        <div class="user-badge">${user.role}</div>
                    </div>
                `).join('')}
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
                <a href="/admins/users/register-user/?role=hod" class="selection-card" style="display:flex;flex-direction:column;justify-content:center;border:1px solid #dde2ea;border-radius:12px;padding:24px;text-decoration:none;color:inherit;transition:all .2s ease;background:#fff;">
                    <div class="selection-icon" style="font-size:28px;color:#1d6fa5;margin-bottom:16px;"><i class="fas fa-user-tie"></i></div>
                    <h4 style="margin:0 0 10px 0;">Register HOD</h4>
                    <p style="margin:0;color:#555;">Choose which HOD you want to register: Academics, Sports, or Counselling.</p>
                </a>
            </div>
            <div style="margin-top: 20px; color: #555; font-size: 14px;">
                Choose the type of user you want to create. Students will be redirected to the student registration form.
            </div>
        </div>
    `;
}

function attachCreateUserHandler() {
    const form = document.getElementById('createUserForm');
    if (form) {
        form.addEventListener('submit', (e) => {
            e.preventDefault();
            const fullName = document.getElementById('fullName').value;
            const username = document.getElementById('username').value;
            const role = document.getElementById('role').value;
            let password = document.getElementById('password').value;
            
            if (!password) password = username + '123';
            
            const newUser = {
                id: Date.now(),
                username: username,
                fullName: fullName,
                role: role,
                password: password
            };
            
            const users = getAllUsers();
            users.push(newUser);
            saveUsers(users);
            
            document.getElementById('createMessage').innerHTML = `<div style="color: green;">✅ User created! Password: ${password}</div>`;
            form.reset();
            
            setTimeout(() => {
                loadModule('users');
            }, 2000);
        });
    }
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

function renderAttendance() {
    return `
        <div class="card">
            <h3>📅 Today's Attendance</h3>
            <p>Present: 85%</p>
            <div class="progress-bar" style="background:#e0e0e0; height:10px; border-radius:5px;">
                <div class="progress-fill" style="width:85%; height:100%; background:#667eea; border-radius:5px;"></div>
            </div>
        </div>
    `;
}
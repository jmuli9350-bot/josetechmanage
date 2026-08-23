(() => {
    let installPrompt = null;

    function updateNetworkStatus() {
        document.documentElement.classList.toggle('is-offline', !navigator.onLine);
        const banner = document.getElementById('offline-sync-banner');
        if (banner && !navigator.onLine && !banner.textContent) {
            banner.textContent = 'Offline mode: saved changes will sync when you reconnect.';
            banner.style.display = 'block';
            banner.style.background = 'rgba(220, 38, 38, 0.95)';
        }
    }

    function setupInstallButton() {
        const button = document.querySelector('[data-install-app]');
        if (!button) return;

        window.addEventListener('beforeinstallprompt', event => {
            event.preventDefault();
            installPrompt = event;
            button.hidden = false;
        });

        button.addEventListener('click', async () => {
            if (!installPrompt) return;
            installPrompt.prompt();
            await installPrompt.userChoice;
            installPrompt = null;
            button.hidden = true;
        });

        window.addEventListener('appinstalled', () => {
            installPrompt = null;
            button.hidden = true;
        });
    }

    window.addEventListener('online', updateNetworkStatus);
    window.addEventListener('offline', updateNetworkStatus);
    window.addEventListener('load', () => {
        updateNetworkStatus();
        setupInstallButton();
        if ('serviceWorker' in navigator) {
            navigator.serviceWorker.register('/static/service-worker.js').catch(error => {
                console.warn('Offline support could not be enabled', error);
            });
        }
    });
})();
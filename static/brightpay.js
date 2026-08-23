// Initialize BrightPay frontend integration after DOM loads
document.addEventListener('DOMContentLoaded', function () {
  (function () {
    // BrightPay frontend integration (calls local backend proxy)
    // Use the server-side proxy to avoid exposing the BrightPay API key.
    const API_PAY_URL = '/payments/brightpay/initiate/';
    const API_STATUS_URL = '/payments/brightpay/status/';

    const form = document.getElementById('brightpay-form');
    if (!form) return; // nothing to do on pages without the BrightPay form

    const payBtn = document.getElementById('pay-btn');
    const cancelBtn = document.getElementById('cancel-btn');
    const statusWrap = document.getElementById('bp-status');
    const statusMsg = document.getElementById('bp-message');
    const statusDetails = document.getElementById('bp-details');

    function showStatus(type, text, details) {
      if (!statusWrap) return;
      statusWrap.style.display = 'block';
      statusMsg.className = 'alert';
      if (type === 'info') statusMsg.classList.add('alert-info');
      if (type === 'success') statusMsg.classList.add('alert-success');
      if (type === 'error') statusMsg.classList.add('alert-danger');
      statusMsg.textContent = text;
      statusDetails.textContent = details ? JSON.stringify(details, null, 2) : '';
    }

    // visible log inside overlay for debugging (appends to bp-details)
    function addLog() {
      try {
        const args = Array.from(arguments);
        let wrap = document.getElementById('bp-details');
        if (!wrap) {
          const statusBox = document.getElementById('bp-status') || document.getElementById('bpInner');
          wrap = document.createElement('pre');
          wrap.id = 'bp-details';
          wrap.style.whiteSpace = 'pre-wrap';
          wrap.style.fontFamily = 'monospace';
          if (statusBox) statusBox.appendChild(wrap);
          else document.body.appendChild(wrap);
        }
        const ts = new Date().toLocaleTimeString();
        const txt = args.map(a => (typeof a === 'object' ? JSON.stringify(a, null, 2) : String(a))).join(' ');
        wrap.textContent = (wrap.textContent || '') + `[${ts}] ` + txt + '\n';
        const statusBox = document.getElementById('bp-status'); if (statusBox) statusBox.style.display = 'block';
      } catch (e) { try { console.debug('addLog error', e); } catch (_) {} }
    }

    function normalizePhone(p) {
      if (!p) return p;
      p = p.trim();
      if (p.startsWith('0')) return '254' + p.slice(1);
      if (p.startsWith('+')) return p.slice(1);
      return p;
    }

    // Polling helper: polls status endpoint every 3s until terminal state or timeout
    function pollStatus(checkout_id, { onUpdate, onDone, onError }) {
      const start = Date.now();
      const timeoutMs = 120 * 1000; // 2 minutes
      const intervalMs = 3000; // 3 seconds
      let stopped = false;

      async function tick() {
        if (stopped) return;
        try {
          const url = `${API_STATUS_URL}?checkout_id=${encodeURIComponent(checkout_id)}`;
          const resp = await fetch(url);
          if (!resp.ok) throw new Error(`Status API ${resp.status}`);
          const data = await resp.json();
          onUpdate && onUpdate(data);
          const st = (data.status || '').toUpperCase();
          if (st === 'COMPLETED' || st === 'FAILED') {
            stopped = true;
            onDone && onDone(data);
            return;
          }
        } catch (err) {
          onError && onError(err);
        }
        if (Date.now() - start > timeoutMs) {
          stopped = true;
          onError && onError(new Error('Timeout waiting for payment confirmation'));
          return;
        }
        setTimeout(tick, intervalMs);
      }

      tick();

      return () => {
        stopped = true;
      };
    }

    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      const amountEl = document.getElementById('amount');
      const phoneEl = document.getElementById('phone');
      const invoiceIdEl = document.getElementById('invoice_id');
      const amount = parseFloat(amountEl.value);
      const phone = normalizePhone(phoneEl.value);

      console.debug('BrightPay: initiating', { amount, phone });

      if (!amount || amount <= 0) {
        showStatus('error', 'Please enter a valid amount', null);
        return;
      }
      if (!phone) {
        showStatus('error', 'Please enter a phone number', null);
        return;
      }

      if (payBtn) payBtn.disabled = true;
      if (cancelBtn) cancelBtn.disabled = false;
      showStatus('info', 'Initiating payment...', null);

      // Always use a unique external_reference per transaction
      const external_reference = `SCHOOL-${Date.now()}-${Math.floor(Math.random() * 10000)}`;

      let stopPolling = null;

      // allow user to cancel polling
      if (cancelBtn) cancelBtn.onclick = function () {
        if (stopPolling) stopPolling();
        if (cancelBtn) cancelBtn.disabled = true;
        if (payBtn) payBtn.disabled = false;
        showStatus('info', 'Payment polling cancelled by user', null);
      };

      try {
        const payload = {
          amount: amount,
          phone_number: phone,
          external_reference: external_reference,
          invoice_id: invoiceIdEl ? invoiceIdEl.value : undefined,
        };

        const res = await fetch(API_PAY_URL, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });

        if (!res.ok) {
          const text = await res.text();
          throw new Error(`Payment API returned ${res.status}: ${text}`);
        }

        const data = await res.json();
        addLog('Initiation response', data);
        // Support both {success: true, checkout_id: '...'} and other shapes
        const checkoutIdRaw = data.checkout_id || data.checkoutId || data.checkout || data.transaction_id || data.payment_id || data.id;
        const ok = data.success === true || !!checkoutIdRaw || (data.status && ['accepted','initiated','pending'].includes((data.status||'').toLowerCase()));
        if (!ok) {
          throw new Error('Unexpected payment API response: ' + JSON.stringify(data));
        }

        showStatus('info', 'Payment initiated. Waiting for confirmation...', data);

        // Determine final checkout id to poll
        const checkoutId = checkoutIdRaw || data.payment_id || data.transaction_id || data.id;
        addLog('Using checkout id', checkoutId);

        // start polling
        stopPolling = pollStatus(checkoutId, {
          onUpdate: function (d) {
            addLog('Status update', d);
            showStatus('info', `Status: ${d.status}`, d);
          },
          onDone: function (d) {
            if ((d.status || '').toUpperCase() === 'COMPLETED') {
                showStatus('success', 'Payment completed successfully', d);
            } else {
              showStatus('error', 'Payment failed or was not completed', d);
            }
            if (payBtn) payBtn.disabled = false;
            if (cancelBtn) cancelBtn.disabled = true;
          },
          onError: function (err) {
            showStatus('error', 'Error while polling status: ' + (err.message || err), null);
            if (payBtn) payBtn.disabled = false;
            if (cancelBtn) cancelBtn.disabled = true;
          },
        });

      } catch (err) {
        showStatus('error', 'Payment initiation failed: ' + (err.message || err), null);
        if (payBtn) payBtn.disabled = false;
        if (cancelBtn) cancelBtn.disabled = true;
      }
    });
  })();
});

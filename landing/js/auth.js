(function () {
  // Inject modal HTML if not already present
  if (!document.getElementById('login-modal')) {
    document.body.insertAdjacentHTML('beforeend', `
      <div id="login-modal" style="display:none;position:fixed;inset:0;z-index:1000;align-items:center;justify-content:center;">
        <div id="login-backdrop" onclick="closeLoginModal()" style="position:absolute;inset:0;background:rgba(0,0,0,0.7);backdrop-filter:blur(4px);"></div>
        <div style="position:relative;z-index:1;background:#0d0821;border:1px solid rgba(167,139,250,0.3);border-radius:20px;padding:36px;width:100%;max-width:400px;margin:16px;box-shadow:0 24px 64px rgba(0,0,0,0.6);">
          <button onclick="closeLoginModal()" style="position:absolute;top:16px;right:16px;background:none;border:none;cursor:pointer;color:#6b7280;line-height:1;" title="Close">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
          <div style="text-align:center;margin-bottom:28px;">
            <div style="width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#7c3aed,#db2777);display:flex;align-items:center;justify-content:center;margin:0 auto 16px;font-weight:800;font-size:18px;color:#fff;">Q</div>
            <h3 style="margin:0 0 6px;font-size:20px;font-weight:700;color:#f8fafc;">Welcome back</h3>
            <p style="margin:0;font-size:13px;color:#6b7280;">Sign in to your Quantex AI account</p>
          </div>
          <form id="login-form" onsubmit="submitLogin(event)">
            <div style="margin-bottom:16px;">
              <label style="display:block;font-size:12px;color:#9ca3af;margin-bottom:6px;font-weight:500;letter-spacing:0.04em;">EMAIL</label>
              <input id="login-email" type="email" autocomplete="email" placeholder="you@example.com" required
                style="width:100%;padding:11px 14px;background:#1a1d2e;border:1px solid rgba(167,139,250,0.2);border-radius:10px;color:#f8fafc;font-size:14px;outline:none;box-sizing:border-box;transition:border-color 0.15s;"
                onfocus="this.style.borderColor='rgba(167,139,250,0.6)'" onblur="this.style.borderColor='rgba(167,139,250,0.2)'">
            </div>
            <div style="margin-bottom:24px;">
              <label style="display:block;font-size:12px;color:#9ca3af;margin-bottom:6px;font-weight:500;letter-spacing:0.04em;">PASSWORD</label>
              <input id="login-password" type="password" autocomplete="current-password" placeholder="••••••••" required
                style="width:100%;padding:11px 14px;background:#1a1d2e;border:1px solid rgba(167,139,250,0.2);border-radius:10px;color:#f8fafc;font-size:14px;outline:none;box-sizing:border-box;transition:border-color 0.15s;"
                onfocus="this.style.borderColor='rgba(167,139,250,0.6)'" onblur="this.style.borderColor='rgba(167,139,250,0.2)'">
            </div>
            <div id="login-error" style="display:none;margin-bottom:16px;padding:10px 14px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;font-size:13px;color:#fca5a5;"></div>
            <button type="submit" id="login-submit"
              style="width:100%;padding:12px;background:linear-gradient(135deg,#7c3aed,#9333ea);color:#fff;border:none;border-radius:10px;font-size:14px;font-weight:600;cursor:pointer;transition:opacity 0.15s;letter-spacing:0.02em;">
              Sign in
            </button>
          </form>
          <p style="text-align:center;margin:20px 0 0;font-size:13px;color:#6b7280;">
            Don't have an account? <a href="pricing.html" onclick="closeLoginModal()" style="color:#a78bfa;text-decoration:none;font-weight:500;">View plans</a>
          </p>
        </div>
      </div>
    `)
  }

  var SUPABASE_URL = 'https://mqqfjsmigzotuqqrbjul.supabase.co'
  var SUPABASE_ANON_KEY = 'sb_publishable_KftvvKDZJ0JUfopJE3z25A_iujpuOec'
  var sb = supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY)

  var PLAN_LABELS = { starter: 'Starter', pro: 'Pro', elite: 'Elite', institutional: 'Institutional' }
  var PLAN_COLORS = { starter: '#60a5fa', pro: '#a78bfa', elite: '#f472b6', institutional: '#fbbf24' }

  async function fetchSubscription(userId) {
    try {
      var res = await sb.from('profiles').select('subscription_status,subscription_plan').eq('id', userId).single()
      return res.data || null
    } catch (e) { return null }
  }

  async function updateNav(session) {
    var out = document.getElementById('auth-signedout')
    var inn = document.getElementById('auth-signedin')
    if (!out || !inn) return

    if (session && session.user) {
      out.style.display = 'none'
      inn.style.display = 'flex'

      var meta = session.user.user_metadata || {}
      var name = meta.full_name || meta.name || session.user.email || ''
      var parts = name.trim().split(/\s+/)
      var initials = parts.length >= 2
        ? (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
        : name.slice(0, 2).toUpperCase() || '?'
      var el = document.getElementById('avatar-initials')
      var emailEl = document.getElementById('auth-user-email')
      if (el) el.textContent = initials
      if (emailEl) emailEl.textContent = session.user.email || ''

      var platformBase = window.location.hostname === 'localhost'
        ? 'http://localhost:5173'
        : 'https://quantexai-app.netlify.app'
      var gotoEl = document.getElementById('auth-goto-platform')
      if (gotoEl) gotoEl.href = platformBase

      var profile = await fetchSubscription(session.user.id)
      var planEl = document.getElementById('auth-plan')
      if (planEl) {
        var status = profile && profile.subscription_status
        var plan = profile && profile.subscription_plan
        if (status === 'active' && plan) {
          var label = PLAN_LABELS[plan] || plan
          var color = PLAN_COLORS[plan] || '#a78bfa'
          planEl.innerHTML =
            '<span style="display:inline-flex;align-items:center;gap:7px;">' +
            '<span style="width:7px;height:7px;border-radius:50%;background:' + color + ';display:inline-block;flex-shrink:0;box-shadow:0 0 5px ' + color + ';"></span>' +
            '<span style="font-size:12px;color:' + color + ';font-weight:600;">' + label + ' Plan</span>' +
            '<span style="margin-left:auto;font-size:10px;color:#22c55e;font-weight:600;">Active ✓</span>' +
            '</span>'
          planEl.style.display = 'block'
        } else {
          planEl.innerHTML = '<span style="font-size:12px;color:#6b7280;">No active subscription</span>'
          planEl.style.display = 'block'
        }
      }
    } else {
      out.style.display = 'flex'
      inn.style.display = 'none'
    }
  }

  function handleSignIn() {
    var modal = document.getElementById('login-modal')
    if (!modal) return
    modal.style.display = 'flex'
    document.body.style.overflow = 'hidden'
    var errEl = document.getElementById('login-error')
    var emailEl = document.getElementById('login-email')
    var passEl = document.getElementById('login-password')
    if (errEl) errEl.style.display = 'none'
    if (emailEl) emailEl.value = ''
    if (passEl) passEl.value = ''
    setTimeout(function () { if (emailEl) emailEl.focus() }, 50)
  }

  function closeLoginModal() {
    var modal = document.getElementById('login-modal')
    if (modal) modal.style.display = 'none'
    document.body.style.overflow = ''
  }

  async function submitLogin(e) {
    e.preventDefault()
    var emailEl = document.getElementById('login-email')
    var passEl = document.getElementById('login-password')
    var errEl = document.getElementById('login-error')
    var submitEl = document.getElementById('login-submit')
    if (!emailEl || !passEl) return

    submitEl.disabled = true
    submitEl.textContent = 'Signing in…'
    submitEl.style.opacity = '0.7'
    if (errEl) errEl.style.display = 'none'

    var result = await sb.auth.signInWithPassword({
      email: emailEl.value.trim(),
      password: passEl.value
    })

    submitEl.disabled = false
    submitEl.textContent = 'Sign in'
    submitEl.style.opacity = '1'

    if (result.error) {
      if (errEl) {
        errEl.textContent = result.error.message || 'Invalid email or password.'
        errEl.style.display = 'block'
      }
      return
    }

    closeLoginModal()

    // If a plan was stored (from pricing page), redirect to platform
    try {
      var pendingPlan = localStorage.getItem('pending_plan')
      if (pendingPlan) {
        localStorage.removeItem('pending_plan')
        var platformBase = window.location.hostname === 'localhost'
          ? 'http://localhost:5173'
          : 'https://quantexai-app.netlify.app'
        window.location.href = platformBase + '/dashboard?plan=' + pendingPlan
      }
    } catch (ignore) {}
  }

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeLoginModal()
  })

  async function handleSignOut() {
    await sb.auth.signOut()
    var dd = document.getElementById('auth-dropdown')
    if (dd) dd.style.display = 'none'
  }

  function toggleAuthDropdown() {
    var dd = document.getElementById('auth-dropdown')
    if (!dd) return
    dd.style.display = dd.style.display === 'none' ? 'block' : 'none'
  }

  document.addEventListener('click', function (e) {
    if (!e.target.closest('#auth-signedin')) {
      var dd = document.getElementById('auth-dropdown')
      if (dd) dd.style.display = 'none'
    }
  })

  sb.auth.getSession().then(function (result) { updateNav(result.data.session) })
  sb.auth.onAuthStateChange(function (_event, session) { updateNav(session) })

  // Expose for inline onclick handlers and external scripts (e.g. subscribeToPlan)
  window._quantexSb = sb
  window.handleSignIn = handleSignIn
  window.closeLoginModal = closeLoginModal
  window.submitLogin = submitLogin
  window.handleSignOut = handleSignOut
  window.toggleAuthDropdown = toggleAuthDropdown
})()

/* mail-relay client (reusable as is, with mail-relay.css): copy both into the site's assets.
   Wires every <form data-mail-relay="/mail-relay">:
   - fields by name: request, name, email, subject, message, website (honeypot, hidden off screen);
   - verification widget: <label class="mr-check" data-mail-relay-check-wrap> holding
     <input type="checkbox" class="mr-input" data-mail-relay-check>, a .mr-box (spinner + tick) and
     [data-mail-relay-check-status]; states in data-state: idle, verifying, verified, error.
     Ticking it solves a proof of work (GET <base>/challenge); if not ticked, it is solved on submit;
   - POST <base>/send (JSON); on success every child of the form is hidden except [data-mail-relay-done],
     which is shown, animated and scrolled into view; [data-mail-relay-again] in it resets the form.
   "Send" is disabled until the box is verified, like reCAPTCHA; [data-mail-relay-hint] is shown meanwhile.
   Texts in data-messages (JSON): required, invalid_email, verifying, verified, verify_error, sending, error,
   rate_limited. Required fields: inputs with "required" inside a .field wrapper holding a .error element. */
(function () {
  'use strict';
  var forms = document.querySelectorAll('form[data-mail-relay]');
  if (!forms.length || !window.crypto || !crypto.subtle || !window.fetch) return;
  var reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  function hex(buf) {
    var b = new Uint8Array(buf), s = '';
    for (var i = 0; i < b.length; i++) s += (b[i] < 16 ? '0' : '') + b[i].toString(16);
    return s;
  }
  async function solve(ch) {
    var enc = new TextEncoder();
    for (var n = 0; n <= ch.maxnumber; n++) {
      if (hex(await crypto.subtle.digest('SHA-256', enc.encode(ch.salt + n))) === ch.challenge) {
        return { salt: ch.salt, challenge: ch.challenge, signature: ch.signature, number: n };
      }
    }
    throw new Error('unsolved');
  }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  forms.forEach(function (form) {
    var base = form.getAttribute('data-mail-relay') || '/mail-relay';
    var msgs = JSON.parse(form.getAttribute('data-messages') || '{}');
    var check = form.querySelector('[data-mail-relay-check]');
    var wrap = check && (check.closest('[data-mail-relay-check-wrap]') || check.parentElement);
    var checkStatus = form.querySelector('[data-mail-relay-check-status]');
    var status = form.querySelector('[data-mail-relay-status]');
    var done = form.querySelector('[data-mail-relay-done]');
    var again = form.querySelector('[data-mail-relay-again]');
    var button = form.querySelector('button[type="submit"]');
    var hint = form.querySelector('[data-mail-relay-hint]');
    var busy = false;
    var proof = null, proofAt = 0, pending = null;
    var MIN_WAIT = 3500;   // the server refuses a message sent less than 3 s after its challenge

    function say(el, text, isError) {
      if (!el) return;
      el.textContent = text || '';
      el.classList.toggle('is-error', !!isError);
    }
    function setCheck(state, text) {
      if (wrap) wrap.setAttribute('data-state', state);
      if (check) {
        check.checked = state === 'verifying' || state === 'verified';
        check.disabled = state === 'verifying' || state === 'verified';
      }
      say(checkStatus, text);
      lock();
    }
    function setError(field, msg) {
      var w = field.closest('.field'); if (!w) return;
      w.classList.toggle('is-invalid', !!msg);
      var e = w.querySelector('.error'); if (e) e.textContent = msg || '';
    }
    function validate() {
      var ok = true;
      form.querySelectorAll('input[required], textarea[required]').forEach(function (f) {
        var v = f.value.trim(), msg = '';
        if (!v) msg = msgs.required;
        else if (f.type === 'email' && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v)) msg = msgs.invalid_email;
        setError(f, msg); if (msg) ok = false;
      });
      return ok;
    }
    form.querySelectorAll('input, textarea').forEach(function (f) {
      f.addEventListener('input', function () { setError(f, ''); });
    });

    function verify() {
      if (proof) return Promise.resolve(proof);
      if (pending) return pending;
      setCheck('verifying', msgs.verifying);
      var started = Date.now();
      pending = fetch(base + '/challenge', { cache: 'no-store' })
        .then(function (r) { if (!r.ok) throw new Error('challenge'); return r.json(); })
        .then(function (ch) { proofAt = Date.now(); return solve(ch); })
        .then(function (p) {   // let the spinner be seen, so that the tick reads as a result
          return wait(Math.max(0, (reduced ? 0 : 450) - (Date.now() - started))).then(function () { return p; });
        })
        .then(function (p) { proof = p; setCheck('verified', msgs.verified); return p; })
        .catch(function (e) { setCheck('error', msgs.verify_error); throw e; })
        .finally(function () { pending = null; });
      return pending;
    }
    if (check) check.addEventListener('change', function () { if (check.checked) verify().catch(function () {}); });
    lock();

    // Like reCAPTCHA: "Send" stays greyed out until the box is verified (hint shown meanwhile).
    function lock() {
      var waiting = !!check && !proof;
      button.disabled = busy || waiting;
      if (hint) hint.hidden = !waiting || busy;
    }
    function sending(on) {
      busy = on; lock();
      button.classList.toggle('is-sending', on);
      button.setAttribute('aria-busy', on ? 'true' : 'false');
    }
    function showDone() {
      Array.prototype.forEach.call(form.children, function (c) { if (c !== done) c.hidden = true; });
      if (!done) return;
      done.hidden = false;
      done.classList.remove('is-shown'); void done.offsetWidth; done.classList.add('is-shown');
      done.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'center' });
      done.focus({ preventScroll: true });
    }
    if (again) again.addEventListener('click', function () {
      form.reset();
      Array.prototype.forEach.call(form.children, function (c) { c.hidden = c === done; });
      done.hidden = true; done.classList.remove('is-shown');
      proof = null; setCheck('idle', ''); say(status, '');
      form.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
      var first = form.querySelector('[name="name"]'); if (first) first.focus({ preventScroll: true });
    });

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      if (!validate()) {
        var first = form.querySelector('.is-invalid input, .is-invalid textarea'); if (first) first.focus();
        return;
      }
      sending(true);
      say(status, msgs.sending);
      // Proof first, then at least MIN_WAIT after the challenge, then the message; a refused proof
      // (too early, expired, already used) is renewed once without bothering the visitor.
      function attempt(retry) {
        return verify().then(function (p) {
          return wait(Math.max(0, proofAt + MIN_WAIT - Date.now())).then(function () { return post(p); });
        }).then(function (res) {
          proof = null;                                 // a proof is single use
          if (!res.ok && retry && ['too_fast', 'expired', 'proof'].indexOf(res.error) !== -1) return attempt(false);
          return res;
        });
      }
      function post(p) {
        var val = function (n) {
          var f = form.querySelector('[name="' + n + '"]:checked, [name="' + n + '"]:not([type="radio"])');
          return f ? f.value : '';
        };
        var data = { request: val('request'), name: val('name'), email: val('email'), subject: val('subject'),
                     message: val('message'), website: val('website'), proof: p,
                     page: (location.origin + location.pathname).slice(0, 500) };   // the relay refuses more
        return fetch(base + '/send', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                        body: JSON.stringify(data) })
          .then(function (r) {
            return r.json().catch(function () { return { ok: false }; })
              .then(function (j) { j.status = r.status; return j; });
          });
      }
      attempt(true).then(function (res) {
        sending(false);
        if (res.ok) { say(status, ''); showDone(); return; }
        setCheck('idle', '');
        if (res.error === 'invalid_email') setError(form.querySelector('[name="email"]'), msgs.invalid_email);
        say(status, res.error === 'rate_limited' ? msgs.rate_limited : msgs.error, true);
      }).catch(function () {
        sending(false);
        say(status, msgs.error, true);
      });
    });
  });
})();

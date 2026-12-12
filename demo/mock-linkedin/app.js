(function () {
  var dlg = document.querySelector('[data-testid="message-dialog"]');
  if (!dlg) return;
  var openers = document.querySelectorAll('[data-action="open-compose"]');
  openers.forEach(function (b) { b.addEventListener('click', function () { dlg.showModal(); var t = dlg.querySelector('textarea'); if (t) t.focus(); }); });
  var close = dlg.querySelector('[data-action="close-compose"]');
  if (close) close.addEventListener('click', function () { dlg.close(); });
  var send = dlg.querySelector('[data-action="send"]');
  var input = dlg.querySelector('textarea');
  var thread = dlg.querySelector('.thread');
  function sync() { send.disabled = !input.value.trim(); }
  input.addEventListener('input', sync); sync();
  send.addEventListener('click', function () {
    var text = input.value.trim(); if (!text) return;
    send.disabled = true;
    fetch('/api/send', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile_id: dlg.dataset.profile, text: text }) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j.ok) { send.disabled = false; return; }
        var d = document.createElement('div');
        d.className = 'bubble'; d.setAttribute('data-testid', 'msg-sent');
        d.setAttribute('data-conversation', dlg.dataset.profile); d.textContent = text;
        thread.appendChild(d); input.value = ''; sync();
      });
  });
})();

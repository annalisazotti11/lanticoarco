/* Hybrid fire: keep native image motion as fallback, show MP4 only when time advances. */
(function () {
  'use strict';
  var fire = document.getElementById('fire');
  var video = document.getElementById('heroCompat');
  var button = document.getElementById('heroFireControl');
  if (!fire || !video || !button) return;
  var paused = false;
  var previousTime = -1;
  try { paused = localStorage.getItem('aa-fire-paused') === '1'; } catch (e) {}

  function hideVideo() { video.classList.remove('is-playing'); }
  function startVideo() {
    if (paused || document.hidden) return;
    video.muted = true;
    video.defaultMuted = true;
    video.playsInline = true;
    var attempt = video.play();
    if (attempt && attempt.catch) attempt.catch(hideVideo);
  }
  function update() {
    fire.classList.toggle('user-paused', paused);
    var label = paused ? 'Avvia il fuoco animato' : 'Metti in pausa il fuoco animato';
    button.setAttribute('aria-label', label);
    button.title = label;
    button.firstElementChild.textContent = paused ? '▶' : 'Ⅱ';
    if (paused) { video.pause(); hideVideo(); } else { startVideo(); }
  }
  video.addEventListener('timeupdate', function () {
    if (!paused && !video.paused && video.readyState >= 2 && video.currentTime !== previousTime && video.currentTime > 0) {
      video.classList.add('is-playing');
    }
    previousTime = video.currentTime;
  });
  ['pause', 'waiting', 'stalled', 'error', 'emptied'].forEach(function (event) {
    video.addEventListener(event, hideVideo);
  });
  button.addEventListener('click', function () {
    paused = !paused;
    try { localStorage.setItem('aa-fire-paused', paused ? '1' : '0'); } catch (e) {}
    update();
  });
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { video.pause(); hideVideo(); }
    else startVideo();
  });
  document.addEventListener('pointerdown', startVideo, {passive:true, once:true});
  button.hidden = false;
  update();
})();

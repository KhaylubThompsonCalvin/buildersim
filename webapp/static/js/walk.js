// Voice walk-through recorder (2026-10-20). Progressive: without MediaRecorder the plain file input
// (which opens the phone's own recorder) stays; with it, one big Start / Stop button records in the page
// and submits the same form field.
(function () {
  "use strict";
  var form = document.getElementById("walk-form");
  if (!form || !window.MediaRecorder || !navigator.mediaDevices || !window.DataTransfer) { return; }
  var box = document.getElementById("walk-recorder");
  var start = document.getElementById("walk-start");
  var stop = document.getElementById("walk-stop");
  var status = document.getElementById("walk-status");
  var input = document.getElementById("walk-audio");
  var fallback = document.getElementById("walk-fallback");
  var recorder = null, chunks = [], timer = null, began = 0;

  box.hidden = false;
  fallback.hidden = true;

  function clock() {
    var s = Math.floor((Date.now() - began) / 1000);
    status.textContent = "Recording " + Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  start.addEventListener("click", function () {
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      chunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = function (e) { if (e.data && e.data.size) { chunks.push(e.data); } };
      recorder.onstop = function () {
        stream.getTracks().forEach(function (t) { t.stop(); });
        clearInterval(timer);
        var type = (recorder.mimeType || "audio/webm").split(";")[0];
        var ext = type.indexOf("mp4") >= 0 ? "m4a" : (type.indexOf("ogg") >= 0 ? "ogg" : "webm");
        var file = new File(chunks, "walk." + ext, { type: type });
        var dt = new DataTransfer();
        dt.items.add(file);
        input.files = dt.files;
        status.textContent = "Writing it down. This can take a minute.";
        stop.disabled = true;
        form.submit();
      };
      recorder.start(1000);
      began = Date.now();
      clock();
      timer = setInterval(clock, 1000);
      start.hidden = true;
      stop.hidden = false;
      stop.focus();
    }).catch(function () {
      status.textContent = "The microphone is blocked. Allow it in the browser, or use the phone's recorder below.";
      box.hidden = true;
      fallback.hidden = false;
    });
  });

  stop.addEventListener("click", function () {
    if (recorder && recorder.state !== "inactive") { recorder.stop(); }
  });
})();

document.addEventListener('DOMContentLoaded', () => {
  const input = document.getElementById('replay-file');
  const form = document.getElementById('replay-upload-form');
  if (input) input.addEventListener('change', () => {
    const file = input.files[0];
    const label = document.getElementById('file-name');
    if (!file) {
      label.textContent = 'No video selected';
      label.classList.remove('too-large');
      return;
    }
    label.textContent = `${file.name} · ${(file.size / 1024 / 1024).toFixed(1)} MB`;
    label.classList.toggle('too-large', file.size > 1024 * 1024 * 1024);
  });

  if (!input || !form) return;
  // v0.163: keep the form token fresh so the page can stay open for hours.
  const tokenField = form.querySelector('input[name="csrf_token"]');
  const refreshToken = () => fetch('/upload/token', { credentials: 'same-origin', cache: 'no-store' })
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => { if (data && data.csrf_token && tokenField) tokenField.value = data.csrf_token; return !!(data && data.csrf_token); })
    .catch(() => false);
  setInterval(refreshToken, 10 * 60 * 1000);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') refreshToken(); });
  const successPanel = document.getElementById('upload-success');
  const anotherButton = document.getElementById('upload-another');
  if (anotherButton) anotherButton.addEventListener('click', () => {
    successPanel.hidden = true;
    form.hidden = false;
    document.getElementById('upload-progress').hidden = true;
    document.getElementById('submit-replay').disabled = false;
    document.getElementById('upload-percent').textContent = '0%';
    document.getElementById('upload-progress-fill').style.width = '0%';
    document.getElementById('upload-progress-track').setAttribute('aria-valuenow', '0');
    document.getElementById('upload-status-text').textContent = 'Preparing your replay…';
    document.getElementById('upload-detail').textContent = 'Keep this page open while the video uploads.';
    form.scrollIntoView({ behavior: 'smooth', block: 'start' });
    input.focus({ preventScroll: true });
  });

  form.addEventListener('submit', (event) => {
    const file = input.files[0];
    if (!file || file.size > 1024 * 1024 * 1024) {
      event.preventDefault();
      if (file) {
        const label = document.getElementById('file-name');
        label.textContent = 'This video is larger than the 1 GB limit.';
        label.classList.add('too-large');
      }
      return;
    }

    event.preventDefault();
    const button = document.getElementById('submit-replay');
    const progress = document.getElementById('upload-progress');
    const statusText = document.getElementById('upload-status-text');
    const detail = document.getElementById('upload-detail');
    const percent = document.getElementById('upload-percent');
    const track = document.getElementById('upload-progress-track');
    const fill = document.getElementById('upload-progress-fill');
    const setProgress = (value) => {
      const rounded = Math.max(0, Math.min(100, Math.round(value)));
      fill.style.width = `${rounded}%`;
      percent.textContent = `${rounded}%`;
      track.setAttribute('aria-valuenow', String(rounded));
    };
    button.disabled = true;
    progress.hidden = false;
    statusText.textContent = 'Uploading your replay…';
    detail.textContent = 'Keep this page open. The server will confirm when it has saved the video.';

    let retried = false;
    const send = () => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', form.action);
    xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
    xhr.upload.addEventListener('progress', (progressEvent) => {
      if (progressEvent.lengthComputable) setProgress(progressEvent.loaded / progressEvent.total * 100);
    });
    xhr.upload.addEventListener('load', () => {
      statusText.textContent = 'Video sent. Saving it securely…';
      detail.textContent = 'This can take a little longer for large videos.';
    });
    xhr.addEventListener('load', () => {
      let result = {};
      try { result = JSON.parse(xhr.responseText); } catch (_error) { /* handled below */ }
      if (xhr.status >= 200 && xhr.status < 300 && result.ok) {
        setProgress(100);
        form.reset();
        const fileName = document.getElementById('file-name');
        fileName.textContent = 'No video selected';
        fileName.classList.remove('too-large');
        button.disabled = false;
        progress.hidden = true;
        form.hidden = true;
        successPanel.hidden = false;
        successPanel.focus();
        return;
      }
      if (xhr.status === 400 && result.code === 'form_expired' && !retried) {
        retried = true;
        statusText.textContent = 'Refreshing the page token and sending again…';
        detail.textContent = 'This page was open for a while. No need to choose the video again.';
        setProgress(0);
        refreshToken().then(() => send());
        return;
      }
      button.disabled = false;
      if (xhr.status === 413) {
        statusText.textContent = 'Video is over the 1 GB limit.';
        detail.textContent = result.message || 'Choose a smaller or shorter video, then try again.';
      } else {
        statusText.textContent = 'The upload could not be completed.';
        detail.textContent = result.message || `Server response: ${xhr.status}. Check the review desk before retrying.`;
      }
    });
    xhr.addEventListener('error', () => {
      button.disabled = false;
      statusText.textContent = 'Connection interrupted before confirmation.';
      detail.textContent = 'Check the review desk before retrying to avoid sending the replay twice.';
    });
    xhr.addEventListener('abort', () => {
      button.disabled = false;
      statusText.textContent = 'Upload was interrupted.';
      detail.textContent = 'Check the review desk before retrying.';
    });
    xhr.send(new FormData(form));
    };
    refreshToken().then(() => send());
  });
});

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

  // v0.212: a wrong tag is caught here, before the video is sent.
  const tagInput = document.getElementById('player-tag');
  const tagError = document.getElementById('player-tag-error');
  const checkTag = () => {
    if (!tagInput || !tagError) return true;
    const typed = tagInput.value.trim();
    const value = typed.replace(/\s+/g, '').toUpperCase();
    let wrong = '';
    if (/^#[0-9A-Z]{3,15}$/.test(value)) tagInput.value = value.replace(/O/g, '0');
    else if (/^[0289PYLQGRJCUVO]{6,12}$/.test(value) && /[0-9]/.test(value)) tagInput.value = `#${value.replace(/O/g, '0')}`;
    else if (value) wrong = `“${typed}” isn’t a player tag. Tags look like #ABC123XYZ. Fix it, or leave this box empty.`;
    tagError.textContent = wrong;
    tagError.hidden = !wrong;
    tagInput.setAttribute('aria-invalid', wrong ? 'true' : 'false');
    return !wrong;
  };
  if (tagInput) tagInput.addEventListener('change', checkTag);
  const scanBox = document.getElementById('scan-auto');
  const remember = (value) => { try { if (value === undefined) return localStorage.getItem('bnsn-scan-auto'); localStorage.setItem('bnsn-scan-auto', value); } catch (_error) { /* private mode */ } return null; };
  const showChoice = () => { if (scanBox && remember() === 'no') scanBox.checked = false; };
  showChoice();
  if (scanBox) scanBox.addEventListener('change', () => remember(scanBox.checked ? 'yes' : 'no'));

  form.addEventListener('submit', (event) => {
    if (!checkTag()) {
      event.preventDefault();
      tagInput.focus();
      tagInput.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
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
        showChoice();
        const note = document.getElementById('upload-note');
        if (note) { note.textContent = result.note || ''; note.hidden = !result.note; }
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
        // the reason goes in the big line; a refusal means that nothing was saved
        statusText.textContent = result.message ? `Not sent: ${result.message}` : `Something went wrong on our side (error ${xhr.status}).`;
        detail.textContent = result.message ? 'Your video was not saved. Once that is fixed, press Send Replay again.' : 'The video may not have been saved. Please try again in a few minutes, or tell a BNSN admin about this error.';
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
    // ask first whether there is room and the daily limit isn't reached; if that can't be answered, just send
    fetch(`/upload/check?bytes=${file.size}`, { credentials: 'same-origin', cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null)).catch(() => null)
      .then((answer) => {
        if (answer && answer.ok === false) {
          button.disabled = false;
          statusText.textContent = `Not sent: ${answer.message}`;
          detail.textContent = 'Your video was not sent.';
          return;
        }
        refreshToken().then(() => send());
      });
  });
});

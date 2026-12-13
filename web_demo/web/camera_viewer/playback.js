(() => {
  const video = document.getElementById('archiveVideo');
  const input = document.getElementById('playbackTime');
  const status = document.getElementById('playbackState');
  const localTime = ms => new Date(ms + 7 * 3600000).toISOString().slice(0, 19);
  const firstSecond = ms => Math.ceil(ms / 1000) * 1000;
  let generation = 0;
  let currentEnd = 0;

  function clearVideo() {
    currentEnd = 0;
    video.pause();
    video.onloadedmetadata = null;
    video.removeAttribute('src');
    video.load();
  }

  async function show(time, play = true) {
    const token = ++generation;
    try {
      const response = await fetch('api/recordings', {cache: 'no-store'});
      if (!response.ok) throw new Error();
      const clips = await response.json();
      if (token !== generation) return;
      // Adjacent MP4 segments can differ by a fraction of a video frame.
      const clip = time == null ? clips.at(-1) : clips.find(([start, end]) => start <= time + 100 && time < end);
      clearVideo();
      if (!clip) {
        const next = clips.find(([start, end]) => start > time && firstSecond(start) < end);
        if (next) {
          status.textContent = 'Không có video tại thời điểm đã chọn. Có thể xem tiếp từ ' +
            localTime(firstSecond(next[0])).replace('T', ' ') + ' (GMT+7).';
        } else {
          status.textContent = clips.length ? 'Đã hết phần video được ghi. Bạn có thể chọn Đoạn mới nhất.' : 'Chưa có đoạn video hoàn tất.';
        }
        return;
      }
      const [start, end] = clip;
      const target = Math.max(time ?? start, start);
      currentEnd = end;
      input.value = localTime(firstSecond(target));
      status.textContent = 'Đoạn ghi từ ' + localTime(start).replace('T', ' ') + ' đến ' + localTime(end).slice(11) + ' (GMT+7).';
      video.onloadedmetadata = () => {
        video.currentTime = (target - start) / 1000;
        if (play) video.play().catch(() => {});
      };
      video.src = 'recordings/' + start + '-' + end + '.mp4';
    } catch {
      if (token === generation) status.textContent = 'Không tải được danh sách video. Vui lòng thử lại.';
    }
  }

  document.getElementById('playbackForm').onsubmit = event => {
    event.preventDefault();
    show(Date.parse(input.value + '+07:00'));
  };
  document.getElementById('latestClip').onclick = () => show(null);
  video.onended = () => { if (currentEnd) show(currentEnd); };
  video.onerror = () => { if (video.hasAttribute('src')) status.textContent = 'Không đọc được đoạn video này.'; };
  window.addEventListener('smartlab:pagechange', ({detail}) => {
    if (detail.page === 'playback') show(null, false);
    else { generation++; clearVideo(); }
  });
})();

export function installFrameProbe() {
  if (window !== window.top || window.ntFrameReceipts) return;
  const receipts = window.ntFrameReceipts = [];
  const emit = (kind, fields = {}) => {
    const event = { kind, at: performance.timeOrigin + performance.now(), ...fields };
    receipts.push(event);
    // A cold click can immediately destroy its document.
    if (kind === "click") window.ntReceipt?.(JSON.stringify(event));
  };
  const urlId = () => new URL(location.href).searchParams.get("v");
  const player = () => document.querySelector("#movie_player");
  const activeAd = (node) => Boolean(node && (
    node.classList.contains("ad-showing") ||
    [...node.querySelectorAll(".ytp-ad-preview-container, .ytp-ad-skip-button-container, .ytp-ad-player-overlay")]
      .some(element => element.checkVisibility({ visibilityProperty: true }) &&
        element.getBoundingClientRect().height > 0)
  ));

  let watched;
  const attached = new WeakSet();
  let trial;
  window.ntArm = (id, warm) => {
    const old = warm ? player()?.querySelector("video") : null;
    trial = { id, old, oldSrc: old?.currentSrc, oldTime: old?.currentTime, reset: false, ad: false };
  };
  if (urlId()) window.ntArm(urlId(), false);
  const sampleAd = () => {
    if (!trial || urlId() !== trial.id) return false;
    const ad = activeAd(player());
    if (ad !== trial.ad) emit("ad-state", { id: trial.id, ad });
    trial.ad = ad;
    return ad;
  };

  function frame(video, now, metadata) {
    video.requestVideoFrameCallback((nextNow, nextMetadata) => frame(video, nextNow, nextMetadata));
    if (!trial || urlId() !== trial.id || player()?.querySelector("video") !== video) return;
    const ad = sampleAd();
    // YouTube can reuse the old video element and MediaSource on a client-side transition.
    const changed = video !== trial.old || video.currentSrc !== trial.oldSrc ||
      trial.reset || metadata.mediaTime + 0.3 < trial.oldTime;
    if (!changed) return;
    let playerId;
    try { playerId = player().getVideoData().video_id; } catch {}
    const kind = ad ? "ad-frame" : playerId === trial.id ? "content-frame" : "unclassified-frame";
    trial.frames ??= new Set();
    if (trial.frames.has(kind)) return;
    trial.frames.add(kind);
    emit(kind, {
      id: trial.id, playerId, mediaTime: metadata.mediaTime,
      presentedAt: performance.timeOrigin + now,
      width: metadata.width, height: metadata.height,
    });
  }

  function observe() {
    sampleAd();
    const video = player()?.querySelector("video");
    if (!video || video === watched) return;
    watched = video;
    if (attached.has(video)) return;
    attached.add(video);
    for (const name of ["loadstart", "emptied"]) {
      video.addEventListener(name, () => {
        if (trial && video === trial.old) trial.reset = true;
      });
    }
    video.requestVideoFrameCallback((now, metadata) => frame(video, now, metadata));
  }

  addEventListener("click", (event) => {
    if (!event.isTrusted) return;
    const href = event.target.closest("a[href]")?.href;
    const id = href && new URL(href).searchParams.get("v");
    if (id) emit("click", { id });
  }, true);
  new MutationObserver(observe).observe(document, {
    subtree: true, childList: true, attributes: true, attributeFilter: ["class"],
  });
  setInterval(observe, 25);
}


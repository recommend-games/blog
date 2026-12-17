// The youtube shortcode renders a poster that links to the video on
// YouTube. A plain click swaps the poster for the player, so nothing loads
// from YouTube before the reader asks for it. Clicks with a modifier key,
// and readers without JavaScript, follow the link instead.
document.addEventListener("click", (event) => {
  const poster = event.target.closest("a.ap-video-poster");
  if (
    !poster ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  ) {
    return;
  }
  event.preventDefault();
  const player = document.createElement("iframe");
  player.src = poster.dataset.embed;
  player.title = poster.dataset.title;
  player.allow =
    "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share; fullscreen";
  player.allowFullscreen = true;
  player.referrerPolicy = "strict-origin-when-cross-origin";
  poster.replaceWith(player);
  player.focus();
});

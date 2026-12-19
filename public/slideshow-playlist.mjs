export function buildStaticPlaylist(eventsPayload, videosPayload, includeClasses) {
  const eventSlides = (Array.isArray(eventsPayload?.items) ? eventsPayload.items : [])
    .filter((item) => includeClasses || !item.isClass)
    .map((item) => ({
      ...item,
      type: "event"
    }));

  const videoSlides = (Array.isArray(videosPayload?.videos) ? videosPayload.videos : [])
    .filter((video) => video?.src)
    .map((video, index) => ({
      type: "video",
      id: video.id || `video-${index + 1}`,
      title: video.title || "Video",
      src: video.src,
      durationSeconds: video.durationSeconds || 30
    }));

  return [...eventSlides, ...videoSlides];
}

export function findSlideIndex(items, currentSlide) {
  if (!currentSlide) {
    return -1;
  }

  if (currentSlide.type === "video") {
    return items.findIndex((item) => item.type === "video" && item.id === currentSlide.id);
  }

  const sameEvent = (item) => item.type === "event" &&
    (currentSlide.link ? item.link === currentSlide.link : !item.link && item.title === currentSlide.title);
  // A link can occur on multiple dates. Prefer the matching occurrence.
  const exact = items.findIndex((item) => sameEvent(item) &&
    item.title === currentSlide.title && item.dateText === currentSlide.dateText);
  return exact >= 0 ? exact : items.findIndex(sameEvent);
}

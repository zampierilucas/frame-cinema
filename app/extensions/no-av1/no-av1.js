(() => {
  const av1 = type => /av01/i.test(String(type || ''));
  if (window.MediaSource) {
    const isTypeSupported = MediaSource.isTypeSupported.bind(MediaSource);
    MediaSource.isTypeSupported = type => !av1(type) && isTypeSupported(type);
  }
  const canPlayType = HTMLMediaElement.prototype.canPlayType;
  HTMLMediaElement.prototype.canPlayType = function (type) {
    return av1(type) ? '' : canPlayType.call(this, type);
  };
  const capabilities = navigator.mediaCapabilities;
  if (capabilities && capabilities.decodingInfo) {
    const decodingInfo = capabilities.decodingInfo.bind(capabilities);
    capabilities.decodingInfo = config => av1(config && config.video && config.video.contentType)
      ? Promise.resolve({supported: false, smooth: false, powerEfficient: false})
      : decodingInfo(config);
  }
})();

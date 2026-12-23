// The libcamera add-on: cameras only libcamera can read (see
// libcamera-source.h). Built as omaface-libcamera.so when libcamera is
// installed, and loaded by the engine only when it finds no camera the usual
// way. The engine never links libcamera itself: libcamera changes its library
// version with almost every release, and a missing or outdated add-on then
// only means no libcamera cameras, never an engine that cannot start.
#include "libcamera-source.h"

#include <libcamera/libcamera.h>
#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include <sys/mman.h>

#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <mutex>

namespace omaface {

namespace lc = libcamera;

namespace {

// The formats omaFace reads, best first. Greyscale for an infrared camera;
// for a colour one, those that need the least converting.
const lc::PixelFormat kGrey[] = {lc::formats::R8, lc::formats::R10, lc::formats::R12, lc::formats::R16};
const lc::PixelFormat kColour[] = {lc::formats::XRGB8888, lc::formats::RGB888, lc::formats::BGR888,
                                   lc::formats::XBGR8888, lc::formats::YUYV, lc::formats::NV12,
                                   lc::formats::MJPEG};

bool isGrey(const lc::PixelFormat& f) { return std::find(std::begin(kGrey), std::end(kGrey), f) != std::end(kGrey); }
bool isColour(const lc::PixelFormat& f) {
  return std::find(std::begin(kColour), std::end(kColour), f) != std::end(kColour);
}

// libcamera logs every pipeline it probes to stderr, which ends up in the
// journal on every scan; only its errors matter here.
void quietLogs() {
  static bool done = false;
  if (done) return;
  done = true;
  // Read when the CameraManager starts (its own start-up lines included);
  // the service sets it too. An explicit setting is kept.
  setenv("LIBCAMERA_LOG_LEVELS", "*:ERROR", 0);
  lc::logSetLevel("*", "ERROR");
}

// One CameraManager per process, started on first use: starting it walks
// every media device, so a scan does it once.
// libcamera allows one per process: under libcamerify its V4L2 adapter
// already runs one, and the cameras come through V4L2 then.
lc::CameraManager* manager() {
  static std::unique_ptr<lc::CameraManager> cm;
  static bool tried = false;
  if (!tried) {
    tried = true;
    const char* preload = getenv("LD_PRELOAD");
    if (preload && strstr(preload, "v4l2-compat")) return nullptr;
    quietLogs();
    auto m = std::make_unique<lc::CameraManager>();
    if (m->start() == 0) cm = std::move(m);
  }
  return cm.get();
}

LibcameraInfo describe(const std::shared_ptr<lc::Camera>& cam) {
  LibcameraInfo info;
  info.id = cam->id();
  const lc::ControlList& props = cam->properties();
  if (auto model = props.get(lc::properties::Model)) info.name = std::string(*model);
  if (info.name.empty()) info.name = info.id;
  info.where = "unknown";
  if (auto loc = props.get(lc::properties::Location)) {
    if (*loc == lc::properties::CameraLocationFront) info.where = "front";
    else if (*loc == lc::properties::CameraLocationBack) info.where = "back";
    else if (*loc == lc::properties::CameraLocationExternal) info.where = "external";
  }
  std::unique_ptr<lc::CameraConfiguration> config = cam->generateConfiguration({lc::StreamRole::Viewfinder});
  if (!config || config->empty()) return info;
  bool grey = false, colour = false;
  for (const lc::PixelFormat& f : config->at(0).formats().pixelformats()) {
    info.formats += (info.formats.empty() ? "" : ",") + f.toString();
    grey = grey || isGrey(f);
    colour = colour || isColour(f);
  }
  // Only greyscale on offer: an infrared camera, as with GREY on V4L2.
  info.ir = grey && !colour;
  info.usable = grey || colour;
  return info;
}

}  // namespace

std::vector<LibcameraInfo> listCameras() {
  std::vector<LibcameraInfo> out;
  lc::CameraManager* cm = manager();
  if (!cm) return out;
  for (const auto& cam : cm->cameras()) out.push_back(describe(cam));
  return out;
}

// One open camera. Only the engine's loader (libcamera-source.cpp) uses it,
// through the entry points at the end.
struct Source {
  bool open(const std::string& id, bool ir, std::string& err);
  bool grab(cv::Mat& grey, cv::Mat* bgr, int timeoutMs);
  void close();
  ~Source() { close(); }

  std::shared_ptr<lc::Camera> cam;
  bool acquired = false, started = false;
  std::unique_ptr<lc::CameraConfiguration> config;
  std::unique_ptr<lc::FrameBufferAllocator> allocator;
  std::vector<std::unique_ptr<lc::Request>> requests;
  lc::Stream* stream = nullptr;
  lc::PixelFormat format;
  int width = 0, height = 0;        // as the camera delivers frames
  int outWidth = 0, outHeight = 0;  // upright and scaled, as grab() hands them out
  lc::Orientation orientation = lc::Orientation::Rotate0;
  unsigned stride = 0;
  // Each buffer's planes, mapped once: (first byte, length).
  std::map<const lc::FrameBuffer*, std::vector<std::pair<const uint8_t*, size_t>>> planes;
  std::vector<std::pair<void*, size_t>> maps;

  std::mutex mu;
  std::condition_variable ready;
  std::deque<lc::Request*> done;

  // Runs on libcamera's own thread.
  void completed(lc::Request* request) {
    if (request->status() == lc::Request::RequestCancelled) return;
    {
      std::lock_guard<std::mutex> lock(mu);
      done.push_back(request);
    }
    ready.notify_one();
  }

  void requeue(lc::Request* request) {
    request->reuse(lc::Request::ReuseBuffers);
    cam->queueRequest(request);
  }

  // Turn a frame upright (what the pipeline left undone) and scale it to
  // the size grab() promises.
  void finish(cv::Mat& m) const {
    using O = lc::Orientation;
    cv::Mat t;
    switch (orientation) {
      case O::Rotate0: t = m; break;
      case O::Rotate180: cv::rotate(m, t, cv::ROTATE_180); break;
      case O::Rotate90: cv::rotate(m, t, cv::ROTATE_90_COUNTERCLOCKWISE); break;
      case O::Rotate270: cv::rotate(m, t, cv::ROTATE_90_CLOCKWISE); break;
      case O::Rotate0Mirror: cv::flip(m, t, 1); break;
      case O::Rotate180Mirror: cv::flip(m, t, 0); break;
      case O::Rotate90Mirror: cv::transpose(m, t); break;
      case O::Rotate270Mirror: { cv::Mat u; cv::transpose(m, u); cv::rotate(u, t, cv::ROTATE_180); break; }
    }
    if (t.cols != outWidth || t.rows != outHeight) cv::resize(t, m, cv::Size(outWidth, outHeight), 0, 0, cv::INTER_AREA);
    else m = t;
  }

  bool mapBuffers(std::string& err) {
    for (const std::unique_ptr<lc::FrameBuffer>& buffer : allocator->buffers(stream)) {
      // Planes often share one dmabuf at different offsets: map each file
      // once, as far as its last plane reaches.
      std::map<int, size_t> reach;
      for (const lc::FrameBuffer::Plane& p : buffer->planes()) {
        size_t end = size_t(p.offset) + p.length;
        reach[p.fd.get()] = std::max(reach[p.fd.get()], end);
      }
      std::map<int, uint8_t*> base;
      for (const auto& [fd, length] : reach) {
        void* m = mmap(nullptr, length, PROT_READ, MAP_SHARED, fd, 0);
        if (m == MAP_FAILED) { err = "cannot map camera buffers"; return false; }
        maps.push_back({m, length});
        base[fd] = static_cast<uint8_t*>(m);
      }
      auto& list = planes[buffer.get()];
      for (const lc::FrameBuffer::Plane& p : buffer->planes())
        list.push_back({base[p.fd.get()] + p.offset, p.length});
    }
    return true;
  }
};

bool Source::open(const std::string& id, bool ir, std::string& err) {
  close();
  Source& d = *this;
  lc::CameraManager* cm = manager();
  if (!cm) { err = "libcamera did not start"; return false; }
  d.cam = cm->get(id);
  if (!d.cam) { err = "camera " + id + " not found"; return false; }
  if (d.cam->acquire() != 0) { err = "camera busy"; return false; }
  d.acquired = true;

  d.config = d.cam->generateConfiguration({lc::StreamRole::Viewfinder});
  if (!d.config || d.config->empty()) { err = "camera offers no picture stream"; return false; }
  lc::StreamConfiguration& sc = d.config->at(0);
  std::vector<lc::PixelFormat> offered = sc.formats().pixelformats();
  bool chosen = false;
  for (const lc::PixelFormat& f : ir ? std::vector<lc::PixelFormat>(std::begin(kGrey), std::end(kGrey))
                                     : std::vector<lc::PixelFormat>(std::begin(kColour), std::end(kColour))) {
    if (std::find(offered.begin(), offered.end(), f) == offered.end()) continue;
    sc.pixelFormat = f;
    chosen = true;
    break;
  }
  if (!chosen) { err = "camera offers no format omaFace can read"; return false; }
  // Twice the size omaFace works at, halved in grab(): asked for 640x480,
  // the IPU3 pipeline reads the Surface Pro front sensor (ov5693) in its
  // 2x2 binned mode, which the kernel driver programs with the
  // full-resolution timing, and every frame arrives empty (linux-surface
  // #2442). At 1280x960 it streams. libcamera adjusts the size to one the
  // camera has. (Found and tested by Umer Nazir, #25.)
  sc.size = lc::Size(1280, 960);
  sc.bufferCount = std::max(sc.bufferCount, 4u);
  // Upright if the pipeline can do it; validate() says what it will really
  // deliver, and grab() turns the rest (the Surface Pro front sensor is
  // mounted upside down).
  d.config->orientation = lc::Orientation::Rotate0;
  if (d.config->validate() == lc::CameraConfiguration::Invalid) { err = "camera refused the configuration"; return false; }
  if (ir ? !isGrey(sc.pixelFormat) : !isColour(sc.pixelFormat)) {
    err = "camera switched to " + sc.pixelFormat.toString() + ", which omaFace cannot read";
    return false;
  }
  if (d.cam->configure(d.config.get()) != 0) { err = "camera configuration failed"; return false; }
  d.stream = sc.stream();
  d.format = sc.pixelFormat;
  d.width = int(sc.size.width);
  d.height = int(sc.size.height);
  d.stride = sc.stride;
  d.orientation = d.config->orientation;
  {
    using O = lc::Orientation;
    bool sideways = d.orientation == O::Rotate90 || d.orientation == O::Rotate270 ||
                    d.orientation == O::Rotate90Mirror || d.orientation == O::Rotate270Mirror;
    int w = sideways ? d.height : d.width, h = sideways ? d.width : d.height;
    // About 640 wide, like every other camera omaFace reads.
    d.outWidth = std::min(w, 640);
    d.outHeight = w > 0 ? int(double(h) * d.outWidth / w + 0.5) : 0;
  }
  if (d.width <= 0 || d.height <= 0 || (d.format == lc::formats::NV12 && (d.width % 2 || d.height % 2))) {
    err = "camera returned an unusable size";
    return false;
  }

  d.allocator = std::make_unique<lc::FrameBufferAllocator>(d.cam);
  if (d.allocator->allocate(d.stream) < 2) { err = "camera buffer allocation failed"; return false; }
  if (!d.mapBuffers(err)) return false;
  for (const std::unique_ptr<lc::FrameBuffer>& buffer : d.allocator->buffers(d.stream)) {
    std::unique_ptr<lc::Request> request = d.cam->createRequest();
    if (!request || request->addBuffer(d.stream, buffer.get()) != 0) { err = "camera request failed"; return false; }
    d.requests.push_back(std::move(request));
  }
  d.cam->requestCompleted.connect(&d, &Source::completed);
  if (d.cam->start() != 0) { err = "camera did not start"; return false; }
  d.started = true;
  for (const std::unique_ptr<lc::Request>& r : d.requests) d.cam->queueRequest(r.get());
  return true;
}

bool Source::grab(cv::Mat& grey, cv::Mat* bgr, int timeoutMs) {
  Source& d = *this;
  if (!d.started) return false;
  lc::Request* request = nullptr;
  {
    std::unique_lock<std::mutex> lock(d.mu);
    if (!d.ready.wait_for(lock, std::chrono::milliseconds(timeoutMs), [&] { return !d.done.empty(); })) return false;
    // The newest frame; older ones go straight back to the camera.
    request = d.done.back();
    d.done.pop_back();
    while (!d.done.empty()) {
      d.requeue(d.done.front());
      d.done.pop_front();
    }
  }
  bool ok = request->status() == lc::Request::RequestComplete;
  lc::FrameBuffer* buffer = ok ? request->findBuffer(d.stream) : nullptr;
  ok = buffer && buffer->metadata().status == lc::FrameMetadata::FrameSuccess;
  if (ok) {
    const auto& planes = d.planes[buffer];
    const auto& used = buffer->metadata().planes();
    ok = !planes.empty() && !used.empty();
    const uint8_t* data = ok ? planes[0].first : nullptr;
    size_t have = ok ? std::min<size_t>(planes[0].second, used[0].bytesused) : 0;
    const int w = d.width, h = d.height;
    const size_t stride = d.stride;
    auto fits = [&](size_t bytesPerPixel, size_t rows) {
      return stride >= size_t(w) * bytesPerPixel && have >= stride * (rows - 1) + size_t(w) * bytesPerPixel;
    };
    cv::Mat colour;
    // Never read past what the camera filled.
    if (!ok) {
    } else if (d.format == lc::formats::R8) {
      ok = fits(1, h);
      if (ok) cv::Mat(h, w, CV_8UC1, const_cast<uint8_t*>(data), stride).copyTo(grey);
    } else if (isGrey(d.format)) {
      // R10, R12, R16: little-endian 16-bit words.
      ok = fits(2, h);
      int bits = d.format == lc::formats::R10 ? 10 : d.format == lc::formats::R12 ? 12 : 16;
      if (ok) cv::Mat(h, w, CV_16UC1, const_cast<uint8_t*>(data), stride).convertTo(grey, CV_8U, 255.0 / ((1 << bits) - 1));
    } else if (d.format == lc::formats::MJPEG) {
      colour = cv::imdecode(cv::Mat(1, int(have), CV_8UC1, const_cast<uint8_t*>(data)), cv::IMREAD_COLOR);
      ok = !colour.empty();
    } else if (d.format == lc::formats::NV12) {
      // The Y plane, then interleaved U and V: in one plane or two.
      ok = fits(1, h);
      if (ok && planes.size() >= 2 && used.size() >= 2) {
        size_t uvHave = std::min<size_t>(planes[1].second, used[1].bytesused);
        ok = uvHave >= stride * (size_t(h) / 2 - 1) + size_t(w);
        if (ok) {
          cv::Mat y(h, w, CV_8UC1, const_cast<uint8_t*>(data), stride);
          cv::Mat uv(h / 2, w / 2, CV_8UC2, const_cast<uint8_t*>(planes[1].first), stride);
          cv::cvtColorTwoPlane(y, uv, colour, cv::COLOR_YUV2BGR_NV12);
        }
      } else if (ok) {
        ok = have >= stride * (size_t(h) * 3 / 2 - 1) + size_t(w);
        if (ok) cv::cvtColor(cv::Mat(h * 3 / 2, w, CV_8UC1, const_cast<uint8_t*>(data), stride), colour, cv::COLOR_YUV2BGR_NV12);
      }
    } else if (d.format == lc::formats::YUYV) {
      ok = fits(2, h);
      if (ok) cv::cvtColor(cv::Mat(h, w, CV_8UC2, const_cast<uint8_t*>(data), stride), colour, cv::COLOR_YUV2BGR_YUYV);
    } else if (d.format == lc::formats::XRGB8888 || d.format == lc::formats::XBGR8888) {
      // DRM order, little-endian: XRGB8888 is B, G, R, X in memory.
      ok = fits(4, h);
      if (ok) cv::cvtColor(cv::Mat(h, w, CV_8UC4, const_cast<uint8_t*>(data), stride), colour,
                           d.format == lc::formats::XRGB8888 ? cv::COLOR_BGRA2BGR : cv::COLOR_RGBA2BGR);
    } else {
      // RGB888 is B, G, R in memory; BGR888 is R, G, B.
      ok = fits(3, h);
      cv::Mat m(h, w, CV_8UC3, const_cast<uint8_t*>(data), stride);
      if (ok && d.format == lc::formats::RGB888) m.copyTo(colour);
      else if (ok) cv::cvtColor(m, colour, cv::COLOR_RGB2BGR);
    }
    if (ok && !colour.empty()) {
      d.finish(colour);
      cv::cvtColor(colour, grey, cv::COLOR_BGR2GRAY);
      if (bgr) *bgr = colour;
    } else if (ok) {
      d.finish(grey);
    }
  }
  d.requeue(request);
  return ok;
}

void Source::close() {
  Source& d = *this;
  if (d.started) {
    d.cam->stop();
    d.started = false;
  }
  if (d.cam) d.cam->requestCompleted.disconnect(&d);
  {
    std::lock_guard<std::mutex> lock(d.mu);
    d.done.clear();
  }
  d.requests.clear();
  for (auto& m : d.maps) munmap(m.first, m.second);
  d.maps.clear();
  d.planes.clear();
  if (d.allocator && d.stream) d.allocator->free(d.stream);
  d.allocator.reset();
  d.config.reset();
  if (d.acquired) {
    d.cam->release();
    d.acquired = false;
  }
  d.cam.reset();
  d.stream = nullptr;
}


}  // namespace omaface

// Entry points, looked up by name. The engine and the add-on are built from
// the same sources together; the ABI number guards against a stale add-on.
extern "C" {

__attribute__((visibility("default"))) int omaface_lc_abi() { return omaface::kLibcameraAbi; }

__attribute__((visibility("default"))) void omaface_lc_cameras(std::vector<omaface::LibcameraInfo>* out) {
  *out = omaface::listCameras();
}

__attribute__((visibility("default"))) void* omaface_lc_open(const std::string* id, bool ir, std::string* err, int* width,
                                                             int* height) {
  auto source = std::make_unique<omaface::Source>();
  if (!source->open(*id, ir, *err)) return nullptr;
  *width = source->outWidth;
  *height = source->outHeight;
  return source.release();
}

__attribute__((visibility("default"))) bool omaface_lc_grab(void* source, cv::Mat* grey, cv::Mat* bgr, int timeoutMs) {
  return static_cast<omaface::Source*>(source)->grab(*grey, bgr, timeoutMs);
}

__attribute__((visibility("default"))) void omaface_lc_close(void* source) { delete static_cast<omaface::Source*>(source); }

}

// The engine's side of the libcamera add-on (see libcamera-source.h): loads
// omaface-libcamera.so on first use and calls through it. Nothing here needs
// libcamera; without the add-on there are simply no libcamera cameras.
#include "libcamera-source.h"

#include <dlfcn.h>

#include <cstdio>
#include <cstring>
#include <unistd.h>

#ifndef OMAFACE_LIBCAMERA_ADDON
#define OMAFACE_LIBCAMERA_ADDON "/usr/local/lib/omaface/omaface-libcamera.so"
#endif

namespace omaface {

namespace {

struct Addon {
  void (*cameras)(std::vector<LibcameraInfo>*) = nullptr;
  void* (*open)(const std::string*, bool, std::string*, int*, int*) = nullptr;
  bool (*grab)(void*, cv::Mat*, cv::Mat*, int) = nullptr;
  void (*close)(void*) = nullptr;
};

// Loaded once, from the fixed root-owned path only (never a search path),
// and kept: libcamera runs its own threads once started.
const Addon* addon() {
  static Addon a;
  static bool tried = false, ok = false;
  if (tried) return ok ? &a : nullptr;
  tried = true;
  // Not installed is normal (built without libcamera).
  if (access(OMAFACE_LIBCAMERA_ADDON, F_OK) != 0) return nullptr;
  void* lib = dlopen(OMAFACE_LIBCAMERA_ADDON, RTLD_NOW | RTLD_LOCAL);
  if (!lib) {
    // There but not loading: libcamera updated or removed since the build.
    const char* e = dlerror();
    fprintf(stderr, "omaface: libcamera add-on does not load (%s); rebuild omaFace\n", e ? e : "?");
    return nullptr;
  }
  auto abi = reinterpret_cast<int (*)()>(dlsym(lib, "omaface_lc_abi"));
  a.cameras = reinterpret_cast<decltype(a.cameras)>(dlsym(lib, "omaface_lc_cameras"));
  a.open = reinterpret_cast<decltype(a.open)>(dlsym(lib, "omaface_lc_open"));
  a.grab = reinterpret_cast<decltype(a.grab)>(dlsym(lib, "omaface_lc_grab"));
  a.close = reinterpret_cast<decltype(a.close)>(dlsym(lib, "omaface_lc_close"));
  if (!abi || abi() != kLibcameraAbi || !a.cameras || !a.open || !a.grab || !a.close) {
    fprintf(stderr, "omaface: libcamera add-on does not match this engine; rebuild omaFace\n");
    return nullptr;
  }
  ok = true;
  return &a;
}

}  // namespace

bool libcameraBuilt() { return addon() != nullptr; }

std::vector<LibcameraInfo> libcameraCameras() {
  std::vector<LibcameraInfo> out;
  if (const Addon* a = addon()) a->cameras(&out);
  return out;
}

bool libcameraPick(bool colour, const std::string& wanted, LibcameraInfo& out) {
  auto rank = [](const LibcameraInfo& c) {
    if (c.ir) return 0;
    if (c.where == "front") return 1;
    return 2;
  };
  bool found = false;
  for (const LibcameraInfo& c : libcameraCameras()) {
    if (!c.usable) continue;
    if (!wanted.empty()) {
      if (c.id != wanted) continue;
      out = c;
      return true;
    }
    if (!c.ir && !colour) continue;
    // A back camera faces away from the person at the screen: only when
    // chosen by hand (device=libcamera:back).
    if (c.where == "back") continue;
    if (!found || rank(c) < rank(out)) out = c;
    found = true;
  }
  return found;
}

LibcameraSource::LibcameraSource() = default;
LibcameraSource::~LibcameraSource() { close(); }

bool LibcameraSource::open(const std::string& id, bool ir, std::string& err) {
  close();
  const Addon* a = addon();
  if (!a) { err = "libcamera is not available"; return false; }
  source_ = a->open(&id, ir, &err, &width_, &height_);
  return source_ != nullptr;
}

bool LibcameraSource::grab(cv::Mat& grey, cv::Mat* bgr, int timeoutMs) {
  return source_ && addon()->grab(source_, &grey, bgr, timeoutMs);
}

void LibcameraSource::close() {
  if (source_) addon()->close(source_);
  source_ = nullptr;
  width_ = height_ = 0;
}

}  // namespace omaface

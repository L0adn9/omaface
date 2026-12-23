// Cameras that only libcamera can read: raw MIPI sensors behind an ISP
// (Intel IPU3/IPU6 Surfaces, Snapdragon laptops), which have no V4L2 node
// that delivers pictures. omaFace looks here only when it finds no camera
// the usual way, so laptops whose camera works today never get this far.
//
// The libcamera code is an add-on, omaface-libcamera.so (libcamera-addon.cpp),
// built when libcamera is installed. The engine loads it from one fixed path
// only when it needs it; without it the functions below find nothing.
#pragma once

#include <opencv2/core.hpp>

#include <memory>
#include <string>
#include <vector>

namespace omaface {

struct LibcameraInfo {
  std::string id;       // libcamera's camera id
  std::string name;     // its model, or the id
  std::string formats;  // what it can deliver, for `omaface cameras`
  std::string where;    // front, back, external or unknown
  bool ir = false;      // greyscale only: an infrared camera
  bool usable = false;  // offers a format omaFace can read
};

// Bumped whenever the add-on's entry points or LibcameraInfo change.
constexpr int kLibcameraAbi = 1;

// True when the libcamera add-on is installed and loads.
bool libcameraBuilt();

// Every camera libcamera sees.
std::vector<LibcameraInfo> libcameraCameras();

// The camera to use: an infrared one first, then (when colour is allowed)
// the front camera, then any other but a back camera, which is only used
// when picked by hand. `wanted` picks one by id ("" for the automatic choice).
bool libcameraPick(bool colour, const std::string& wanted, LibcameraInfo& out);

// One open camera delivering upright frames at most 640 wide.
class LibcameraSource {
 public:
  LibcameraSource();
  ~LibcameraSource();
  bool open(const std::string& id, bool ir, std::string& err);
  // `grey` always; `bgr` too for a colour camera. False on timeout.
  bool grab(cv::Mat& grey, cv::Mat* bgr, int timeoutMs);
  void close();
  int width() const { return width_; }
  int height() const { return height_; }

 private:
  void* source_ = nullptr;  // the add-on's camera
  int width_ = 0, height_ = 0;
};

}  // namespace omaface

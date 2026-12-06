// Cameras that only libcamera can read: raw MIPI sensors behind an ISP
// (Intel IPU3/IPU6 Surfaces, Snapdragon laptops), which have no V4L2 node
// that delivers pictures. omaFace looks here only when it finds no camera
// the usual way, so laptops whose camera works today never get this far.
//
// Built only when libcamera is installed (the Makefile defines
// OMAFACE_LIBCAMERA); without it the functions below find nothing.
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

// True when this build can use libcamera at all.
bool libcameraBuilt();

// Every camera libcamera sees.
std::vector<LibcameraInfo> libcameraCameras();

// The camera to use: an infrared one first, then (when colour is allowed)
// the front camera, then any other but the back camera, then the back one.
// `wanted` picks one by id ("" for the automatic choice).
bool libcameraPick(bool colour, const std::string& wanted, LibcameraInfo& out);

// One open camera delivering frames near 640 wide.
class LibcameraSource {
 public:
  LibcameraSource();
  ~LibcameraSource();
  bool open(const std::string& id, bool ir, std::string& err);
  // `grey` always; `bgr` too for a colour camera. False on timeout.
  bool grab(cv::Mat& grey, cv::Mat* bgr, int timeoutMs);
  void close();
  int width() const;
  int height() const;

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace omaface

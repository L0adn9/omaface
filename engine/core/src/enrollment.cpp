// Enrolling a new appearance.
#include "omaface/core.hpp"

#include <algorithm>
#include <cmath>

namespace omaface {

Sensors sensors(FaceModels& models, Attention* attention) {
  Sensors s;
  s.feature = [&models](const cv::Mat& bgr, const Face& f) { return models.feature(bgr, f); };
  if (attention) {
    s.eyesOpen = [attention](const cv::Mat& bgr, const Face& f) { return attention->eyesOpen(bgr, f); };
    s.gaze = [attention](const cv::Mat& bgr, const Face& f) { return attention->gaze(bgr, f); };
  }
  return s;
}

Enrollment::Enrollment(const Sensors& sensors, bool ir, int minFace)
    : sensors_(sensors), ir_(ir), minFace_(minFace), filled_(kSegments, 0), angled_(kSegments) {}

// Where this person's eyes point looking at the screen: the baseline for
// the attention check. The straight-ahead samples wait for open eyes;
// some glasses hide them in glare, so after a few seconds enrollment goes
// on without, and the scan measures from straight ahead instead.
bool Enrollment::eyesOpenNow(const cv::Mat& bgr, const Face& f, double t) {
  if (!sensors_.eyesOpen) return true;
  if (!frontalSeen_) {
    frontalSeen_ = true;
    frontalStart_ = t;
  }
  bool open = sensors_.eyesOpen(bgr, f) >= Attention::eyesOpenAt(ir_);
  if (open && sensors_.gaze) {
    cv::Point2f g = sensors_.gaze(bgr, f);
    gazeYaws_.push_back(g.x);
    gazePitches_.push_back(g.y);
  }
  return open || t - frontalStart_ > 8;
}

// Pitch moves less than yaw for the same head turn; even them out. Looking
// up moves it less again: on a Mac's built-in webcam the head turned up
// reached 0.10 to 0.12 (pitch at 1.6) where every other direction reached
// 0.16 or more, and five of the six segments left open were upward ones. Turning up while the eyes stay on a screen below the camera is the
// awkward direction. Up counts 1.5 times more, which puts that reach at
// 0.15 to 0.18.
cv::Point2f Enrollment::turn(cv::Point2f pose, cv::Point2f center) {
  cv::Point2f d = pose - center;
  d.y *= d.y < 0 ? 1.6f * 1.5f : 1.6f;
  return d;
}

int Enrollment::segmentOf(cv::Point2f d) {
  double ang = std::atan2(-d.x, -d.y);
  int seg = int(std::floor((ang + CV_PI) / (2 * CV_PI) * kSegments)) % kSegments;
  return (seg + kSegments / 2) % kSegments;
}

// The centre every turn is measured from, and the head pose recorded for
// the attention check. Five frames were 0.17 s at 30 fps, often taken while
// the head was already starting its circle; now it is the mean of the last
// half second of straight-ahead poses once they hold still (within 0.04).
// Someone who never holds still gets the median of all of them after three
// seconds, so enrollment always goes on.
void Enrollment::takeCenter(cv::Point2f pose, double t) {
  const double kSteadyFor = 0.5, kWaitAtMost = 3.0;
  const float kSteadyWithin = 0.04f;
  centerSamples_.push_back(pose);
  centerTimes_.push_back(t);
  size_t from = centerTimes_.size();
  while (from > 0 && centerTimes_[from - 1] > t - kSteadyFor) from--;
  if (from > 0) {
    from--;  // the newest sample at least half a second old opens the window
    cv::Point2f mean(0, 0);
    for (size_t i = from; i < centerSamples_.size(); i++) mean += centerSamples_[i];
    mean *= 1.0f / (centerSamples_.size() - from);
    float spread = 0;
    for (size_t i = from; i < centerSamples_.size(); i++) {
      cv::Point2f d = turn(centerSamples_[i], mean);
      spread = std::max(spread, std::hypot(d.x, d.y));
    }
    if (spread <= kSteadyWithin) {
      center_ = mean;
      haveCenter_ = true;
      return;
    }
  }
  if (t - centerTimes_.front() >= kWaitAtMost) {
    std::vector<float> yaws, pitches;
    for (auto& p : centerSamples_) {
      yaws.push_back(p.x);
      pitches.push_back(p.y);
    }
    std::nth_element(yaws.begin(), yaws.begin() + yaws.size() / 2, yaws.end());
    std::nth_element(pitches.begin(), pitches.begin() + pitches.size() / 2, pitches.end());
    center_ = {yaws[yaws.size() / 2], pitches[pitches.size() / 2]};
    haveCenter_ = true;
  }
}

std::string Enrollment::add(const cv::Mat& bgr, bool found, const Face& face, int count, double t) {
  if (!found) return "Position your face in front of the camera";
  if (count > 1) return "Only one face, please";
  if (!faceInView(face, bgr.size())) return "Move into the middle of the view";
  if (face.width < minFace_ + 15) return "Move a little closer";
  if (face.score < 0.88f) return "Hold still";
  cv::Point2f pose = headPose(face);
  if (!haveCenter_ && !eyesOpenNow(bgr, face, t)) return "Open your eyes and look at the screen";
  if (!haveCenter_) {
    if (frontal_.size() < 5) frontal_.push_back(sensors_.feature(bgr, face));
    takeCenter(pose, t);
    return "Look straight at the screen";
  }
  cv::Point2f d = turn(pose, center_);
  float mag = std::hypot(d.x, d.y);
  if (mag < 0.07f) {
    if (frontal_.size() < 8 && eyesOpenNow(bgr, face, t)) frontal_.push_back(sensors_.feature(bgr, face));
    return "Slowly move your head in a circle";
  }
  if (mag > 0.75f) return "Not so far";
  int seg = segmentOf(d);
  if (mag > kFillAt && !filled_[seg]) {
    filled_[seg] = 1;
    angled_[seg] = sensors_.feature(bgr, face);
  }
  return "Keep going";
}

int Enrollment::filledCount() const { return int(std::count(filled_.begin(), filled_.end(), 1)); }

bool Enrollment::complete() const { return filledCount() >= kSegments * 3 / 4 && frontal_.size() >= 6; }

std::string Enrollment::result(Appearance& a) const {
  if (frontal_.size() < 4) return "could not see your face clearly, try again in better position";
  if (filledCount() < kSegments / 2) return "not enough head movement captured, try again";
  a.kind = ir_ ? "ir" : "rgb";
  a.headYaw = center_.x;
  a.headPitch = center_.y;
  if (gazeYaws_.size() >= 3) {
    auto median = [](std::vector<float> v) {
      std::nth_element(v.begin(), v.begin() + v.size() / 2, v.end());
      return v[v.size() / 2];
    };
    a.gazeYaw = median(gazeYaws_);
    a.gazePitch = median(gazePitches_);
    a.hasGaze = true;
  }
  a.features = cv::Mat();
  for (auto& f : frontal_) a.features.push_back(f);
  for (auto& f : angled_) if (!f.empty()) a.features.push_back(f);
  return "";
}

}  // namespace omaface

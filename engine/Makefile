CXX ?= g++
CC ?= gcc
CXXFLAGS ?= -O2 -pipe
CFLAGS ?= -O2 -pipe
# Where the models live: /usr/local for the git install, /usr for the package.
PREFIX ?= /usr/local
HARDEN = -fstack-protector-strong -D_FORTIFY_SOURCE=3 -fPIE -Wall -Wextra
LDHARDEN = -pie -Wl,-z,relro,-z,now -Wl,--as-needed
# Arch ships OpenCV 5; derivatives may still have 4 (4.5.4+ has the face API).
OPENCV_PC := $(shell pkg-config --exists opencv5 && echo opencv5 || echo opencv4)
OPENCV_CFLAGS := $(shell pkg-config --cflags $(OPENCV_PC))
OPENCV_LIBS = -lopencv_objdetect -lopencv_dnn -lopencv_imgcodecs -lopencv_imgproc -lopencv_core -lsystemd
# Cameras only libcamera can read: an add-on the engine loads when it needs
# it (libcamera-source.h), built when libcamera is installed. The engine
# itself never links libcamera. LIBCAMERA=0 leaves the add-on out.
LIBCAMERA ?= $(shell pkg-config --exists libcamera && echo 1 || echo 0)
ADDON = omaface-libcamera.so
ADDON_PATH = $(PREFIX)/lib/omaface/$(ADDON)

all: omaface-engine omaface-pam addon

ifeq ($(LIBCAMERA),1)
addon: $(ADDON)
else
addon:
endif

# The recognition engine shared with Nod (macOS), vendored with git subtree.
CORE_SOURCES = $(wildcard core/src/*.cpp)

omaface-engine: omaface-engine.cpp libcamera-source.cpp libcamera-source.h $(CORE_SOURCES) core/include/omaface/core.hpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(HARDEN) -std=c++17 -DOMAFACE_MODEL_DIR='"$(PREFIX)/share/omaface/models"' \
		-DOMAFACE_LIBCAMERA_ADDON='"$(ADDON_PATH)"' -Icore/include $(OPENCV_CFLAGS) \
		-o $@ omaface-engine.cpp libcamera-source.cpp $(CORE_SOURCES) $(LDFLAGS) $(LDHARDEN) $(OPENCV_LIBS)

# Only its entry points are visible (-fvisibility=hidden).
$(ADDON): libcamera-addon.cpp libcamera-source.h
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(filter-out -fPIE,$(HARDEN)) -fPIC -fvisibility=hidden -std=c++17 -shared \
		$(OPENCV_CFLAGS) $(shell pkg-config --cflags libcamera) -o $@ $< \
		$(LDFLAGS) -Wl,-z,relro,-z,now -Wl,--as-needed -Wl,-z,defs -lopencv_imgcodecs -lopencv_imgproc -lopencv_core \
		$(shell pkg-config --libs libcamera)

omaface-pam: omaface-pam.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(HARDEN) -std=c11 -o $@ $< $(LDFLAGS) $(LDHARDEN)

clean:
	rm -f omaface-engine omaface-pam $(ADDON)

.PHONY: all addon clean

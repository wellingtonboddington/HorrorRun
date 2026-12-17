# Host build of the portable core as a shared library for Python (ctypes).
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++11 -fPIC -ffp-contract=off -fno-fast-math -Wall -Wextra
UNAME := $(shell uname -s 2>/dev/null)
ifeq ($(OS),Windows_NT)
  LIB = slotcore.dll
  LDFLAGS = -shared -static-libgcc -static-libstdc++
else ifeq ($(UNAME),Darwin)
  LIB = libslotcore.dylib
  LDFLAGS = -dynamiclib
else
  LIB = libslotcore.so
  LDFLAGS = -shared
endif

$(LIB): slotcore.cpp capi.cpp slotcore.h
	$(CXX) $(CXXFLAGS) $(LDFLAGS) -o $@ slotcore.cpp capi.cpp

clean:
	rm -f libslotcore.so libslotcore.dylib slotcore.dll

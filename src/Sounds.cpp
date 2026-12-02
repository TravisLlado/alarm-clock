#include "Sounds.h"

namespace Sounds {

size_t count() { return FIRST_CLIP + NUM_CLIPS; }

const char* name(uint8_t sound) {
  if (sound == SINE)   return "sine";
  if (sound == SQUARE) return "square";
  const Clip* c{clip(sound)};
  return c ? c->name : "?";
}

bool find(const char* text, uint8_t& sound) {
  for (size_t i{0}; i < count(); i++) {
    if (strcmp(text, name((uint8_t)i)) == 0) {
      sound = (uint8_t)i;
      return true;
    }
  }
  return false;
}

const Clip* clip(uint8_t sound) {
  if (sound < FIRST_CLIP || sound >= count()) return nullptr;
  return &CLIPS[sound - FIRST_CLIP];
}

const String& list() {
  static String s;
  if (s.isEmpty()) {
    for (size_t i{0}; i < count(); i++) {
      if (i) s += ", ";
      s += name((uint8_t)i);
    }
  }
  return s;
}

}  // namespace Sounds

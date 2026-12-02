#pragma once

// Sounds - the alarm sounds to choose from: two generated tones (sine and
// square, played as beep patterns) followed by the looping clips compiled in
// from sounds/*.wav (see tools/embed_sounds.py).
//
// A sound is a small index: SINE, SQUARE, then one per clip in name order.
// The index of a clip moves when WAVs are added or removed, so anything saved
// should use the name.

#include <Arduino.h>

namespace Sounds {

  constexpr uint8_t SINE   {0};
  constexpr uint8_t SQUARE {1};
  constexpr uint8_t FIRST_CLIP {2};

  // 16 kHz mono PCM, loops end to start
  struct Clip {
    const char*    name;
    const int16_t* data;
    uint32_t       length;  // samples
  };

  // Defined in src/generated/clips.cpp
  extern const Clip   CLIPS[];
  extern const size_t NUM_CLIPS;

  // Number of sounds, tones included
  size_t count();

  // "sine", "square", or a clip's name
  const char* name(uint8_t sound);

  // Look up by name; false if there's no such sound
  bool find(const char* name, uint8_t& sound);

  // The clip for `sound`, or nullptr for a tone
  const Clip* clip(uint8_t sound);

  // Every name, comma-separated ("sine, square, birds, ...")
  const String& list();

}  // namespace Sounds

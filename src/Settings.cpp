#include "Settings.h"

#include <Preferences.h>

#include "config.h"
#include "Sounds.h"

namespace {

// SOUND values are Sounds:: indexes, saved to flash by name (a clip's index
// moves when WAVs are added or removed). Its default and range come from
// Sounds at run time, not from the table.
enum class Kind : uint8_t { NUMBER, SOUND, ONOFF };

struct Def {
  const char* name;  // console name, also the NVS key (15 chars max)
  Kind        kind;
  int32_t     def;
  int32_t     min;
  int32_t     max;
  const char* unit;
  const char* help;
};

// Same order as Settings::Id
const Def DEFS[] = {
  {"start_volume", Kind::NUMBER, DEFAULT_START_VOLUME,   0,   100,   "%",   "volume when an alarm starts"},
  {"max_volume",   Kind::NUMBER, DEFAULT_MAX_VOLUME,     0,   100,   "%",   "volume at the end of the ramp"},
  {"ramp",         Kind::NUMBER, DEFAULT_RAMP_S,         0,   3600,  "s",   "time to ramp from start to max volume"},
  {"sound",        Kind::SOUND,  0,                      0,   0,     "",    "tone or looping clip, see 'sounds'"},
  {"freq",         Kind::NUMBER, DEFAULT_FREQ_HZ,        100, 6000,  "Hz",  "beep pitch (tones)"},
  {"beep",         Kind::NUMBER, DEFAULT_BEEP_MS,        10,  5000,  "ms",  "length of each beep (tones)"},
  {"gap",          Kind::NUMBER, DEFAULT_GAP_MS,         0,   5000,  "ms",  "silence between beeps in a burst (tones)"},
  {"beeps",        Kind::NUMBER, DEFAULT_BEEPS,          1,   20,    "",    "beeps per burst (tones)"},
  {"pause",        Kind::NUMBER, DEFAULT_PAUSE_MS,       0,   10000, "ms",  "silence after each burst (tones)"},
  {"away",         Kind::NUMBER, DEFAULT_AWAY_S,         0,   7200,  "s",   "after getting up, rings again if back in bed within this"},
  {"up_confirm",   Kind::NUMBER, DEFAULT_UP_CONFIRM_S,   0,   120,   "s",   "fewer in bed this long = got up"},
  {"back_confirm", Kind::NUMBER, DEFAULT_BACK_CONFIRM_S, 0,   300,   "s",   "back in bed this long = rings again"},
  {"max_ring",     Kind::NUMBER, DEFAULT_MAX_RING_MIN,   0,   240,   "min", "give up after this much ringing (0 = never)"},
  {"skip_empty",   Kind::ONOFF,  DEFAULT_SKIP_EMPTY,     0,   1,     "",    "if the bed is empty at alarm time, wait for someone to get in"},
  {"nobed_beep",   Kind::NUMBER, DEFAULT_NOBED_BEEP,     0,   100,   "%",   "level of the once-a-second beep when the bed sensor is down"},
};
static_assert(sizeof(DEFS) / sizeof(DEFS[0]) == Settings::COUNT,
              "DEFS needs one entry per Settings::Id, in order");

int32_t     s_values[Settings::COUNT];
Preferences s_prefs;

// NVS key for the hash of the defaults the saved values were set under
constexpr const char* DEFAULTS_HASH_KEY {"def_hash"};

int32_t defaultValue(size_t i) {
  if (DEFS[i].kind != Kind::SOUND) return DEFS[i].def;
  uint8_t s;
  return Sounds::find(DEFAULT_SOUND, s) ? s : Sounds::SINE;
}

// Hash of every setting's name, kind, unit and default. Saved with the
// settings; if it differs at boot, the saved values belong to firmware with
// other defaults and are discarded. A change in what a setting means isn't
// seen here unless its name, unit or default changes too: rename the setting.
uint32_t defaultsHash() {
  uint32_t h{2166136261U};  // FNV-1a
  auto mix = [&h](uint8_t b) { h = (h ^ b) * 16777619U; };
  auto mixText = [&mix](const char* s) {
    do mix((uint8_t)*s); while (*s++);  // the '\0' too, to separate fields
  };
  for (const Def& d : DEFS) {
    mixText(d.name);
    mix((uint8_t)d.kind);
    mixText(d.unit);
    if (d.kind == Kind::SOUND) {
      mixText(DEFAULT_SOUND);
    } else {
      for (int shift{0}; shift < 32; shift += 8) mix((uint8_t)((uint32_t)d.def >> shift));
    }
  }
  return h;
}

// Clear the saved values and mark flash as belonging to the current defaults.
// s_prefs must be open for writing.
void clearSaved() {
  s_prefs.clear();
  s_prefs.putUInt(DEFAULTS_HASH_KEY, defaultsHash());
}

int32_t loadValue(size_t i) {
  const Def& d{DEFS[i]};
  if (d.kind == Kind::SOUND) {
    uint8_t s;
    if (s_prefs.isKey(d.name)) {
      return Sounds::find(s_prefs.getString(d.name).c_str(), s) ? s : defaultValue(i);
    }
    return defaultValue(i);
  }
  const int32_t v{s_prefs.getInt(d.name, d.def)};
  return (v < d.min || v > d.max) ? d.def : v;  // guard against a corrupt value
}

bool parseValue(const Def& d, const char* text, int32_t& out) {
  if (d.kind == Kind::SOUND) {
    uint8_t s;
    if (!Sounds::find(text, s)) return false;
    out = s;
    return true;
  }
  if (d.kind == Kind::ONOFF) {
    if (strcmp(text, "on") == 0  || strcmp(text, "1") == 0) { out = 1; return true; }
    if (strcmp(text, "off") == 0 || strcmp(text, "0") == 0) { out = 0; return true; }
    return false;
  }
  char* end;
  const long v{strtol(text, &end, 10)};
  if (end == text || *end != '\0' || v < d.min || v > d.max) return false;
  out = (int32_t)v;
  return true;
}

}  // namespace

namespace Settings {

bool begin() {
  s_prefs.begin(SETTINGS_NAMESPACE, false);
  // A missing hash counts as different: saved by firmware from before it
  const bool reset{!s_prefs.isKey(DEFAULTS_HASH_KEY) ||
                   s_prefs.getUInt(DEFAULTS_HASH_KEY) != defaultsHash()};
  if (reset) clearSaved();
  for (size_t i{0}; i < COUNT; i++) s_values[i] = loadValue(i);
  s_prefs.end();
  return reset;
}

int32_t get(Id id) { return s_values[id]; }

bool find(const char* name, Id& id) {
  for (size_t i{0}; i < COUNT; i++) {
    if (strcmp(name, DEFS[i].name) == 0) {
      id = (Id)i;
      return true;
    }
  }
  return false;
}

bool set(const char* name, const char* value, String& err) {
  Id id;
  if (find(name, id)) {
    const size_t i{id};
    const Def& d{DEFS[i]};
    int32_t v;
    if (!parseValue(d, value, v)) {
      if (d.kind == Kind::SOUND) {
        err = "Use one of: " + Sounds::list() + ".";
      } else if (d.kind == Kind::ONOFF) {
        err = "Use on or off.";
      } else {
        err = String("Use a whole number from ") + d.min + " to " + d.max + ".";
      }
      return false;
    }
    s_values[i] = v;
    s_prefs.begin(SETTINGS_NAMESPACE, false);
    if (d.kind == Kind::SOUND) {
      s_prefs.putString(d.name, Sounds::name((uint8_t)v));
    } else {
      s_prefs.putInt(d.name, v);
    }
    s_prefs.end();
    return true;
  }
  err = String("Unknown setting '") + name + "'. Type 'settings' for the list.";
  return false;
}

void restoreDefaults() {
  for (size_t i{0}; i < COUNT; i++) s_values[i] = defaultValue(i);
  s_prefs.begin(SETTINGS_NAMESPACE, false);
  clearSaved();
  s_prefs.end();
}

const char* name(Id id) { return DEFS[id].name; }
const char* help(Id id) { return DEFS[id].help; }
bool isDefault(Id id) { return s_values[id] == defaultValue(id); }

String valueText(Id id) {
  const Def& d{DEFS[id]};
  const int32_t v{s_values[id]};
  if (d.kind == Kind::SOUND) return Sounds::name((uint8_t)v);
  if (d.kind == Kind::ONOFF) return v ? "on" : "off";
  String s{v};
  if (d.unit[0]) {
    s += ' ';
    s += d.unit;
  }
  return s;
}

}  // namespace Settings

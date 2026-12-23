#!/bin/sh
# Give a box its ears and voice: whisper.cpp for spoken questions, Piper for spoken answers.
# Run after setup_box.sh, from the same checkout, on a machine with internet:
#
#   sudo scripts/box_install_voice.sh
#
# Run on 23 December 2026 on the AWS build machine (Debian 12, Graviton3, 4 cores). Choices,
# all from that day's runs (3-second questions, language detection on):
# - whisper.cpp built WITHOUT SVE on arm64: its SVE code was 2.4x slower there. A Raspberry
#   Pi 5 has no SVE anyway.
# - Whisper "small", quantised to q8_0: 4.2 s a question; got Arabic right where "base" did
#   not. Unquantised small took 38 s, q5_1 was slower than q8_0.
# - Silero voice-activity detection: without it, 3 s of silence was heard as "you" and
#   noise as a line of Georgian letters, and either would have become a question.
# - Piper with the one licence-cleared voice, English (docs/TTS.md): 30 s of speech in 4.3 s.
#
# Settings: LIBRARY (default /library), WHISPER_MODEL (medium from 8 GB, else small), OWNER.
set -eu

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
HERE="$(cd "$(dirname "$0")/.." && pwd)"
LIBRARY="${LIBRARY:-/library}"
# Medium heard short Vietnamese right where small did not (6.5 s against 2.3 s a question on
# the build machine), and needs about 1 GB more: it is the default from 8 GB of memory up.
memory_kb="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)"
if [ "${memory_kb:-0}" -ge 7500000 ]; then default_whisper=medium; else default_whisper=small; fi
WHISPER_MODEL="${WHISPER_MODEL:-$default_whisper}"
OWNER="${OWNER:-villagewell}"
INSTALL=/opt/village-well
WHISPER_COMMIT=c331e9c
PIPER_VERSION=1.9.2
MODELS="$LIBRARY/models/whisper"
VOICES="$LIBRARY/voices"
HF=https://huggingface.co

export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq git cmake build-essential ffmpeg python3-venv >/dev/null

# whisper.cpp, built once into /opt.
if [ ! -x "$INSTALL/whisper/bin/whisper-cli" ]; then
  src="$(mktemp -d)"
  git clone -q https://github.com/ggml-org/whisper.cpp "$src"
  git -C "$src" checkout -q "$WHISPER_COMMIT"
  arch_flags=""
  [ "$(uname -m)" = aarch64 ] && arch_flags="-DGGML_NATIVE=OFF -DGGML_CPU_ARM_ARCH=armv8.2-a+dotprod+fp16"
  # shellcheck disable=SC2086
  cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$INSTALL/whisper" \
    -DCMAKE_INSTALL_RPATH="$INSTALL/whisper/lib" $arch_flags >/dev/null
  cmake --build "$src/build" -j "$(nproc)" --target whisper-cli whisper-quantize >/dev/null
  mkdir -p "$INSTALL/whisper/bin" "$INSTALL/whisper/lib"
  cp "$src"/build/bin/whisper-cli "$src"/build/bin/whisper-quantize "$INSTALL/whisper/bin/"
  find "$src/build" -name '*.so*' -exec cp -P {} "$INSTALL/whisper/lib/" \;
  rm -rf "$src"
fi
export LD_LIBRARY_PATH="$INSTALL/whisper/lib"

# The Whisper model, quantised, and the voice-activity model.
mkdir -p "$MODELS" "$VOICES"
model="$MODELS/ggml-$WHISPER_MODEL-q8_0.bin"
if [ ! -s "$model" ]; then
  curl -sSfL -o "$MODELS/ggml-$WHISPER_MODEL.bin" "$HF/ggerganov/whisper.cpp/resolve/main/ggml-$WHISPER_MODEL.bin"
  "$INSTALL/whisper/bin/whisper-quantize" "$MODELS/ggml-$WHISPER_MODEL.bin" "$model" q8_0 >/dev/null
  rm "$MODELS/ggml-$WHISPER_MODEL.bin"
fi
vad="$MODELS/ggml-silero-v5.1.2.bin"
[ -s "$vad" ] || curl -sSfL -o "$vad" "$HF/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin"

# Piper and the one reviewed voice, checked against the file measured in August.
[ -x "$INSTALL/piper/bin/piper" ] || {
  python3 -m venv "$INSTALL/piper"
  "$INSTALL/piper/bin/pip" install -q --retries 10 --timeout 60 "piper-tts==$PIPER_VERSION"
}
voice="$VOICES/en_US-ljspeech-medium.onnx"
if ! echo "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22  $voice" | sha256sum -c --status 2>/dev/null; then
  curl -sSfL -o "$voice" "$HF/rhasspy/piper-voices/resolve/main/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx"
  echo "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22  $voice" | sha256sum -c --quiet
fi
cp "$HERE/measurements/piper-en-us-ljspeech-medium/en_US-ljspeech-medium.onnx.json" "$voice.json"

# Two commands without spaces, because systemd splits WEB_ARGS on every space.
mkdir -p "$INSTALL/bin"
cat > "$INSTALL/bin/listen" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH=$INSTALL/whisper/lib
exec python3 $INSTALL/scripts/hub_listen.py --whisper $INSTALL/whisper/bin/whisper-cli \\
  --model $model --vad-model $vad --threads $(nproc) "\$@"
EOF
cat > "$INSTALL/bin/speak" <<EOF
#!/bin/sh
exec python3 $INSTALL/scripts/hub_speak.py --piper $INSTALL/piper/bin/piper --voice en=$voice "\$@"
EOF
chmod 755 "$INSTALL/bin/listen" "$INSTALL/bin/speak"
mkdir -p "$INSTALL/scripts"
cp "$HERE/scripts/hub_listen.py" "$HERE/scripts/hub_speak.py" "$INSTALL/scripts/"
chown -R "$OWNER" "$MODELS" "$VOICES" 2>/dev/null || true

# Point the web service at them, unless someone has already set its extra arguments.
env_file=/etc/village-well/web.env
voice_args="--listen-command $INSTALL/bin/listen --speak-command $INSTALL/bin/speak --speak-languages en"
if [ -f "$env_file" ] && grep -qx 'WEB_ARGS=' "$env_file"; then
  echo "WEB_ARGS=$voice_args" > "$env_file"
  systemctl restart village-well-web.service || true
else
  echo "web.env already has WEB_ARGS; add: $voice_args"
fi
echo "voice installed: $model, $voice"

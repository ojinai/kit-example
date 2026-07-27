# Live-mic example

Microphone → speech-to-text → LLM → text-to-speech → **your local avatar** → window + speakers.

```bash
cp ../../.env.example ../../.env      # add DEEPGRAM_KEY, GROQ_API_KEY, ELEVENLABS_API_KEY
pip install -r requirements.txt
python bot.py
```

System libraries for the microphone and window:

| | |
|---|---|
| Debian/Ubuntu | `sudo apt install portaudio19-dev python3-tk` |
| Arch | `sudo pacman -S portaudio tk` |

## Swapping providers

Only the **avatar** is Ojin and local. The speech stack is cloud because that is what we run in
production — but each piece is a standard [pipecat](https://github.com/pipecat-ai/pipecat)
service. To use your own (including self-hosted), replace the matching function in `bot.py`:

| Function | Currently | Replace with |
|---|---|---|
| `create_stt()` | Deepgram | any `pipecat.services.*.stt` service |
| `create_llm()` | Groq | any `pipecat.services.*.llm` service |
| `create_tts()` | ElevenLabs | any `pipecat.services.*.tts` service |

The avatar accepts whatever audio the TTS produces, so nothing else changes.

## Options

| Env | Default | Meaning |
|---|---|---|
| `OJIN_CONFIG_ID` | `sample.png` | face to drive (filename in `../../avatars`) |
| `OJIN_WS_URL` | `ws://localhost:8000/realtime` | where the container is |
| `AVATAR_FRAME_SIZE` | `1024` | window size; matches the avatar's output |
| `ELEVENLABS_VOICE_ID` | Rachel | any ElevenLabs voice id |
| `SYSTEM_PROMPT` | friendly assistant | the persona's instructions |

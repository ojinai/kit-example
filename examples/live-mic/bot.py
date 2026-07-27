"""Talk to the avatar with your microphone and watch it answer in a window.

Microphone -> speech-to-text -> LLM -> text-to-speech -> your local avatar container ->
video in a Tk window + audio out of your speakers. No browser, no cloud avatar: the face is
rendered by the container on your own GPU.

The SPEECH stack is cloud, and is the one part that needs accounts. We use Deepgram (STT),
Groq (LLM) and ElevenLabs (TTS) because that is what we run in production — they are ordinary
pipecat services and you can swap any of them for your own provider (including self-hosted)
by replacing the corresponding `create_*` call below. Only the avatar is Ojin.

Prereqs:
  - the container running (docker compose up avatar) with a face in ../../avatars
  - .env with DEEPGRAM_KEY, GROQ_API_KEY, ELEVENLABS_API_KEY   (cp ../../.env.example ../../.env)
  - a microphone and a display
  - system libs for mic + window:
      Debian/Ubuntu: sudo apt install portaudio19-dev python3-tk
      Arch:          sudo pacman -S portaudio tk

Run:
  pip install -r requirements.txt
  python bot.py
  OJIN_CONFIG_ID=myface.png python bot.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tkinter as tk

from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
from pipecat.services.groq.llm import GroqLLMService
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams
from pipecat.transports.local.tk import TkLocalTransport, TkTransportParams
from pipecat_ojin import OjinVideoService, OjinVideoSettings

# .env from this folder or the repo root, so `cp .env.example .env` at either level works.
load_dotenv(override=True)
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", "..", ".env"), override=False)

# The STV per-session trace tries to write to a container-only path; off by default here.
os.environ.setdefault("OJIN_STV_SESSION_TRACE", "0")

logger.remove()
logger.add(sys.stderr, level=os.getenv("LOG_LEVEL", "INFO"))

WS_URL = os.environ.get("OJIN_WS_URL", "ws://localhost:8000/realtime")
CONFIG_ID = os.environ.get("OJIN_CONFIG_ID", "sample.png")
# The container runs in local mode and accepts any key; this is a placeholder, not a secret.
OJIN_API_KEY = os.environ.get("OJIN_API_KEY", "local")

# The avatar streams 1024x1024 (the 2x upscaler is on by default); match the window to it.
FRAME = int(os.environ.get("AVATAR_FRAME_SIZE", "1024"))

SYSTEM_PROMPT = os.environ.get(
    "SYSTEM_PROMPT",
    "You are a friendly avatar assistant. Keep replies short and conversational.",
)


def _require(name: str) -> str:
    """Fetch a required API key, or exit with a pointer to the .env."""
    value = os.environ.get(name)
    if not value:
        sys.exit(
            f"\n  {name} is not set.\n"
            "  This example uses cloud speech services. Copy the template and fill it in:\n"
            "      cp ../../.env.example ../../.env\n"
            "  (Only the avatar is local — see the module docstring to swap providers.)\n"
        )
    return value


def create_stt() -> DeepgramSTTService:
    """Speech-to-text. Swap this for your own STT provider if you prefer."""
    return DeepgramSTTService(api_key=_require("DEEPGRAM_KEY"))


def create_llm() -> GroqLLMService:
    """The conversational model. Swap for OpenAI/Anthropic/a local model as you like."""
    return GroqLLMService(
        api_key=_require("GROQ_API_KEY"),
        settings=GroqLLMService.Settings(
            model=os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
        ),
    )


def create_tts() -> ElevenLabsTTSService:
    """Text-to-speech. Swap for your own TTS; the avatar just needs an audio stream."""
    return ElevenLabsTTSService(
        api_key=_require("ELEVENLABS_API_KEY"),
        # ElevenLabs needs a real voice id; this is a premade one (Rachel).
        voice_id=os.environ.get("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
    )


def create_avatar() -> OjinVideoService:
    """The avatar — the only piece that talks to your local container."""
    return OjinVideoService(
        OjinVideoSettings(api_key=OJIN_API_KEY, config_id=CONFIG_ID, ws_url=WS_URL)
    )


async def main() -> None:
    logger.info("Local avatar bot: config_id={} ws_url={}", CONFIG_ID, WS_URL)

    tk_root = tk.Tk()
    tk_root.title("Ojin Avatar — local")
    tk_root.geometry(f"{FRAME}x{FRAME}")
    # Map + raise the window NOW: once the pipeline is busy with audio the first draw can be
    # missed, and the window would never appear.
    tk_root.lift()
    tk_root.attributes("-topmost", True)
    tk_root.after_idle(tk_root.attributes, "-topmost", False)
    tk_root.update()

    # The Tk transport renders video AND plays the avatar's audio; LocalAudioTransport is
    # microphone input only.
    tk_transport = TkLocalTransport(
        tk_root,
        TkTransportParams(
            audio_out_enabled=True,
            video_out_enabled=True,
            video_out_is_live=True,
            video_out_width=FRAME,
            video_out_height=FRAME,
        ),
    )
    audio_transport = LocalAudioTransport(
        LocalAudioTransportParams(
            audio_in_enabled=True,
            audio_out_enabled=False,
            vad_analyzer=SileroVADAnalyzer(),
        )
    )

    context = LLMContext([{"role": "system", "content": SYSTEM_PROMPT}])
    aggregator = LLMContextAggregatorPair(context)

    pipeline = Pipeline(
        [
            audio_transport.input(),  # microphone
            create_stt(),  # speech -> text
            aggregator.user(),
            create_llm(),  # text -> reply
            create_tts(),  # reply -> speech
            create_avatar(),  # speech -> lip-synced avatar A/V (local container)
            tk_transport.output(),  # avatar video -> window
            audio_transport.output(),  # avatar audio -> speaker
            aggregator.assistant(),
        ]
    )

    task = PipelineTask(
        pipeline,
        params=PipelineParams(enable_metrics=True, allow_interruptions=True),
    )

    def on_closing() -> None:
        asyncio.get_event_loop().create_task(task.cancel())

    tk_root.protocol("WM_DELETE_WINDOW", on_closing)

    # asyncio owns the loop, so Tk's own mainloop() can't run; pump it from a task instead.
    async def pump_tk() -> None:
        while True:
            try:
                tk_root.update()
            except tk.TclError:
                break  # window destroyed
            await asyncio.sleep(0.01)

    pump = asyncio.create_task(pump_tk())
    runner = PipelineRunner(handle_sigint=False)
    try:
        await runner.run(task)
    except asyncio.CancelledError:
        pass
    finally:
        pump.cancel()


if __name__ == "__main__":
    asyncio.run(main())

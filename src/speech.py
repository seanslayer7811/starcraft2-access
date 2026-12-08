"""Speech through NVDA, or the Windows voice (SAPI) when NVDA is not running.

Everything spoken is also written to the log with the SPOKEN prefix.
"""
import ctypes
import threading

from log import log

import paths

_NVDA_PATH = paths.resource("nvda", "nvdaControllerClient.dll")

_nvda = None
try:
    _nvda = ctypes.WinDLL(_NVDA_PATH)
    _nvda.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
    _nvda.nvdaController_speakText.restype = ctypes.c_ulong
    _nvda.nvdaController_cancelSpeech.restype = ctypes.c_ulong
    _nvda.nvdaController_testIfRunning.restype = ctypes.c_ulong
except OSError as e:
    log(f"NVDA client not loaded: {e}")
    _nvda = None

_sapi_local = threading.local()


def _sapi():
    voice = getattr(_sapi_local, "voice", None)
    if voice is None:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        _sapi_local.voice = voice
    return voice


def _nvda_running():
    return _nvda is not None and _nvda.nvdaController_testIfRunning() == 0


def speak(text, interrupt=True):
    text = (text or "").strip()
    if not text:
        return
    log(f"SPOKEN {text}")
    if _nvda_running():
        if interrupt:
            _nvda.nvdaController_cancelSpeech()
        _nvda.nvdaController_speakText(text)
        return
    try:
        # SVSFlagsAsync = 1, SVSFPurgeBeforeSpeak = 2
        _sapi().Speak(text, 1 | (2 if interrupt else 0))
    except Exception as e:
        log(f"SAPI failed: {e}")


def silence():
    if _nvda_running():
        _nvda.nvdaController_cancelSpeech()

# Third-party notices for SimulTransOverlay

SimulTransOverlay's own code is licensed under MITNC-1.0 (`LicenseRef-MITNC-1.0`).
Each third-party component retains its upstream copyright and terms. The inventory
below describes the tested Windows environment. Check the files actually present
in a binary distribution, including the native libraries loaded by Python extensions.

## Runtime and packaging

| Component | Attribution and license |
| --- | --- |
| CPython | [Python Software Foundation and contributors](https://docs.python.org/3/license.html). See the interpreter's LICENSE.txt for the PSF license and incorporated software. |
| PySide6 Essentials, Shiboken6 and Qt | [The Qt Company and contributors](https://doc.qt.io/qtforpython-6/licenses.html). The binding wheels declare LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only. Check the licenses of each Qt module and plugin separately. |
| PyAudioWPatch | [S0D3S](https://github.com/s0d3s/PyAudioWPatch), 2022, Apache-2.0. Derived from [PyAudio](https://people.csail.mit.edu/hubert/pyaudio/) by Hubert Pham (MIT) and uses [PortAudio](https://portaudio.com/license.html) by Ross Bencina, Phil Burk and contributors (MIT-style). |
| NumPy | NumPy Developers, BSD-3-Clause. See the wheel's LICENSE.txt for OpenBLAS and other included software. |
| PyAV | [PyAV contributors](https://github.com/PyAV-Org/PyAV), BSD-3-Clause for the Python bindings. See the separate codec notes below. |
| faster-whisper | [SYSTRAN](https://github.com/SYSTRAN/faster-whisper/tree/v1.2.1), 2023, MIT. Includes the Silero VAD model listed below. |
| CTranslate2 | [SYSTRAN and The OpenNMT Authors](https://github.com/OpenNMT/CTranslate2/blob/v4.9.4/LICENSE), MIT. Check any packaged NVIDIA cuDNN and Intel OpenMP DLLs separately. |
| ONNX Runtime | Microsoft, MIT. See the wheel's LICENSE and ThirdPartyNotices.txt. |
| Hugging Face Hub, [Tokenizers](https://github.com/huggingface/tokenizers/blob/v0.23.3/LICENSE), [SentencePiece](https://github.com/google/sentencepiece/blob/v0.2.3/LICENSE), Requests | Hugging Face, Google and Requests contributors respectively, [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0). Preserve Requests' NOTICE. |
| PyYAML, psutil, HTTPX | Ingy döt Net and Kirill Simonov (MIT), Jay Loden, Dave Daeschler and Giampaolo Rodola (BSD-3-Clause), Encode OSS Ltd (BSD-3-Clause). |
| PyInstaller bootloader | [PyInstaller developers](https://pyinstaller.org/en/stable/license.html), GPL-2.0-or-later with a special exception for bundled programs. See COPYING.txt. |

### Native library checks before distributing a build

- For an LGPL Qt build, include the applicable [LGPLv3](https://www.gnu.org/licenses/lgpl-3.0.html) and [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html) texts, preserve the ability to replace shared libraries and provide the required corresponding source or offer. Match [Qt sources](https://download.qt.io/archive/qt/6.10/6.10.3/) to the actual build, including changes. The commercial reference file in the tested wheels does not grant a commercial license.
- PyAV 16.1.0 for Windows includes FFmpeg 8.0.1. Its `avcodec_license()` reports LGPL v3 or later. Its configuration also enables x264, [x265](https://www.x265.org/) and [OpenH264](https://github.com/cisco/openh264/blob/master/LICENSE), with corresponding DLLs in `av.libs`. Review [FFmpeg's licensing guidance](https://ffmpeg.org/legal.html) and the terms of each linked codec, including GPL or commercial conditions. The FFmpeg runtime label alone cannot establish redistribution rights for the complete set.
- See `third-party/runtime-notices/` for the Intel OpenMP and NVIDIA cuDNN terms. Microsoft Visual C++ v14 x64 is a system prerequisite installed independently from [Microsoft](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist). These Windows packages exclude VC++ runtime libraries and installers, Windows API Set DLLs and the Universal CRT.
- Packaging changes in 1.1.1 affect three open-source extension copies. NumPy 2.2.6 (`_multiarray_umath` and `_pocketfft_umath`) and SentencePiece 0.2.3 (`_sentencepiece`) use the standard MSVCP140 and VCOMP140 import names in place of the private hashed names in their Windows wheels. The original licenses remain in `third-party/`.

## Model assets

- **Included with faster-whisper** — `silero_vad_v6.onnx`, copyright © 2020–present [Silero Team](https://github.com/snakers4/silero-vad/blob/master/LICENSE), MIT. This small voice-activity detector runs locally.
- **Speech recognition** — [OpenAI Whisper](https://github.com/openai/whisper/blob/main/LICENSE), copyright © 2022 OpenAI. SYSTRAN's converted [tiny](https://huggingface.co/Systran/faster-whisper-tiny), [base](https://huggingface.co/Systran/faster-whisper-base), [small](https://huggingface.co/Systran/faster-whisper-small) and [medium](https://huggingface.co/Systran/faster-whisper-medium) model cards each identify MIT.
- **Translation** — [Argos model inventory](https://community.libretranslate.com/t/model-licenses-for-argos-translate/2442) and [package index](https://github.com/argosopentech/argospm-index/blob/main/index.json). English → Chinese 1.9 and Chinese → English 1.9 are OPUS-MT models under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit to Jörg Tiedemann and Santhosh Thottingal, [OPUS-MT — Building open translation services for the World](https://aclanthology.org/2020.eamt-1.61/), EAMT 2020. Argos Open Tech lists its training work on Japanese → English 1.1 under [CC0](https://creativecommons.org/publicdomain/zero/1.0/). Its README credits OPUS, Wiktionary/Wiktextract, Stanza and other sources. We redistribute the selected inference files and original metadata without changing the weights. No Stanza weights are included.

The standard edition downloads recognition and translation weights to a separate model cache.
The offline edition includes the verified Whisper tiny and three Argos model directories
next to the executable. Its `third-party` directory includes the original Silero VAD
and Whisper license texts. Each Argos model's README and metadata are kept in its own
directory alongside the original inference files. For library source code, build
recipes and replacement instructions, see the [Windows source guide](https://github.com/luyi14-bits/SimulTransOverlay/blob/v1.1.1/docs/RELEASE-SOURCES.md) or the copy in `third-party/RELEASE-SOURCES.md`.
The offline collector supplements installed notices with six verbatim upstream
texts for matching versions. They cover [Qt for Python 6.10.3](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/LICENSES?h=v6.10.3)
(LGPLv3, GPLv3 and GPLv2), CTranslate2 4.9.4 (MIT), SentencePiece 0.2.3 and
Tokenizers 0.23.3 (Apache-2.0). See `upstream/` in the generated notices directory
and `inventory.json` for the corresponding source URLs and SHA-256 hashes.
Review native binaries and model terms separately before publishing binary packages.

# SimulTransOverlay 1.1.1 · Windows x64 组件源码

普通版和离线版使用相同的原生运行库。应用源码见 [v1.1.1](https://github.com/luyi14-bits/SimulTransOverlay/tree/v1.1.1)。MITNC-1.0 适用于项目自有代码。第三方组件分别沿用其上游许可，随包的 `THIRD-PARTY-LICENSES.md`、`third-party/inventory.json` 和 `third-party/upstream/` 提供署名、清单和许可文本。

## 图形界面

本应用动态使用 Qt 6.10.3 和 Qt for Python 6.10.3（PySide6 Essentials、Shiboken6）。Qt 开源组件的适用条款见 [Qt 许可说明](https://doc.qt.io/qt-6/licensing.html)及随包 LGPLv3、GPLv3 文本。

- [Qt 6.10.3 完整源码](https://download.qt.io/archive/qt/6.10/6.10.3/single/qt-everywhere-src-6.10.3.tar.xz) · [镜像和摘要](https://download.qt.io/archive/qt/6.10/6.10.3/single/qt-everywhere-src-6.10.3.tar.xz.mirrorlist)
- [PySide6 与 Shiboken6 6.10.3 源码](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.3-src/pyside-setup-everywhere-src-6.10.3.tar.xz) · [构建说明](https://doc.qt.io/qtforpython-6/building_from_source/index.html)

## 媒体处理

本应用通过 [PyAV 16.1.0](https://github.com/PyAV-Org/PyAV/tree/v16.1.0) 调用 FFmpeg 8.0.1 的共享库。[PyAV 构建清单](https://github.com/PyAV-Org/PyAV/blob/v16.1.0/scripts/ffmpeg-latest.json)指定了 [pyav-ffmpeg 8.0.1-3](https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.0.1-3)。复现该构建时请同时获取上游构建脚本与补丁。

- [FFmpeg 8.0.1 源码](https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz) · [PyAV 构建脚本和补丁源码包](https://github.com/PyAV-Org/pyav-ffmpeg/archive/refs/tags/8.0.1-3.tar.gz) · [编译参数、各依赖的源码与校验值](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0.1-3/scripts/build-ffmpeg.py)
- [x264 32c3b801](https://code.videolan.org/videolan/x264/-/archive/32c3b801191522961102d4bea292cdb61068d0dd/x264-32c3b801191522961102d4bea292cdb61068d0dd.tar.bz2) · [x265 4.1](https://bitbucket.org/multicoreware/x265_git/downloads/x265_4.1.tar.gz) · [OpenH264 2.6.0](https://github.com/cisco/openh264/archive/refs/tags/v2.6.0.tar.gz)
- [其余编解码器版本表](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0.1-3/README.rst)包括 LAME 3.100、Ogg 1.3.6、Opus 1.6、Speex 1.2.1、Vorbis 1.3.7、AOM 3.13.1、dav1d 1.5.3、SVT-AV1 3.1.2、VPX 1.15.2、WebP 1.5.0 和 OpenCORE AMR 0.1.6。
- 上游 [FFmpeg 配置补丁](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0.1-3/patches/ffmpeg.patch)调整了 x264、x265 的构建分类。编解码器各自的许可仍适用，详见 [FFmpeg 许可说明](https://ffmpeg.org/legal.html)、[x264](https://www.videolan.org/developers/x264.html)、[x265](https://www.x265.org/) 与 [OpenH264](https://github.com/cisco/openh264/blob/v2.6.0/LICENSE)。

## 替换共享库

退出应用并备份解压目录。使用相同架构、兼容 ABI 的自编译库，保留原文件名及目录结构。Qt 库和插件位于 `_internal/PySide6/`，Shiboken 位于 `_internal/shiboken6/`，FFmpeg 和编解码器位于 `_internal/av.libs/`。PyAV 的 DLL 带有文件名后缀，需要与导入表一致。也可在源码构建环境中安装自编译 wheel，再运行项目根目录的 `build_release.ps1` 生成新目录包。LGPL 所允许的修改、替换和为调试这些修改而进行的逆向工程不受本应用自身许可限制。

## Windows 运行库

本项目不随应用分发 Microsoft Visual C++ 运行库、其安装程序或 Windows UCRT 与 API Set 副本。外层启动器使用 Windows 10/11 系统的 .NET Framework 4.x，检查系统目录中的六个 x64 运行库文件。需要升级时由用户从[微软官方渠道](https://learn.microsoft.com/zh-cn/cpp/windows/latest-supported-vc-redist)安装 v14 x64 运行库。最低版本 14.51.36231 是本构建的兼容性门槛。

为了使用标准系统库名，打包过程用 [delvewheel 1.13.4](https://pypi.org/project/delvewheel/1.13.4/) 还原 [NumPy 2.2.6](https://github.com/numpy/numpy/tree/v2.2.6) 的 `_multiarray_umath`、`_pocketfft_umath` 和 [SentencePiece 0.2.3](https://github.com/google/sentencepiece/tree/v0.2.3) 的 `_sentencepiece` 对 MSVCP140 和 VCOMP140 的依赖名称。只调整这三个开源扩展的构建副本，保留原许可。详见[打包处理](https://github.com/luyi14-bits/SimulTransOverlay/blob/v1.1.1/scripts/stage_windows.py)与[成品检查](https://github.com/luyi14-bits/SimulTransOverlay/blob/v1.1.1/scripts/audit_windows_bundle.py)。

两个版本的 `third-party/runtime-notices/` 均包含 Intel OpenMP 2025.3.0 及 NVIDIA cuDNN 9.10.2.21 的声明、运行库摘要和 [Microsoft Visual C++ 运行库说明](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files)。请参阅 [NVIDIA 9.10.2 分发补充条款](https://docs.nvidia.com/deeplearning/cudnn/backend/v9.10.2/reference/eula.html) 与 [Intel OpenMP 对应版本](https://pypi.org/project/intel-openmp/2025.3.0/)。默认选择 CPU，不需要另行安装 CUDA。

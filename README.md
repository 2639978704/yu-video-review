# yu-video-review

把已获授权的本地视频按两分钟分段，核对解码时间戳，提取基准帧及画面变化点，统计字幕覆盖和缺口。OCR 观察点不等于连续字幕，数字差异需要人工复核。

使用 Python 3.11+，自行安装 NumPy、OpenCV（cv2），并将 FFmpeg、ffprobe 加入 PATH。OCR 另需 rapidocr-onnxruntime；离线语音转写另需 faster-whisper 和自行核验的本地 small 模型。依赖、模型和素材均不随仓提供，分别适用各自许可。

```sh
python review.py demo.mp4 --ocr off --no-asr
python brief.py "运行编号" --at 30
python -m unittest test_review test_evidence
```

将 demo.mp4 换成自己的文件，第二步填入首步输出的编号。测试含模拟转写，需安装 faster-whisper，但无需模型。工具不下载视频。输出位于 evidence/runs/，可包含原文、画面等私有数据，仅供本地使用，请勿分享或提交。

MIT · 仅适用于仓内代码。

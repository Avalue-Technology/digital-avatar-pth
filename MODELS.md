# First-install model inventory

The devices and model IDs below were recorded from the running Ubuntu demo and are set in [deployment.json](app/deployment.json). Keep Internet access through startup, provisioning, and the spoken acceptance tests. Some downloads are lazy and are triggered by an actual request.

| Service | Source and artifact | Device |
| --- | --- | --- |
| Text Generation | [OpenVINO/Qwen3.5-4B-int4-ov at `d481b7f`](https://huggingface.co/OpenVINO/Qwen3.5-4B-int4-ov/tree/d481b7fd22e6d2cfedef12e534973dbb3f32c690), OpenVINO IR | GPU |
| Embeddings | [OpenVINO/Qwen3-Embedding-0.6B-int8-ov](https://huggingface.co/OpenVINO/Qwen3-Embedding-0.6B-int8-ov), OpenVINO IR | GPU |
| Reranker | [gpustack/bge-reranker-v2-m3-GGUF](https://huggingface.co/gpustack/bge-reranker-v2-m3-GGUF), `bge-reranker-v2-m3-Q8_0.gguf` via llama.cpp | GPU.0 |
| Speech to Text | [openai/whisper-medium](https://huggingface.co/openai/whisper-medium/tree/abdf7c39ab9d0397620ccaea8974cc764cd0953e), recorded source revision `abdf7c39ab9d0397620ccaea8974cc764cd0953e`, converted at startup. Open Model Zoo noise suppression may also be fetched by STT. | GPU |
| Text to Speech | [hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), OpenVINO conversion and required `af_heart` and `zf_xiaoxiao` voice assets | CPU |
| Lip Sync | [Linly-Talker model repository](https://huggingface.co/Kedreamix/Linly-Talker/tree/de2ee105d8fbe279e973b79db24009e803845b2f), recorded source revision `de2ee105d8fbe279e973b79db24009e803845b2f`, path `checkpoints/wav2lipv2.pth`, plus Wav2Lip face detection. The worker can fetch RIFE assets when frame interpolation is required. | NPU |
| Wake Word Detection | [openWakeWord v0.5.1](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1), `alexa_v0.1.onnx` and runtime detection features | CPU |
| VectorDB | Rebuilds the indexes from the scenario documents through the embedding service | CPU |

The source Ubuntu machine's Qwen3.5 model matches the 23 files in the [SHA-256 manifest](scripts/qwen35-4b-int4.sha256). `install-app.sh` fetches this revision before the first bootstrap. If a file is unavailable, the installer tries the pinned [early OpenVINO INT8-named repository](https://huggingface.co/OpenVINO/Qwen3.5-4B-int8-ov/tree/afd35214d0423cfe4292136c5d81bcf909bb0e16) and then the pinned [community mirror](https://huggingface.co/jermalk/qwen3.5-4b-int4-ov/tree/4bec6444e890870fc7e8acacd7e0214c9b237a1a). All three snapshots provide identical contents for the 23 model files, including the INT4 weights.

The installer uses OVMS to generate `graph.pbtxt` and places the verified model under `app/models/multiserve/text-generation/OV/text_generation/OpenVINO/Qwen3.5-4B-int4-ov/`. On an existing installation, run `bash scripts/install-qwen35-model.sh` to verify and reuse the copied model. To test a fresh download alongside it, run `bash scripts/install-qwen35-model.sh "$(mktemp -d "$HOME/qwen35-download-test.XXXXXX")"` from the repository root. The model files total about 3.5 GB. The remaining worker downloaders may follow their upstream defaults.

The upstream [Wav2Lip license](https://github.com/Rudrabha/Wav2Lip#license-and-citation) restricts the public implementation and pretrained models to personal, research, or non-commercial use. Review the applicable code, weight, video, and document permissions before commercial use or redistributing those assets.

# First-install model inventory

The devices and model IDs below were recorded from the running Ubuntu demo and are set in [deployment.json](app/deployment.json). Keep Internet access through startup, provisioning, and the spoken acceptance tests. Some downloads are lazy and are triggered by an actual request.

| Service | Source and artifact | Device |
| --- | --- | --- |
| Text Generation | [OpenVINO/Qwen3.5-4B-int4-ov](https://huggingface.co/OpenVINO/Qwen3.5-4B-int4-ov), OpenVINO IR | GPU |
| Embeddings | [OpenVINO/Qwen3-Embedding-0.6B-int8-ov](https://huggingface.co/OpenVINO/Qwen3-Embedding-0.6B-int8-ov), OpenVINO IR | GPU |
| Reranker | [gpustack/bge-reranker-v2-m3-GGUF](https://huggingface.co/gpustack/bge-reranker-v2-m3-GGUF), `bge-reranker-v2-m3-Q8_0.gguf` via llama.cpp | GPU.0 |
| Speech to Text | [openai/whisper-medium](https://huggingface.co/openai/whisper-medium/tree/abdf7c39ab9d0397620ccaea8974cc764cd0953e), recorded source revision `abdf7c39ab9d0397620ccaea8974cc764cd0953e`, converted at startup. Open Model Zoo noise suppression may also be fetched by STT. | GPU |
| Text to Speech | [hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), OpenVINO conversion and required `af_heart` and `zf_xiaoxiao` voice assets | CPU |
| Lip Sync | [Linly-Talker model repository](https://huggingface.co/Kedreamix/Linly-Talker/tree/de2ee105d8fbe279e973b79db24009e803845b2f), recorded source revision `de2ee105d8fbe279e973b79db24009e803845b2f`, path `checkpoints/wav2lipv2.pth`, plus Wav2Lip face detection. The worker can fetch RIFE assets when frame interpolation is required. | NPU |
| Wake Word Detection | [openWakeWord v0.5.1](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1), `alexa_v0.1.onnx` and runtime detection features | CPU |
| VectorDB | Rebuilds the indexes from the scenario documents through the embedding service | CPU |

The archived Ubuntu build used OpenVINO 2026.2.x. The [current Qwen3.5 model card](https://huggingface.co/OpenVINO/Qwen3.5-4B-int4-ov#compatibility) lists newer runtime requirements. The exact revision of the working local Qwen3.5 IR was absent from the source export. Verify a compatible artifact on the target before assigning a release version. If the current hub revision fails, the original validated local model directory is the preferred reference. The manifest records observed revisions where present. Several worker downloaders follow upstream defaults, so the online bootstrap alone does not guarantee byte-for-byte model reproduction.

The source machine's Qwen3.5 IR is under `app/models/multiserve/text-generation/OV/text_generation/OpenVINO/Qwen3.5-4B-int4-ov/`, relative to the installed Demo Studio parent as packaged here. For an exact restore, preserve the full model subdirectory and its tokenizer/configuration files as a separate local artifact. Install it at the same relative path before the online bootstrap so multiserve can discover it with its existing model inventory endpoint.

The upstream [Wav2Lip license](https://github.com/Rudrabha/Wav2Lip#license-and-citation) restricts the public implementation and pretrained models to personal, research, or non-commercial use. Review the applicable code, weight, video, and document permissions before commercial use or redistributing those assets.

"""ADK + Claude Report Agent Service - Entry Point"""
import os
import uvicorn

# Set environment variables for Google Cloud / Vertex AI
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", "blueaitech")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "True")

from conf import config


def main():
    uvicorn.run(
        "src.app:app",
        host=config.service_host,
        port=config.service_port,
        reload=(config.runtime_mode == "develop"),
    )


if __name__ == "__main__":
    main()

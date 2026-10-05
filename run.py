"""Start locally: python run.py. Does not open public network listeners."""
import argparse
import uvicorn

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    uvicorn.run("lotte_ax.api:app", host="127.0.0.1", port=args.port, log_level="info")

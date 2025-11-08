import argparse
import json
import socket
import threading
import time
from typing import Optional, Tuple

import cv2
import numpy as np
import requests
from ultralytics import YOLO


def iter_mjpeg_frames(url: str,
                      connect_timeout: float = 3.0,
                      read_timeout: float = 10.0,
                      max_buffer_bytes: int = 5 * 1024 * 1024,
                      chunk_size: int = 4096,
                      user_agent: str = "YOLO-MJPEG-Client/1.0",
                      auth: Optional[tuple] = None):
    """
    Yields decoded BGR frames from an MJPEG HTTP stream.

    - Uses JPEG SOI/EOI markers to delimit frames.
    - Enforces a max buffer size to avoid unbounded growth on malformed streams.
    - Reconnects on network errors with exponential backoff (handled by caller).
    """
    session = requests.Session()
    headers = {"User-Agent": user_agent}
    with session.get(url, stream=True, timeout=(connect_timeout, read_timeout), headers=headers, auth=auth) as resp:
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} from stream URL {url}")
        ctype = resp.headers.get("Content-Type", "")
        # Not all servers set multipart/x-mixed-replace; continue anyway but log
        if "multipart" not in ctype and "jpeg" not in ctype:
            print(f"[warn] Unexpected Content-Type: {ctype}. Continuing to parse JPEG markers.")

        bytes_data = bytearray()
        for chunk in resp.iter_content(chunk_size=chunk_size):
            if not chunk:
                continue
            bytes_data.extend(chunk)

            # Find JPEG SOI/EOI markers
            a = bytes_data.find(b"\xff\xd8")  # SOI
            b = bytes_data.find(b"\xff\xd9")  # EOI
            if a != -1 and b != -1 and b > a:
                jpg = bytes(bytes_data[a:b + 2])
                # Trim processed bytes
                del bytes_data[:b + 2]

                frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
                if frame is not None:
                    yield frame
                else:
                    # Decoding failed; skip this frame
                    continue

            # Prevent unbounded growth if markers are missing
            if len(bytes_data) > max_buffer_bytes:
                # Keep only the last 1 MB hoping it contains the next SOI
                del bytes_data[:-1024 * 1024]


def draw_fps(img: np.ndarray, fps: float) -> np.ndarray:
    out = img
    text = f"FPS: {fps:.1f}"
    cv2.putText(out, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2, cv2.LINE_AA)
    return out


class TelemetryStore:
    """Thread-safe store for latest telemetry packet."""
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: Optional[dict] = None

    def update(self, data: dict) -> None:
        with self._lock:
            self._data = data

    def get(self) -> Optional[dict]:
        with self._lock:
            return None if self._data is None else dict(self._data)


def telemetry_listener(bind_addr: str, port: int, store: TelemetryStore, stop_evt: threading.Event):
    """Listen for UDP JSON telemetry and write latest packet into store."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((bind_addr, port))
    sock.settimeout(1.0)
    print(f"[telemetry] Listening on UDP {bind_addr}:{port}")
    while not stop_evt.is_set():
        try:
            data, _ = sock.recvfrom(2048)
            try:
                obj = json.loads(data.decode("utf-8", errors="replace"))
                if isinstance(obj, dict):
                    store.update(obj)
            except json.JSONDecodeError:
                continue
        except socket.timeout:
            continue
        except OSError:
            break
    sock.close()


def draw_telemetry(img: np.ndarray, telemetry: Optional[dict]) -> np.ndarray:
    if not telemetry:
        return img
    out = img
    lines = []
    if "battery" in telemetry:
        try:
            batt = float(telemetry["battery"])
            lines.append(f"Battery: {batt:.0f}%")
        except Exception:
            lines.append(f"Battery: {telemetry['battery']}")
    if "status" in telemetry:
        lines.append(f"Status: {telemetry['status']}")
    if "temp_c" in telemetry:
        try:
            tc = float(telemetry["temp_c"])
            lines.append(f"CPU: {tc:.1f}C")
        except Exception:
            pass
    # Render below FPS line
    y = 60
    for line in lines:
        cv2.putText(out, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2, cv2.LINE_AA)
        y += 28
    return out


def main():
    parser = argparse.ArgumentParser(description="YOLOv8 on MJPEG stream with reconnection and FPS overlay")
    parser.add_argument("--url", type=str, default="http://raspberrypi.local:8000/?action=stream", help="MJPEG stream URL (mjpg-streamer default: http://<pi-ip>:8000/?action=stream)")
    parser.add_argument("--model", type=str, default="yolov8n.pt", help="Ultralytics model path or name")
    parser.add_argument("--imgsz", type=int, default=640, help="Inference image size (square)")
    parser.add_argument("--conf", type=float, default=0.25, help="Confidence threshold")
    parser.add_argument("--device", type=str, default=None, help="Inference device, e.g. 'cpu', 'cuda', 'cuda:0'")
    parser.add_argument("--frame-skip", type=int, default=1, help="Process every Nth frame (>=1)")
    parser.add_argument("--connect-timeout", type=float, default=3.0, help="HTTP connect timeout seconds")
    parser.add_argument("--read-timeout", type=float, default=10.0, help="HTTP read timeout seconds")
    parser.add_argument("--window", type=str, default="YOLOv8 Object Detection", help="Display window name")
    parser.add_argument("--auth-user", type=str, default=None, help="HTTP basic auth username (if mjpg-streamer secured)")
    parser.add_argument("--auth-pass", type=str, default=None, help="HTTP basic auth password (if mjpg-streamer secured)")
    parser.add_argument("--telemetry-bind", type=str, default="0.0.0.0", help="UDP bind address for telemetry listener")
    parser.add_argument("--telemetry-port", type=int, default=9999, help="UDP port for telemetry listener")

    args = parser.parse_args()

    # Load model
    model = YOLO(args.model)

    # Optional: fuse layers for slight speed-up
    try:
        model.fuse()
    except Exception:
        pass

    win_name = args.window
    cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)

    backoff = 1.0
    backoff_max = 10.0

    frame_idx = 0
    last_time: Optional[float] = None
    smoothed_fps: Optional[float] = None
    # Start telemetry listener thread BEFORE streaming loop
    tel_store = TelemetryStore()
    stop_evt = threading.Event()
    tel_thread = threading.Thread(target=telemetry_listener, args=(args.telemetry_bind, args.telemetry_port, tel_store, stop_evt), daemon=True)
    tel_thread.start()

    try:
        while True:
            try:
                # Prepare HTTP basic auth if provided
                http_auth: Optional[Tuple[str, str]] = None
                if args.auth_user is not None or args.auth_pass is not None:
                    user = args.auth_user or ""
                    pwd = args.auth_pass or ""
                    http_auth = (user, pwd)

                # Iterate frames from the stream; if generator ends, we reconnect
                for frame in iter_mjpeg_frames(
                    args.url,
                    connect_timeout=args.connect_timeout,
                    read_timeout=args.read_timeout,
                    auth=http_auth,
                ):
                    frame_idx += 1
                    inference_frame = frame  # placeholder for future resize logic

                    if args.frame_skip > 1 and (frame_idx % args.frame_skip) != 0:
                        cv2.imshow(win_name, frame)
                        if cv2.waitKey(1) & 0xFF == ord('q'):
                            raise KeyboardInterrupt()
                        continue

                    start = time.time()
                    results = model.predict(
                        source=inference_frame,
                        conf=args.conf,
                        imgsz=args.imgsz,
                        device=args.device,
                        verbose=False,
                    )
                    annotated = results[0].plot()

                    end = time.time()
                    inst_fps = 1.0 / max(1e-6, (end - start))
                    smoothed_fps = inst_fps if smoothed_fps is None else 0.9 * smoothed_fps + 0.1 * inst_fps

                    annotated = draw_fps(annotated, smoothed_fps)
                    annotated = draw_telemetry(annotated, tel_store.get())

                    cv2.imshow(win_name, annotated)
                    if cv2.waitKey(1) & 0xFF == ord('q'):
                        raise KeyboardInterrupt()

                # Stream ended; force reconnect
                raise RuntimeError("Stream ended; reconnecting")

            except (requests.RequestException, RuntimeError) as e:
                print(f"[warn] Stream error: {e}. Reconnecting in {backoff:.1f}s...")
                time.sleep(backoff)
                backoff = min(backoff * 2.0, backoff_max)
                continue

    except KeyboardInterrupt:
        print("Exiting on user request.")
    finally:
        stop_evt.set()
        try:
            tel_thread.join(timeout=1.0)
        except Exception:
            pass
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

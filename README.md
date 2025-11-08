# Drone Live Vision & YOLOv8 Object Detection

This project lets you view what a drone-mounted Raspberry Pi camera sees in real time on your laptop and run YOLOv8 object detection against the live feed. It supports optional telemetry (battery/status/CPU temp) over UDP and is extensible for applications such as:

- Person / wildlife monitoring (train a custom YOLO model)
- Agricultural crop / pest / livestock identification
- Search & rescue situational awareness
- Infrastructure inspection (detect cracks, components, labels)

The architecture prioritizes simplicity (MJPEG over HTTP) plus resilience (automatic reconnect, frame skipping, overlayed performance metrics).

---
## 1. System Architecture

```
USB Webcam (UVC) --> Raspberry Pi 4
    | /dev/video0 frames
    v
mjpg-streamer (input_uvc.so -> JPEG encode -> output_http.so)  --HTTP MJPEG-->  Laptop
                                                                     |
                                                                     v
                                              hi_robust.py (requests + OpenCV + YOLOv8)
                                              + Telemetry UDP listener (battery/status/temp)
                                              + Annotated display window (FPS + overlays)
```

Telemetry (optional) flows Pi -> Laptop via UDP JSON packets (port 9999 by default). Video frames are pulled ("pull model") from the Pi by the laptop.

---
## 2. Components & Roles

| Component | Location | Purpose |
|-----------|----------|---------|
| `run_mjpg_streamer.sh` | Pi | Launch MJPEG streaming from USB webcam |
| `mjpg_streamer.service` | Pi | Autostart mjpg-streamer at boot (systemd) |
| `telemetry_sender.py` | Pi | Send JSON telemetry (battery/status/temp) over UDP |
| `hi_robust.py` | Laptop | Receive MJPEG, run YOLO, overlay telemetry & FPS |
| `yolov8n.pt` | Laptop | YOLOv8 model weights (nano) |

Optional legacy scripts (not required for this workflow): `d11.py` (raw socket + pickle frames), `hi.py` (simpler MJPEG client), `hii.py` (ONNX export). These can be archived if not used.

---
## 3. Requirements

### Raspberry Pi 4
- Raspberry Pi OS (Bullseye or Bookworm)
- USB Webcam (UVC compatible, appears as `/dev/video0`)
- mjpg-streamer (built from source or installed via package)
- Python 3 (for telemetry script if used)

### Laptop
- Python 3.8+ (virtual environment recommended)
- Packages: ultralytics, opencv-python, requests, numpy
- GPU optional (CUDA) for higher inference FPS

Install typical dependencies (example):
```powershell
pip install ultralytics opencv-python requests numpy
```

---
## 4. Building / Installing mjpg-streamer on Pi

```bash
sudo apt update
sudo apt install -y git build-essential cmake libjpeg-dev libv4l-dev

git clone https://github.com/jacksonliam/mjpg-streamer.git
cd mjpg-streamer/mjpg-streamer-experimental
make
sudo make install
```

Test binary:
```bash
mjpg_streamer -h
```

---
## 5. Starting the Stream (Manual)

From the project directory (ensure script is copied to Pi, e.g., `/home/pi/stream`):
```bash
chmod +x run_mjpg_streamer.sh
RESOLUTION=640x480 FPS=15 QUALITY=70 PORT=8000 DEVICE=/dev/video0 ./run_mjpg_streamer.sh
```
Open in a browser (replace IP):
```
http://<pi-ip>:8000/?action=stream
```
Windows hotspot scenario: Laptop = 192.168.137.1, Pi = 192.168.137.x.

Optional basic auth:
```bash
USERNAME=stream PASSWORD=secret ./run_mjpg_streamer.sh
```
Then use:
```
http://stream:secret@<pi-ip>:8000/?action=stream
```

---
## 6. Autostart at Boot (Systemd Service)

Copy `mjpg_streamer.service` to `/etc/systemd/system/` (adjust paths if needed) and enable:
```bash
sudo cp mjpg_streamer.service /etc/systemd/system/mjpg_streamer.service
sudo systemctl daemon-reload
sudo systemctl enable mjpg_streamer
sudo systemctl start mjpg_streamer
```
Check status:
```bash
sudo systemctl status mjpg_streamer
```

---
## 7. Telemetry Sender (Pi)

Sends battery/status/CPU temp (optional) via UDP:
```bash
python3 telemetry_sender.py --target-ip 192.168.137.1 --target-port 9999 --status FLIGHT --include-cpu-temp
```
Parameters:
- `--simulate-drain` change battery decay per message (default 0.1%)
- `--interval` seconds between messages (default 1.0)

Example lower frequency, faster drain:
```bash
python3 telemetry_sender.py --target-ip 192.168.137.1 --interval 2.0 --simulate-drain 0.5 --status CRUISE
```

To extend with real sensors, modify `get_battery_percent()`.

---
## 8. Laptop YOLO Client

Run:
```powershell
python hi_robust.py --url http://192.168.137.x:8000/?action=stream --frame-skip 2 --imgsz 640 --conf 0.3
```
Add telemetry (default already listens on 0.0.0.0:9999):
```powershell
python hi_robust.py --url http://192.168.137.x:8000/?action=stream --telemetry-port 9999
```
If mjpg-streamer has auth:
```powershell
python hi_robust.py --url http://192.168.137.x:8000/?action=stream --auth-user stream --auth-pass secret
```
GPU example:
```powershell
python hi_robust.py --url http://192.168.137.x:8000/?action=stream --device cuda:0 --frame-skip 1
```

Key runtime flags:
| Flag | Purpose |
|------|---------|
| --frame-skip | Process every Nth frame to reduce load |
| --imgsz | YOLO inference image size (square) |
| --conf | Confidence threshold for detections |
| --telemetry-port | UDP port to receive telemetry |
| --auth-user/--auth-pass | Basic auth credentials for stream |

Exit: Press `q` in the video window.

---
## 9. Telemetry Format

Example packet (JSON):
```json
{
  "ts": "2025-11-09T12:00:01Z",
  "battery": 87.5,
  "status": "FLIGHT",
  "temp_c": 54.3
}
```
Overlay Order: FPS (top-left) then Battery, Status, CPU temp beneath.

Extending telemetry (add fields like altitude, gps_lat, gps_lon):
1. Add keys in `telemetry_sender.py` packet.
2. Extend `draw_telemetry()` in `hi_robust.py` to render them.

---
## 10. Performance Tuning

Pi (mjpg-streamer):
- Lower RESOLUTION / FPS / QUALITY for weaker links.
- 640x480 @ 15 FPS QUALITY=70 is a good baseline.

Laptop (`hi_robust.py`):
- Increase `--frame-skip` for CPU relief (e.g., 2 or 3).
- Reduce `--imgsz` (e.g., 512) for faster inference; trade accuracy.
- Use a GPU if available (`--device cuda:0`).

Bandwidth rough estimate (varies by scene):
- 640x480 @ 15 FPS QUALITY=70 ≈ 2–4 Mbps.
- 1280x720 @ 30 FPS QUALITY=80 can exceed 12 Mbps; may hurt Wi-Fi stability.

---
## 11. Reliability & Reconnect

`hi_robust.py` features:
- Reconnect with exponential backoff (up to 10s) on stream errors.
- Buffer size guard for MJPEG parsing (prevents memory blow-up).
- Telemetry listener uses timeouts to avoid blocking.

If stream frequently drops:
- Reduce resolution or FPS.
- Move closer / use 5 GHz.
- Check Wi-Fi channel interference.

---
## 12. Security Considerations

- Use a strong hotspot password.
- Optional Basic Auth for mjpg-streamer.
- Keep stream on private LAN; avoid exposing port 8000 on public networks.
- For stronger protection or remote operations: consider a VPN (WireGuard) or reverse proxy with TLS.

Telemetry (UDP):
- Non-confidential status info only. Avoid sending sensitive data without encryption.

---
## 13. Custom Model Training

1. Collect domain-specific images (people, crops, pests, equipment, etc.).
2. Annotate (bounding boxes) using a tool like Roboflow, CVAT, or LabelImg.
3. Export YOLO format.
4. Train via ultralytics CLI:
```bash
 yolo detect train data=data.yaml model=yolov8n.pt epochs=100 imgsz=640
```
5. Replace `yolov8n.pt` with your `best.pt` in `hi_robust.py`:
```powershell
python hi_robust.py --model best.pt --url http://192.168.137.x:8000/?action=stream
```
6. (Optional) Export to ONNX (original `hii.py` script) for other runtimes.

---
## 14. Extending the Project

Ideas:
- H.264 streaming (libcamera-vid + decoder) for lower bandwidth.
- WebRTC for lower latency and NAT traversal.
- On-Pi inference + metadata only (send bounding boxes instead of full video).
- Add GPS module; overlay coordinates and heading.
- Record annotated video and telemetry to disk for later analysis.
- Alert system: trigger events when specific classes detected (e.g., "person" near livestock).

---
## 15. Testing & Validation

Quick test sequence:
1. Start mjpg-streamer service on Pi.
2. Confirm video: `http://<pi-ip>:8000/?action=stream` in browser.
3. Run YOLO client: `python hi_robust.py --url http://<pi-ip>:8000/?action=stream`.
4. Start telemetry: `python3 telemetry_sender.py --target-ip <laptop-ip> --include-cpu-temp`.
5. See video + overlays; press `q` to exit.

If telemetry missing: open firewall for UDP 9999 inbound on laptop.

---
## 16. Folder Structure

```
./
  hi_robust.py                # Laptop YOLO + telemetry client
  yolov8n.pt                  # Base YOLO model weights (nano)
  raspi/
    run_mjpg_streamer.sh      # Stream launcher script
    mjpg_streamer.service     # Systemd unit for autostart
    telemetry_sender.py       # UDP telemetry sender
    README_mjpg_streamer.md   # Detailed Pi streaming setup guide
  laptop/                     # (Place laptop-side scripts here if reorganizing)
  README.md                   # This documentation
```

To organize strictly:
- Move `hi_robust.py` into `laptop/` (and adjust instructions accordingly) if you want a clean separation.

---
## 17. Troubleshooting Quick Reference

| Symptom | Cause | Fix |
|---------|-------|-----|
| Blank browser page | Stream not started | Check service status / restart script |
| Frame lag / low FPS | CPU-bound or high resolution | Increase `--frame-skip`, lower RESOLUTION, use GPU |
| No telemetry overlay | Wrong IP or firewall | Verify Pi sends to laptop IP; open UDP 9999 inbound |
| Frequent reconnects | Weak Wi-Fi / high bitrate | Lower QUALITY/FPS, move closer |
| Auth failures | Wrong credentials format | Use `--auth-user` / `--auth-pass` or embed in URL |
| High Pi temperature | Prolonged high FPS | Lower FPS/QUALITY; add heatsink/fan |

---
## 18. License & Attribution

- YOLOv8 by Ultralytics (see their license for model usage).
- mjpg-streamer is open-source (GPL); verify obligations if distributing.
- This integration code can be adapted freely (add your own license header as needed).

---
## 19. Next Steps Checklist

- [ ] Confirm hotspot or shared network functioning.
- [ ] Start mjpg-streamer and verify stream.
- [ ] Run `hi_robust.py` with base model.
- [ ] Start telemetry sender; verify overlays.
- [ ] Train and swap in a domain-specific YOLO model.
- [ ] Add additional telemetry (altitude/GPS) if required.

---
## 20. Contact / Support

For improvements or questions: extend telemetry, port to H.264/WebRTC, or integrate custom sensors—adapt the scripts and update README accordingly.

Happy flying and detecting!

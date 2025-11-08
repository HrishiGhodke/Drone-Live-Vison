# Raspberry Pi MJPEG Streaming Setup (mjpg-streamer)

This guide helps you stream a Raspberry Pi camera (or USB webcam) as an MJPEG feed that your laptop client (`hi_robust.py`) can consume for YOLO inference.

## 1. Why mjpg-streamer?
- Lightweight, low CPU for simple JPEG streaming.
- Easy HTTP endpoint: `http://<pi-ip>:PORT/?action=stream`
- Works with USB webcams and some Pi camera setups (legacy stack). For newer libcamera-based Pi OS, alternatives below.

## 2. Installation

### A. Using apt (if available)
Some distributions package mjpg-streamer (not always current). Try:
```bash
sudo apt update
sudo apt install mjpg-streamer
```
If that fails or version is old, build from source.

### B. Build from source
```bash
sudo apt update
sudo apt install -y git build-essential cmake libjpeg-dev libv4l-dev

git clone https://github.com/jacksonliam/mjpg-streamer.git
cd mjpg-streamer/mjpg-streamer-experimental
make
sudo make install
```
This installs `mjpg_streamer` and plugins (e.g. `input_uvc.so`, `output_http.so`).

## 3. Verify camera device
List video devices:
```bash
ls -l /dev/video*
```
Typical USB camera: `/dev/video0`.
If using the Raspberry Pi Camera Module (newer libcamera stack), the legacy `/dev/video0` may not appear unless legacy camera support is enabled. Consider using `libcamera-vid` H.264 streaming for better performance.

## 4. Start streaming (USB webcam example)
Use the helper script included in this repo: `run_mjpg_streamer.sh`.

Make it executable:
```bash
chmod +x run_mjpg_streamer.sh
```
Run with defaults (1280x720@30fps quality 80, port 8000):
```bash
./run_mjpg_streamer.sh
```
Environment overrides:
```bash
RESOLUTION=640x480 FPS=15 QUALITY=70 PORT=8000 DEVICE=/dev/video0 ./run_mjpg_streamer.sh
```
Add basic auth:
```bash
USERNAME=user PASSWORD=secret ./run_mjpg_streamer.sh
```
Then open:
```
http://<pi-ip>:8000/?action=stream
```
Point the laptop client (`hi_robust.py`) at:
```
http://<pi-ip>:8000/?action=stream
```
(Adjust --url accordingly.)

## 5. Tuning
- Lower resolution or FPS to reduce bandwidth and increase reliability.
- Lower JPEG quality for less bandwidth (QUALITY=60–75 is usually fine).
- If Wi-Fi is unstable, prefer 640x480 or 800x600.

## 6. Using Raspberry Pi Camera Module (libcamera)
For modern Raspberry Pi OS (Bullseye+), native camera uses libcamera instead of legacy stack. mjpg-streamer may need a v4l2 bridge or you can:

Option: Use `libcamera-vid` to produce a stream and a small MJPEG transcoder (heavier). Better alternative: Use H.264 + a decoder on the laptop (less bandwidth, lower latency) and then run YOLO. Example H.264 command (on Pi):
```bash
libcamera-vid -t 0 --inline --width 1280 --height 720 --framerate 30 -o tcp://0.0.0.0:8554
```
The laptop can connect via FFmpeg/GStreamer. You'd adapt Python capture using `cv2.VideoCapture("tcp://<pi-ip>:8554")` or convert with an RTSP wrapper.

## 7. Autostart (optional)
Create a systemd service to start streaming on boot:
```bash
sudo nano /etc/systemd/system/mjpg-streamer.service
```
Service example:
```
[Unit]
Description=mjpg-streamer service
After=network.target

[Service]
Type=simple
WorkingDirectory=/home/pi/mjpg-streamer/mjpg-streamer-experimental
ExecStart=/usr/local/bin/mjpg_streamer -i "input_uvc.so -d /dev/video0 -r 1280x720 -f 30 -q 80" -o "output_http.so -p 8000 -n"
Restart=always

[Install]
WantedBy=multi-user.target
```
Enable & start:
```bash
sudo systemctl enable mjpg-streamer
sudo systemctl start mjpg-streamer
```

## 8. Security considerations
- Expose the port only on local network or behind a VPN.
- Use basic auth (`USERNAME`/`PASSWORD`) or reverse proxy with TLS if needed.
- For more secure links and better performance, consider H.264 (libcamera + RTSP) or WebRTC.

## 9. Troubleshooting
| Issue | Cause | Fix |
|-------|-------|-----|
| Blank stream | Wrong device or permissions | Check `/dev/video0`, add user to `video` group. |
| High latency | Wi-Fi bandwidth or too high resolution | Lower RESOLUTION, QUALITY, FPS. |
| Laptop can't connect | Firewall or wrong IP | `hostname -I` on Pi, ensure port open. |
| YOLO slow | CPU bound on laptop | Use `--frame-skip`, lower `--imgsz`, or GPU. |
| Stream stops | Wi-Fi drop or Pi load | Add reconnect logic (already in `hi_robust.py`). |

## 10. Integrating with `hi_robust.py`
Laptop side example:
```powershell
python hi_robust.py --url http://<pi-ip>:8000/?action=stream --frame-skip 2 --imgsz 640 --conf 0.3
```

## 11. Next improvements
- Switch to H.264 for bandwidth savings; decode frames then run YOLO.
- Run YOLO on the Pi (quantized model) and send only detection metadata.
- Add telemetry overlay (altitude, GPS) on annotated frames.

---


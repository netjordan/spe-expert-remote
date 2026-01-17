# SPE Expert Amplifier Remote Control

A web-based remote control interface for SPE Expert amplifiers (1K-FA, 1.3K-FA, 1.5K-FA, 2K-FA, and Taurus variants).

Originally by OH2GEK, updated by G7SMD with improved architecture.

![Screenshot](SPE_Remote.png)

## Features

- Real-time amplifier status display (power, SWR, temperature, voltage, current)
- Control buttons for Operate/Standby, Gain, Antenna, Tune, and Input
- Auto-detection of amplifier model with dynamic power scale
- Peak hold and averaging for stable SSB/AM power readings
- Multiple simultaneous web clients supported
- Auto-reconnect for both serial and WebSocket connections
- Compact UI suitable for small floating windows
- Mobile-responsive design
- Built-in web server (no separate Apache/nginx needed)

## Requirements

- Python 3.7+
- SPE Expert amplifier with serial or network serial connection

### Python Dependencies

```bash
pip install tornado pyserial
```

## Quick Start

1. **Configure the connection** - Edit `config.py`:
   ```python
   SERIAL_URL = "rfc2217://192.168.1.100:9001"  # Your serial server
   # Or for direct serial:
   # SERIAL_URL = "/dev/ttyUSB0"  # Linux
   # SERIAL_URL = "COM3"          # Windows
   ```

2. **Run the server**:
   ```bash
   python server.py
   ```

3. **Open the web interface**:
   ```
   http://localhost:8888/
   ```

## Running as a Floating Window

The compact UI is designed for use as a small floating window. Chrome's app mode removes the address bar and tabs for a cleaner look.

### Windows

Open in app mode with fixed size:
```cmd
"C:\Program Files\Google\Chrome\Application\chrome.exe" --app=http://localhost:8888/ --window-size=420,380
```

For always-on-top, use a tool like [PowerToys](https://github.com/microsoft/PowerToys) (free from Microsoft). Once installed, press `Win+Ctrl+T` to pin any window on top.

### macOS

Open in app mode:
```bash
open -na "Google Chrome" --args --app=http://localhost:8888/
```

Resize the window manually to fit - Chrome will remember the size for next time. For always-on-top and window management, [Rectangle](https://rectangleapp.com/) (free) can save window positions.

### Linux

Open in app mode with fixed size:
```bash
google-chrome --app=http://localhost:8888/ --window-size=420,380
```

For always-on-top, most desktop environments support right-clicking the title bar and selecting "Always on Top".

## Configuration

All configuration is in `config.py`:

| Setting | Description | Default |
|---------|-------------|---------|
| `SERIAL_URL` | Serial port or network serial URL | `/dev/ttyUSB0` |
| `SERIAL_BAUDRATE` | Baud rate | `115200` |
| `WEBSOCKET_PORT` | Web server port | `8888` |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING`, or `ERROR` | `INFO` |
| `SERIAL_RECONNECT_DELAY` | Seconds between reconnect attempts | `5` |
| `POLL_INTERVAL_ACTIVE` | Poll rate when TX/Operate (seconds) | `0.1` |
| `POLL_INTERVAL_IDLE` | Poll rate when idle (seconds) | `1.0` |
| `SERIAL_RESPONSE_TIMEOUT` | Seconds without data before showing disconnected | `5` |

### Serial Connection Examples

```python
# Direct USB serial (Linux)
SERIAL_URL = "/dev/ttyUSB0"

# Direct serial (Windows)
SERIAL_URL = "COM3"

# RFC2217 network serial server
SERIAL_URL = "rfc2217://192.168.1.100:9001"

# Raw TCP socket
SERIAL_URL = "socket://192.168.1.100:9001"
```

## Debug Mode

For troubleshooting, run with debug logging enabled:

```bash
python server.py --debug
```

This provides detailed output including:
- Serial connection attempts and status
- Raw data from amplifier
- Command processing
- WebSocket client connections
- Poll rate changes

## API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Web interface |
| `GET /health` | JSON health status |
| `WS /ws` | WebSocket for real-time data |

### Health Check Response

```json
{
  "status": "ok",
  "serial_connected": true,
  "websocket_clients": 2
}
```

### WebSocket Data Format

```json
{
  "op_status": "Oper",
  "tx_status": "TX",
  "band": "20m",
  "tx_antenna": "1",
  "input": "1",
  "p_level": "H",
  "p_out": "1247",
  "swr": "1.2",
  "aswr": "1.1",
  "voltage": "48.2",
  "drain": "18.5",
  "pa_temp": "42",
  "warnings": "",
  "error": "",
  "serial_connected": true,
  "model": "1.3K-FA",
  "max_power": 1300
}
```

### WebSocket Commands

Send these strings to control the amplifier:

| Command | Action |
|---------|--------|
| `oper` | Toggle Operate/Standby |
| `gain` | Cycle gain (LOW/MID/HIGH) |
| `antenna` | Cycle antenna |
| `tune` | Start ATU tune |
| `input` | Cycle input |

## Project Structure

```
├── server.py       # Main server application
├── config.py       # Configuration file (edit this)
├── README.md       # This file
└── web/
    ├── index.html  # Web interface
    ├── css/
    │   └── app.css # Stylesheet
    └── js/
        └── app.js  # JavaScript
```

## Supported Amplifiers

- SPE Expert 1K-FA
- SPE Expert 1.3K-FA
- SPE Expert 1.5K-FA
- SPE Expert 1.5K-Taurus
- SPE Expert 2K-FA

The model is auto-detected from the amplifier's serial data. Taurus models are identified by the "T" suffix in the ID field (e.g., "15T" = 1.5K-Taurus).

## Troubleshooting

### Cannot connect to serial port

1. Check the `SERIAL_URL` in `config.py`
2. Verify the serial server/port is accessible
3. Run with `--debug` to see connection attempts

### Web interface shows "Serial: Disconnected"

1. Check serial cable/network connection
2. Verify amplifier is powered on
3. Check server logs for errors

### Power readings are erratic

The UI includes averaging and peak hold for SSB/AM modes. If readings are still unstable:
1. Check for RF interference on the serial connection
2. Verify serial cable shielding

## License

Open source - see original project by OH2GEK.
